#!/usr/bin/env python3
"""
wake_router.py — Wake-word listener that switches between personas.

Routes:
  "ジャーヴィス" / "Jarvis"         → JARVIS persona
  "ラファエル" / "智慧之王"          → 智慧之王《ラファエル》persona

Switches mid-conversation too. After wake, captures user query, sends to
appropriate persona's Agent, speaks reply with persona's voice.

Requires openWakeWord with custom models for "ジャーヴィス" and "ラファエル".
For now, falls back to keyboard input if openWakeWord unavailable.
"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from agent import Agent
from voice_io import listen, speak

try:
    from openwakeword.model import Model as WakeModel
    import sounddevice as sd
    import numpy as np
    HAS_WAKE = True
except ImportError:
    HAS_WAKE = False
    print("[wake] openwakeword not installed — falling back to keyboard")

WAKE_WORDS = {
    "jarvis":  ["jarvis", "ジャーヴィス", "ジャービス"],
    "raphael": ["raphael", "ラファエル", "智慧之王", "ちえのおう"],
}

class Router:
    def __init__(self):
        self.agents = {
            "jarvis":  Agent(persona="jarvis"),
            "raphael": Agent(persona="raphael"),
        }
        self.current = "jarvis"

    def detect(self, text: str) -> str | None:
        """Return persona name if text contains a wake word, else None."""
        low = text.lower()
        for persona, words in WAKE_WORDS.items():
            for w in words:
                if w.lower() in low:
                    return persona
        return None

    def handle(self, text: str):
        new_persona = self.detect(text)
        if new_persona and new_persona != self.current:
            self.current = new_persona
            speak(f"《告》 {new_persona} 起動致しました、マスター。" if new_persona=="raphael"
                  else "At your service, Sir.", persona=new_persona)
            return
        agent = self.agents[self.current]
        reply = agent.send(text)
        speak(reply, persona=self.current)
        print(f"[{self.current}] {reply}\n")

    def run(self):
        print(f"[router] start, current={self.current}")
        print("[router] type 'ラファエル' or 'jarvis' to switch personas")
        if not HAS_WAKE:
            # Keyboard fallback
            while True:
                try:
                    text = input(f"({self.current})> ").strip()
                except EOFError:
                    break
                if not text: continue
                self.handle(text)
        else:
            # Voice loop: wait for wake word, then capture query
            while True:
                print("[router] waiting for wake word…")
                # Stub: listen continuously, detect wake words
                text = listen()
                if not text: continue
                self.handle(text)


if __name__ == "__main__":
    Router().run()
