#!/usr/bin/env python3
"""
《第二人格 — 継続音声会話モード》— Always-on conversational loop with
wake-word, VAD, streaming Whisper STT, streaming Claude response, sentence-
level TTS playback, and interrupt handling.

The architecture targets the original JARVIS goal: 映画のようにスムーズな音声会話.

Pipeline (per turn):

    [mic ring buffer]
        │ VAD detects speech start
        ▼
    [accumulate audio until silence ≥ 0.7s]
        │
        ▼
    [Whisper STT (tiny by default — fast first pass)]
        │
        ├─ optional wake-word switch (ジャーヴィス / ラファエル)
        ▼
    [Agent.send(streaming) — Claude with sentence callback]
        │ each completed sentence
        ▼
    [TTS process (say / VOICEVOX / AivisSpeech)]
        │ during playback, mic is monitored
        ├─ if user starts speaking → kill TTS, jump back to STT
        ▼
    [Loop]

Latency targets (M1 / Whisper tiny / Haiku 4.5 / macOS say):
    - end of user speech → STT done:       ~300-500ms
    - STT done → Claude first sentence:    ~1-2s
    - first sentence → audio out starts:   <300ms
    - Total: ~2-3s end-to-first-audio

Usage:
    persona voice                                # default: jarvis, haiku
    persona voice --persona raphael
    persona voice --whisper small                # better accuracy, slower
    persona voice --no-wake-word                 # respond to every utterance
    persona voice --rms-threshold 0.012          # tune VAD sensitivity
    persona voice --silence-ms 700               # tune end-of-speech detector
    persona voice --diagnostic                   # log RMS for tuning

Stop: Ctrl-C, or say 「停止」「終了」「ストップ」「stop」「exit」.

Dependencies:
    pip install openai-whisper sounddevice soundfile numpy
    AivisSpeech or VOICEVOX (optional, falls back to macOS say)
"""
from __future__ import annotations

import argparse
import importlib.util
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

sys.path.insert(0, str(ROOT / "scripts"))
from agent import Agent  # noqa: E402

try:
    import sounddevice as sd
    import numpy as np
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False
    sd = None  # type: ignore
    # Lightweight numpy stub for tests that only touch helpers
    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None  # type: ignore

try:
    import whisper  # type: ignore
    HAS_WHISPER = True
except ImportError:
    HAS_WHISPER = False

# voice_io has TTS dispatchers + profiles. Import for engine probing + speak.
try:
    spec = importlib.util.spec_from_file_location("voice_io", ROOT / "scripts" / "voice_io.py")
    voice_io_mod = importlib.util.module_from_spec(spec)  # type: ignore
    spec.loader.exec_module(voice_io_mod)  # type: ignore[union-attr]
    HAS_VOICE_IO = True
except Exception:
    HAS_VOICE_IO = False


# ── Wake words ──────────────────────────────────────────────────────
WAKE_WORDS = {
    "jarvis":  ["jarvis", "ジャービス", "ジャーヴィス", "じゃーびす"],
    "raphael": ["raphael", "ラファエル", "ラファエロ", "智慧之王", "ちえのおう"],
}
STOP_WORDS = ["停止", "終了", "ストップ", "stop", "exit", "quit", "おしまい"]

# Backchannel utterances — spoken immediately after STT to acknowledge the
# user while Claude is still generating. Eliminates the dead-silence gap.
import random as _random
BACKCHANNELS = {
    "jarvis":  ["うん", "はい", "ええ", "なるほど", "そうですね",
                "確認します", "了解です", "少々お待ちを"],
    "raphael": ["《告》 承知致しました", "《解》 解析中", "確認致します",
                "了解致しました、マスター"],
}


_LAST_BACKCHANNEL: dict[str, str] = {}

def pick_backchannel(persona: str) -> str:
    """Pick a backchannel utterance, avoiding immediate repetition."""
    pool = BACKCHANNELS.get(persona, BACKCHANNELS["jarvis"])
    last = _LAST_BACKCHANNEL.get(persona)
    candidates = [c for c in pool if c != last] or pool
    chosen = _random.choice(candidates)
    _LAST_BACKCHANNEL[persona] = chosen
    return chosen


