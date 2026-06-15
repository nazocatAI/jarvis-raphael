#!/usr/bin/env python3
"""
voice_io.py — Mic → Whisper STT → Agent → TTS → Speaker.

TTS engine priority (auto-detected, "心を込めて流暢に" target):
  1. AivisSpeech (best emotional Japanese, http://localhost:10101)
     - ラファエル: Anneli ノーマル (style_id=0) — calm, intelligent woman
  2. VOICEVOX (fallback, http://localhost:50021)
     - ラファエル: 九州そら ノーマル (id=16)
  3. macOS `say` (last resort, with Kyoko voice for Japanese)

Output text is pre-processed to ADD natural pauses (、。) for fluency,
and tags 《告》《解》《提案》 are spoken with appropriate pauses.

Install:
  pip install openai-whisper sounddevice soundfile requests numpy
  AivisSpeech: https://aivis-project.com (open source, free)
  VOICEVOX:    https://voicevox.hiroshiba.jp (free)
"""
import requests, io, sys, json, re, subprocess
from pathlib import Path
import numpy as np

try:
    import sounddevice as sd
    import soundfile as sf
except ImportError:
    sd = None; sf = None
try:
    import whisper
except ImportError:
    whisper = None

# ── Endpoints ───────────────────────────────────────────────────────
AIVIS_URL    = "http://localhost:10101"
VOICEVOX_URL = "http://localhost:50021"

# ── Voice profiles per persona ──────────────────────────────────────
# AivisSpeech: emotional Japanese TTS — preferred for "心を込めて流暢に"
AIVIS_PROFILES = {
    "raphael": {
        "style_id": 888753760,    # Anneli ノーマル — calm intelligent female
        "pitch": -0.02,            # very slightly lower (intellectual)
        "intonation": 1.05,        # slightly above neutral (warmth)
        "speed": 0.98,             # slightly slower (clarity, presence)
        "tempo_dynamics": 1.0,
        "volume": 1.0,
        "pre_silence": 0.15,
        "post_silence": 0.4,
    },
    "jarvis": {
        "style_id": 488039072,    # alt male voice if available
        "pitch": -0.02,
        "intonation": 1.0,
        "speed": 1.02,
        "volume": 1.0,
        "pre_silence": 0.1,
        "post_silence": 0.25,
    },
}

# VOICEVOX fallback
VOICEVOX_PROFILES = {
    "raphael": {
        "speaker_id": 16,          # 九州そら ノーマル
        "pitch": -0.02,
        "intonation": 1.0,         # natural prosody (no robotic flatness)
        "speed": 0.97,
        "volume": 1.0,
        "pre_silence": 0.12,
        "post_silence": 0.35,
    },
    "jarvis": {
        "speaker_id": 11,          # 玄野武宏 ノーマル
        "pitch": -0.02,
        "intonation": 1.0,
        "speed": 1.03,
        "volume": 1.0,
        "pre_silence": 0.1,
        "post_silence": 0.2,
    },
}


def _ping(url: str) -> bool:
    try:
        requests.get(url, timeout=1)
        return True
    except Exception:
        return False


def _preprocess(text: str) -> str:
    """Add natural pauses for fluency.

    - 《タグ》 followed by space → 《タグ》、 (pause after tag)
    - ■ headings → comma after for break
    - Long sentences without punctuation → insert subtle 、
    """
    # Pause after tag
    text = re.sub(r'(《[^》]+》)\s*', r'\1、', text)
    # Pause after section header
    text = re.sub(r'(■[^:：]+[:：])\s*', r'\1、', text)
    # End each numbered item with proper sentence end
    text = re.sub(r'(\d+\.)\s*', r'\1 ', text)
    return text.strip()


# ── TTS dispatcher ──────────────────────────────────────────────────
def speak(text: str, persona: str = "raphael", engine: str = "auto"):
    """Speak text with persona-appropriate voice. Auto-picks best engine."""
    text = _preprocess(text)
    if engine == "auto":
        if _ping(AIVIS_URL):
            engine = "aivis"
        elif _ping(VOICEVOX_URL):
            engine = "voicevox"
        else:
            engine = "say"
        print(f"[voice] engine: {engine}")

    if engine == "aivis":
        _speak_aivis(text, persona)
    elif engine == "voicevox":
        _speak_voicevox(text, persona)
    else:
        _speak_say(text, persona)