# Prepended to the user text as an instruction nudge for natural rhythm.
CONVERSATION_HINT = {
    "jarvis": (
        "口語的にテンポよく短く返してください。1〜2 文。"
        "余計な前置きはせず、要点から。"
        "次の master への確認質問が必要なら 1 件だけ末尾に添える。"
    ),
    "raphael": (
        "口語で短く、ただしタグは保持。1〜2 文。"
        "数値は控えめに、必要時のみ。"
        "末尾の定型句 (「いかが致しましょうか、マスター。」等) を必須。"
    ),
}


def detect_wake_word(text: str) -> str | None:
    low = text.lower()
    for persona, words in WAKE_WORDS.items():
        for w in words:
            if w.lower() in low:
                return persona
    return None


def is_stop(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return False
    return any(s in low for s in [s.lower() for s in STOP_WORDS])


# ── Sentence splitter for streaming TTS ──────────────────────────────
SENT_END = re.compile(r"([。．!！?？\n])")


class SentenceBuffer:
    """Accumulate streamed text chunks; emit each completed sentence."""

    def __init__(self):
        self.buf: list[str] = []

    def push(self, chunk: str) -> list[str]:
        """Return zero or more newly-completed sentences."""
        self.buf.append(chunk)
        joined = "".join(self.buf)
        parts = SENT_END.split(joined)
        # parts is interleaved [text, terminator, text, terminator, ...]
        complete: list[str] = []
        i = 0
        while i + 1 < len(parts):
            sentence = parts[i] + parts[i + 1]
            sentence = sentence.strip()
            if sentence:
                complete.append(sentence)
            i += 2
        # Remainder (no terminator yet) goes back to buffer
        self.buf = [parts[i]] if i < len(parts) else []
        return complete

    def flush(self) -> str:
        rest = "".join(self.buf).strip()
        self.buf = []
        return rest


# ── TTS player with interrupt support ────────────────────────────────
class TTSPlayer:
    """Speaks sentences one-at-a-time; can be interrupted from another thread."""

    def __init__(self, persona: str, engine: str = "auto", verbose: bool = False):
        self.persona = persona
        self.engine = engine
        self.verbose = verbose
        self._proc: subprocess.Popen | None = None
        self._interrupt = threading.Event()
        self._lock = threading.Lock()
        # Capture reply text for transcript logging
        self._last_response_chunks: list[str] = []
        # Resolve engine once
        if engine == "auto" and HAS_VOICE_IO:
            for url, name in ((voice_io_mod.AIVIS_URL, "aivis"),
                              (voice_io_mod.VOICEVOX_URL, "voicevox")):
                if voice_io_mod._ping(url):
                    self.engine = name
                    break
            else:
                self.engine = "say"
        if self.verbose:
            print(f"[tts] engine={self.engine}")

    def interrupt(self):
        self._interrupt.set()
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass

    def clear_interrupt(self):
        self._interrupt.clear()

    def is_speaking(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def say(self, text: str):
        """Block until done or interrupted."""
        text = text.strip()
        if not text:
            return
        if self._interrupt.is_set():
            return
        if self.engine == "say":
            self._say_macos(text)
        elif self.engine == "aivis" and HAS_VOICE_IO:
            self._say_via_voice_io(text)
        elif self.engine == "voicevox" and HAS_VOICE_IO:
            self._say_via_voice_io(text)
        else:
            self._say_macos(text)

    def synthesize_wav(self, text: str) -> bytes | None:
        """Synthesize but don't play. For pre-fetch pipeline."""
        text = text.strip()
        if not text:
            return None
        try:
            if self.engine == "aivis" and HAS_VOICE_IO:
                return self._synthesize_aivis(text)
            if self.engine == "voicevox" and HAS_VOICE_IO:
                return self._synthesize_voicevox(text)
        except Exception:
            return None
        return None

    def play_wav(self, wav: bytes):
        """Play pre-synthesized WAV. Blocks until done or interrupted."""
        if self._interrupt.is_set():
            return
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav)
            path = tf.name
        with self._lock:
            self._proc = subprocess.Popen(["afplay", path])
        while True:
            if self._interrupt.is_set():
                break
            if self._proc.poll() is not None:
                break
            time.sleep(0.03)
        try:
            Path(path).unlink()
        except Exception:
            pass

    def _say_macos(self, text: str):
        # Kyoko for Japanese is decent; reasonable fallback
        voice = "Kyoko" if any("ぁ" <= c <= "ヿ" or "一" <= c <= "鿿" for c in text) else "Samantha"
        cmd = ["say", "-v", voice, text]
        with self._lock:
            try:
                self._proc = subprocess.Popen(cmd)
            except FileNotFoundError:
                return
        while True:
            if self._interrupt.is_set():
                break
            rc = self._proc.poll()
            if rc is not None:
                break
            time.sleep(0.03)

    def _say_via_voice_io(self, text: str):
        # voice_io.speak() is blocking, but we want to track via subprocess for kill.
        # Workaround: synthesize via HTTP, write WAV, afplay via Popen so we can kill.
        try:
            if self.engine == "aivis":
                wav = self._synthesize_aivis(text)
            else:
                wav = self._synthesize_voicevox(text)
        except Exception as e:
            if self.verbose:
                print(f"[tts] synth failed: {e}")
            self._say_macos(text)
            return
        if not wav:
            self._say_macos(text)
            return
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav)
            path = tf.name
        with self._lock:
            self._proc = subprocess.Popen(["afplay", path])
        while True:
            if self._interrupt.is_set():
                break
            rc = self._proc.poll()
            if rc is not None:
                break
            time.sleep(0.03)
        try:
            Path(path).unlink()
        except Exception:
            pass

    def _synthesize_aivis(self, text: str) -> bytes | None:
        import requests
        profile = voice_io_mod.AIVIS_PROFILES.get(self.persona,
                                                   voice_io_mod.AIVIS_PROFILES["raphael"])
        q = requests.post(f"{voice_io_mod.AIVIS_URL}/audio_query",
                          params={"text": text, "speaker": profile["style_id"]},
                          timeout=20).json()
        for k in ("pitchScale", "intonationScale", "speedScale",
                  "tempoDynamicsScale", "volumeScale",
                  "prePhonemeLength", "postPhonemeLength"):
            pk = {"pitchScale": "pitch", "intonationScale": "intonation",
                  "speedScale": "speed", "tempoDynamicsScale": "tempo_dynamics",
                  "volumeScale": "volume", "prePhonemeLength": "pre_silence",
                  "postPhonemeLength": "post_silence"}[k]
            if pk in profile:
                q[k] = profile[pk]
        r = requests.post(f"{voice_io_mod.AIVIS_URL}/synthesis",
                          params={"speaker": profile["style_id"]},
                          headers={"Content-Type": "application/json"},
                          json=q, timeout=60)
        return r.content if r.ok else None

    def _synthesize_voicevox(self, text: str) -> bytes | None:
        import requests
        profile = voice_io_mod.VOICEVOX_PROFILES.get(self.persona,
                                                     voice_io_mod.VOICEVOX_PROFILES["raphael"])
        q = requests.post(f"{voice_io_mod.VOICEVOX_URL}/audio_query",
                          params={"text": text, "speaker": profile["speaker_id"]},
                          timeout=20).json()
        for k_q, k_p in (("pitchScale", "pitch"), ("intonationScale", "intonation"),
                          ("speedScale", "speed"), ("volumeScale", "volume"),
                          ("prePhonemeLength", "pre_silence"),
                          ("postPhonemeLength", "post_silence")):
            if k_p in profile:
                q[k_q] = profile[k_p]
        r = requests.post(f"{voice_io_mod.VOICEVOX_URL}/synthesis",
                          params={"speaker": profile["speaker_id"]},
                          headers={"Content-Type": "application/json"},
                          json=q, timeout=60)
        return r.content if r.ok else None


# ── Voice activity detector ──────────────────────────────────────────
class VAD:
    """Very simple RMS-based VAD with adaptive end-of-speech detection.

    Adaptive silence rule (sweet spot for human-feel):
      - <1.5s utterance  → 450ms silence (rapid back-and-forth)
      - 1.5-4s utterance → silence_ms (default 700ms, natural pause)
      - >4s utterance    → silence_ms + 200ms (allow trail-off thinking)

    Total turn latency:
      - short turns      ↓ ~250ms vs fixed 700
      - long turns       ↑ ~200ms (acceptable; reduces premature cut-off)
    """

    def __init__(self, sr: int, threshold: float, silence_ms: int):
        self.sr = sr
        self.threshold = threshold
        self.base_silence_ms = silence_ms
        self.silence_frames = int(sr * silence_ms / 1000 / FRAME_SAMPLES)

    @staticmethod
    def rms(audio: np.ndarray) -> float:
        if audio.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)))

    def silence_frames_for(self, utterance_seconds: float) -> int:
        if utterance_seconds < 1.5:
            return int(self.sr * 450 / 1000 / FRAME_SAMPLES)
        if utterance_seconds > 4.0:
            return int(self.sr * (self.base_silence_ms + 200) / 1000 / FRAME_SAMPLES)
        return self.silence_frames