def _speak_aivis(text: str, persona: str):
    profile = AIVIS_PROFILES.get(persona, AIVIS_PROFILES["raphael"])
    try:
        q = requests.post(f"{AIVIS_URL}/audio_query",
                          params={"text": text, "speaker": profile["style_id"]},
                          timeout=20).json()
        q["pitchScale"]        = profile["pitch"]
        q["intonationScale"]   = profile["intonation"]
        q["speedScale"]        = profile["speed"]
        q["volumeScale"]       = profile["volume"]
        q["prePhonemeLength"]  = profile["pre_silence"]
        q["postPhonemeLength"] = profile["post_silence"]
        if "tempoDynamicsScale" in q:
            q["tempoDynamicsScale"] = profile.get("tempo_dynamics", 1.0)
        wav = requests.post(f"{AIVIS_URL}/synthesis",
                            params={"speaker": profile["style_id"]},
                            json=q, timeout=60).content
        _play(wav)
    except Exception as e:
        print(f"[voice] AivisSpeech error: {e}, falling back to VOICEVOX")
        _speak_voicevox(text, persona)


def _speak_voicevox(text: str, persona: str):
    profile = VOICEVOX_PROFILES.get(persona, VOICEVOX_PROFILES["raphael"])
    try:
        q = requests.post(f"{VOICEVOX_URL}/audio_query",
                          params={"text": text, "speaker": profile["speaker_id"]},
                          timeout=15).json()
        q["pitchScale"]        = profile["pitch"]
        q["intonationScale"]   = profile["intonation"]
        q["speedScale"]        = profile["speed"]
        q["volumeScale"]       = profile["volume"]
        q["prePhonemeLength"]  = profile["pre_silence"]
        q["postPhonemeLength"] = profile["post_silence"]
        wav = requests.post(f"{VOICEVOX_URL}/synthesis",
                            params={"speaker": profile["speaker_id"]},
                            json=q, timeout=30).content
        _play(wav)
    except Exception as e:
        print(f"[voice] VOICEVOX error: {e}, falling back to say")
        _speak_say(text, persona)


def _speak_say(text: str, persona: str):
    voice = "Kyoko" if persona == "raphael" else "Otoya"
    subprocess.run(["say", "-v", voice, "-r", "180", text])


def _play(wav_bytes: bytes):
    if sf and sd:
        data, sr = sf.read(io.BytesIO(wav_bytes))
        sd.play(data, sr); sd.wait()
    else:
        tmp = Path("/tmp/voice_out.wav")
        tmp.write_bytes(wav_bytes)
        subprocess.run(["afplay", str(tmp)])


# ── STT ──────────────────────────────────────────────────────────────
def listen(model_size: str = "small", max_seconds: int = 12,
           silence_threshold: float = 0.01, silence_duration: float = 1.5) -> str:
    if whisper is None or sd is None:
        print("[voice] whisper/sounddevice missing — returning empty")
        return ""
    print("[voice] listening…")
    sr = 16000
    chunk = int(sr * 0.1)
    buffer = []
    silent_chunks = 0
    max_silent = int(silence_duration / 0.1)
    with sd.InputStream(samplerate=sr, channels=1, dtype='float32') as stream:
        for _ in range(int(max_seconds / 0.1)):
            audio, _ = stream.read(chunk)
            buffer.append(audio.flatten())
            rms = float(np.sqrt(np.mean(audio**2)))
            if rms < silence_threshold:
                silent_chunks += 1
                if silent_chunks >= max_silent and len(buffer) > 5:
                    break
            else:
                silent_chunks = 0
    audio = np.concatenate(buffer)
    print(f"[voice] captured {len(audio)/sr:.1f}s, transcribing…")
    model = whisper.load_model(model_size)
    result = model.transcribe(audio, language="ja", fp16=False)
    text = result["text"].strip()
    print(f"[voice] you said: {text}")
    return text


if __name__ == "__main__":
    txt = sys.argv[1] if len(sys.argv) > 1 else \
        "《告》 マスター。智慧之王、ラファエル、起動致しました。" \
        "ご命令の応答をお待ち致しております。いかが致しましょうか。"
    persona = sys.argv[2] if len(sys.argv) > 2 else "raphael"
    speak(txt, persona)