SR = 16000
FRAME_SAMPLES = 800  # 50ms @ 16kHz

# ── Transcript persistence ──────────────────────────────────────────
TRANSCRIPTS_DIR = ROOT / ".jarvis" / "voice_transcripts"

# Whisper hint — biases transcription to recognize wake words and persona
# names correctly. Without this, "ジャービス" often comes back as "じゃー
# びす" or split as "じゃ びす" which breaks wake-word matching.
WHISPER_INITIAL_PROMPT = (
    "ジャービス、ジャーヴィス、ラファエル、智慧之王、マスター、"
    "向井地、JARVIS、Raphael、Sir、解析、起動、停止、終了、"
    "確認、了解、おはよう、こんにちは、ご報告致します"
)

# Where per-turn metrics get appended (consumed by persona dashboard later)
VOICE_METRICS_LOG = ROOT / ".jarvis" / "voice_metrics.jsonl"


# ── Main loop ────────────────────────────────────────────────────────
class VoiceLoop:
    def __init__(self, persona: str, model_name: str,
                 whisper_size: str, rms_threshold: float,
                 silence_ms: int, no_wake_word: bool,
                 engine: str, diagnostic: bool,
                 use_backchannel: bool = True,
                 greet: bool = False,
                 save_transcript: bool = True):
        if not HAS_WHISPER:
            print("[voice] whisper missing — pip install openai-whisper", file=sys.stderr)
            sys.exit(2)
        self.persona = persona
        self.no_wake_word = no_wake_word
        self.diagnostic = diagnostic
        self.use_backchannel = use_backchannel
        self.greet = greet
        self.save_transcript = save_transcript
        import datetime as _dt2
        import uuid as _uuid
        ts = _dt2.datetime.now()
        self._session_id = ts.strftime("%H%M%S") + "_" + _uuid.uuid4().hex[:6]
        self._transcript_path = (
            TRANSCRIPTS_DIR / ts.strftime("%Y-%m-%d") / f"{self._session_id}.jsonl"
            if self.save_transcript else None
        )
        self.vad = VAD(SR, rms_threshold, silence_ms)
        self.audio_q: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self.interrupt_during_speech = threading.Event()
        self._frames: list[np.ndarray] = []
        self._silent_frames = 0
        self._capturing = False
        print(f"[voice] loading Whisper {whisper_size}…")
        self._whisper_model = whisper.load_model(whisper_size)
        print(f"[voice] Whisper ready")
        self.tts = TTSPlayer(persona=persona, engine=engine, verbose=True)
        self.agent = Agent(persona=persona, model=model_name)

    def audio_callback(self, indata, frames, time_info, status):
        if status:
            if self.diagnostic:
                print(f"[audio] {status}")
        # mono
        chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
        self.audio_q.put(chunk)

    def listen_one_utterance(self) -> np.ndarray | None:
        """Block until user speaks then goes silent. Returns audio array.

        Adaptive silence: tightens the threshold for short utterances so
        rapid-fire conversation feels snappy."""
        self._frames = []
        self._silent_frames = 0
        capturing = False
        speech_start: float = 0.0
        while not self.stop_event.is_set():
            try:
                frame = self.audio_q.get(timeout=0.1)
            except queue.Empty:
                continue
            rms = VAD.rms(frame)
            if not capturing:
                if rms > self.vad.threshold:
                    capturing = True
                    speech_start = time.time()
                    self._frames.append(frame)
                    if self.diagnostic:
                        print(f"[vad] speech start rms={rms:.4f}")
            else:
                self._frames.append(frame)
                if rms < self.vad.threshold:
                    self._silent_frames += 1
                    utt_dur = time.time() - speech_start
                    target = self.vad.silence_frames_for(utt_dur)
                    if self._silent_frames >= target:
                        if self.diagnostic:
                            print(f"[vad] end utt_dur={utt_dur:.2f}s silence_frames={target}")
                        break
                else:
                    self._silent_frames = 0
        if not self._frames:
            return None
        return np.concatenate(self._frames)

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size < SR * 0.3:
            return ""  # too short
        try:
            result = self._whisper_model.transcribe(
                audio, language="ja", fp16=False, no_speech_threshold=0.5,
                initial_prompt=WHISPER_INITIAL_PROMPT,
            )
            return (result.get("text") or "").strip()
        except Exception as e:
            print(f"[stt] error: {e}")
            return ""

    def interrupt_watcher(self):
        """Run during TTS playback. Sets interrupt_during_speech if user speaks."""
        while self.tts.is_speaking() and not self.stop_event.is_set():
            try:
                frame = self.audio_q.get(timeout=0.05)
            except queue.Empty:
                continue
            rms = VAD.rms(frame)
            if rms > self.vad.threshold * 1.8:  # need a louder signal to interrupt
                self.tts.interrupt()
                self.interrupt_during_speech.set()
                return

    def respond_streaming(self, user_text: str):
        """Call Agent.send with streaming; speak each sentence as it arrives,
        with a parallel pre-fetch pipeline so the next sentence is synthesized
        while the current one plays — eliminating gaps between sentences."""
        self.tts.clear_interrupt()
        sentbuf = SentenceBuffer()
        sentence_q: queue.Queue = queue.Queue()   # producer: on_chunk → sentences
        wav_q: queue.Queue = queue.Queue()        # producer: synth → wav OR sentinel
        player_done = threading.Event()

        # Parallel TTS pipeline only kicks in when we have a network engine
        use_pipeline = self.tts.engine in ("aivis", "voicevox")

        def synthesizer():
            """Pull sentences, synth to wav, push to wav_q."""
            while True:
                s = sentence_q.get()
                if s is None:
                    wav_q.put(None)
                    return
                if self.tts._interrupt.is_set():
                    continue
                wav = self.tts.synthesize_wav(s)
                if wav is None:
                    # Fallback: queue the sentence as raw text for `say`
                    wav_q.put(("text", s))
                else:
                    wav_q.put(("wav", wav))

        def player():
            """Consume wav_q and play each item until interrupted or sentinel."""
            while True:
                item = wav_q.get()
                if item is None:
                    break
                if self.tts._interrupt.is_set():
                    break
                kind, data = item
                if kind == "wav":
                    self.tts.play_wav(data)
                else:
                    self.tts.say(data)
            player_done.set()

        def speaker_simple():
            """Fallback path when no network TTS engine — synth + play inline."""
            while True:
                s = sentence_q.get()
                if s is None:
                    break
                if self.tts._interrupt.is_set():
                    break
                self.tts.say(s)
            player_done.set()

        if use_pipeline:
            threading.Thread(target=synthesizer, daemon=True).start()
            threading.Thread(target=player, daemon=True).start()
        else:
            threading.Thread(target=speaker_simple, daemon=True).start()

        # Interrupt watcher
        threading.Thread(target=self.interrupt_watcher, daemon=True).start()

        # Capture all chunks for transcript saving
        all_chunks: list[str] = []

        def on_chunk(text: str):
            all_chunks.append(text)
            sentences = sentbuf.push(text)
            for s in sentences:
                sentence_q.put(s)

        # Conversational nudge
        hint = CONVERSATION_HINT.get(self.persona, "")
        augmented = f"{hint}\n\nマスター発話: {user_text}" if hint else user_text

        try:
            self.agent.send(augmented, stream=False, on_chunk=on_chunk)
        finally:
            tail = sentbuf.flush()
            if tail:
                sentence_q.put(tail)
            sentence_q.put(None)
            player_done.wait(timeout=30)
        # Cache for transcript save (caller picks it up)
        self._last_response_text = "".join(all_chunks).strip()

    def warmup(self):
        """Run a silent transcription to compile/load Whisper graphs.
        Removes the cold-start spike on the first real utterance."""
        try:
            silent = np.zeros(int(SR * 0.5), dtype=np.float32)
            self._whisper_model.transcribe(silent, language="ja", fp16=False,
                                            no_speech_threshold=0.99,
                                            initial_prompt=WHISPER_INITIAL_PROMPT)
            print("[voice] whisper warmed up")
        except Exception:
            pass

    def speak_greeting(self):
        """Brief startup greeting so master knows the system is listening."""
        greeting = ("《告》 マスター。ラファエル、起動致しました。"
                    if self.persona == "raphael"
                    else "At your service, Sir.")
        try:
            self.tts.clear_interrupt()
            self.tts.say(greeting)
        except Exception:
            pass

    def log_metric(self, **kwargs):
        try:
            VOICE_METRICS_LOG.parent.mkdir(parents=True, exist_ok=True)
            import json as _json, datetime as _dt
            entry = {"ts": _dt.datetime.now().replace(microsecond=0).isoformat(),
                      "persona": self.persona, **kwargs}
            with VOICE_METRICS_LOG.open("a", encoding="utf-8") as f:
                f.write(_json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def log_transcript(self, user_text: str, assistant_text: str, interrupted: bool):
        if not self._transcript_path:
            return
        try:
            self._transcript_path.parent.mkdir(parents=True, exist_ok=True)
            import json as _json, datetime as _dt
            entry = {
                "ts": _dt.datetime.now().replace(microsecond=0).isoformat(),
                "persona": self.persona,
                "user": user_text,
                "assistant": assistant_text,
                "interrupted": interrupted,
            }
            with self._transcript_path.open("a", encoding="utf-8") as f:
                f.write(_json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def run(self):
        print(f"[voice] starting · persona={self.persona} · wake_word={'off' if self.no_wake_word else 'on'}")
        print(f"[voice] tts engine={self.tts.engine}"
              + ("  (parallel pipeline)" if self.tts.engine in ("aivis", "voicevox") else "  (inline)"))
        print(f"[voice] say a wake word (「ジャービス」「ラファエル」) or just talk if --no-wake-word")
        print(f"[voice] stop by saying 「停止」/「stop」 or Ctrl-C")
        self.warmup()
        if self.greet:
            self.speak_greeting()
        with sd.InputStream(samplerate=SR, channels=1,
                             callback=self.audio_callback, blocksize=FRAME_SAMPLES):
            while not self.stop_event.is_set():
                self.interrupt_during_speech.clear()
                audio = self.listen_one_utterance()
                if audio is None:
                    continue
                t_stt_start = time.time()
                text = self.transcribe(audio)
                stt_ms = (time.time() - t_stt_start) * 1000

                # STT quality gate: empty or hallucination-prone garbage
                # (whisper sometimes produces 「、」 or 「。」 alone for noise)
                cleaned = (text or "").strip("、。 \t\n")
                if not cleaned or len(cleaned) < 2:
                    # Don't bother Claude on garbage. If audio was long enough
                    # to suggest real speech, ask master to repeat.
                    audio_dur = len(audio) / SR
                    if audio_dur > 1.5 and not self.tts.is_speaking():
                        if self.diagnostic:
                            print(f"[stt {stt_ms:.0f}ms] (low-confidence, asking repeat)")
                        repeat_msg = ("もう一度お願いします、マスター。"
                                      if self.persona == "raphael"
                                      else "もう一度よろしいですか、Sir。")
                        self.tts.clear_interrupt()
                        self.tts.say(repeat_msg)
                    elif self.diagnostic:
                        print(f"[stt {stt_ms:.0f}ms] (silent/noise, skip)")
                    continue
                print(f"[stt {stt_ms:.0f}ms] {text}")

                if is_stop(text):
                    print("[voice] stop word heard — exiting")
                    return

                # Wake-word routing
                new_p = detect_wake_word(text)
                if new_p:
                    if new_p != self.persona:
                        print(f"[voice] persona switch: {self.persona} → {new_p}")
                        self.persona = new_p
                        self.agent = Agent(persona=new_p, model=self.agent.model)
                        self.tts.persona = new_p
                        greet = ("《告》 マスター。ラファエル、起動致しました。"
                                 if new_p == "raphael"
                                 else "At your service, Sir.")
                        self.tts.clear_interrupt()
                        self.tts.say(greet)
                        continue
                    # else: wake-word heard but persona unchanged
                    if self.no_wake_word is False:
                        # keep going, treat the rest as the actual query
                        pass

                if self.no_wake_word is False and not new_p:
                    # No wake word, but we're in wake-word mode; ignore.
                    if self.diagnostic:
                        print("[voice] (no wake word, ignored)")
                    continue

                # Backchannel: speak an acknowledgment immediately so master
                # hears something within ~50ms of STT completion. The Claude
                # call starts in parallel.
                t_resp_start = time.time()
                backchannel_thread = None
                if self.use_backchannel and not self.interrupt_during_speech.is_set():
                    bc = pick_backchannel(self.persona)
                    backchannel_thread = threading.Thread(
                        target=self.tts.say, args=(bc,), daemon=True)
                    backchannel_thread.start()

                try:
                    self.respond_streaming(text)
                except Exception as e:
                    print(f"[voice] response error: {e}")
                resp_ms = (time.time() - t_resp_start) * 1000
                if backchannel_thread:
                    backchannel_thread.join(timeout=2)
                was_interrupted = bool(self.interrupt_during_speech.is_set())
                print(f"[loop] response {resp_ms:.0f}ms"
                      + (" (interrupted)" if was_interrupted else ""))
                self.log_metric(
                    audio_dur_s=round(len(audio) / SR, 2),
                    stt_ms=int(stt_ms),
                    resp_ms=int(resp_ms),
                    text_len=len(text),
                    interrupted=was_interrupted,
                )
                self.log_transcript(
                    user_text=text,
                    assistant_text=getattr(self, "_last_response_text", ""),
                    interrupted=was_interrupted,
                )
                # Post-interrupt acknowledgment: makes the "listening" hand-off
                # feel natural rather than abrupt-silence.
                if was_interrupted:
                    ack = ("はい、マスター。"
                           if self.persona == "raphael"
                           else "はい？")
                    try:
                        self.tts.clear_interrupt()
                        self.tts.say(ack)
                    except Exception:
                        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--persona", default="jarvis", choices=("jarvis", "raphael"))
    ap.add_argument("--model", default="claude-haiku-4-5-20251001",
                    help="Claude model id (haiku=fast, sonnet=balanced, opus=deep)")
    ap.add_argument("--whisper", default="tiny",
                    choices=("tiny", "base", "small", "medium"))
    ap.add_argument("--no-wake-word", action="store_true",
                    help="React to every utterance, no wake-word check")
    ap.add_argument("--rms-threshold", type=float, default=0.012,
                    help="VAD start threshold (lower = more sensitive)")
    ap.add_argument("--silence-ms", type=int, default=700,
                    help="Silence duration to mark end of utterance")
    ap.add_argument("--engine", default="auto",
                    choices=("auto", "aivis", "voicevox", "say"))
    ap.add_argument("--diagnostic", action="store_true",
                    help="Print RMS / VAD info for tuning")
    ap.add_argument("--no-backchannel", action="store_true",
                    help="Disable immediate 'うん'/'はい' acknowledgment")
    ap.add_argument("--greet", action="store_true",
                    help="Speak a startup greeting so master knows we're ready")
    ap.add_argument("--no-transcript", action="store_true",
                    help="Do not save per-session transcript to .jarvis/voice_transcripts/")
    args = ap.parse_args()

    if not HAS_AUDIO:
        print("[voice] sounddevice / numpy missing — pip install sounddevice numpy", file=sys.stderr)
        return 2

    loop = VoiceLoop(
        persona=args.persona,
        model_name=args.model,
        whisper_size=args.whisper,
        rms_threshold=args.rms_threshold,
        silence_ms=args.silence_ms,
        no_wake_word=args.no_wake_word,
        engine=args.engine,
        diagnostic=args.diagnostic,
        use_backchannel=not args.no_backchannel,
        greet=args.greet,
        save_transcript=not args.no_transcript,
    )

    def _sigint(_a, _b):
        print("\n[voice] interrupted, exiting")
        loop.stop_event.set()
    signal.signal(signal.SIGINT, _sigint)

    try:
        loop.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
