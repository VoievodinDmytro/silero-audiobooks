"""Voice sources for recording: built-in Silero or any OpenAI-compatible speech service.
usage: voices.py out.wav   (speaks a sample with the saved settings)"""
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request

import settings

LOCAL = "http://127.0.0.1:8123"
SAMPLE = "Проверка голоса. В 1984 году смотритель маяка записал: «Свет погас в 23 часа»."


def post(url, key, body, timeout):
    head = {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), head), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"сервис ответил {e.code}: {e.read(300).decode('utf-8', 'replace')}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"сервис {url} недоступен: {getattr(e, 'reason', e)}") from None


class Silero:
    """Uses the voice already loaded for the reader; a second copy would take another 700 MB."""
    def __init__(self, v):
        self.v, self.server, self.shared = v, None, None
        try:
            urllib.request.urlopen(LOCAL + "/health", timeout=2).close()
            self.shared = Service({"url": LOCAL + "/v1", "model": "silero-v5-ru", "voice": v["silero"], "key": ""})
            self.sr = self.shared.sr
        except (OSError, RuntimeError):
            self.own()

    def own(self):
        import silero_server
        self.shared, self.server, self.sr = None, silero_server, silero_server.SR

    @property
    def heavy(self):
        return not self.shared

    def say(self, text):
        if self.shared:
            try:
                return self.shared.say(text)
            except RuntimeError:  # the reader was closed and took its voice with it
                self.own()
        return self.server.speak(text, self.v["silero"])

    def free(self):
        if self.server:
            self.server.unload()


class Service:
    """The service gets the original text: number and stress rules here are made for Silero."""
    heavy = False

    def __init__(self, v):
        self.v, self.sr = v, 0
        self.say("Проверка.")  # tells the sample rate and fails early when the address is wrong

    def say(self, text):
        import numpy as np
        import soundfile as sf
        out = []
        for part in split(text):
            for wait in (None,) if self.v["url"].startswith(LOCAL) else (2, 10, 30, None):
                try:
                    raw = post(self.v["url"].rstrip("/") + "/audio/speech", self.v["key"],
                               {"model": self.v["model"], "voice": self.v["voice"], "input": part, "response_format": "wav"}, 300)
                    break
                except RuntimeError as e:
                    if wait is None or not self.sr or re.search(r"ответил 4(?!29)", str(e)):
                        raise
                    time.sleep(wait)
            audio, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
            self.sr = self.sr or sr
            if sr != self.sr:
                raise RuntimeError("сервис меняет частоту звука на ходу")
            out.append(audio.mean(axis=1))
        return np.concatenate(out) if out else np.zeros(self.sr // 4, "f4")

    def free(self):
        pass


def split(text, limit=1500):
    while len(text) > limit:
        cut = max(text.rfind(p, 0, limit) for p in (". ", "! ", "? ", "… "))
        cut = cut + 1 if cut > 0 else (text.rfind(" ", 0, limit) if " " in text[:limit] else limit)
        yield text[:cut].strip()
        text = text[cut:].strip()
    if re.search(r"\w", text):
        yield text


def make(v=None):
    v = v or settings.load()["voice"]
    return Silero(v) if v["source"] == "silero" else Service(v)


if __name__ == "__main__":
    import soundfile as sf
    try:
        voice = make()
        sf.write(sys.argv[1], voice.say(SAMPLE), voice.sr, subtype="PCM_16")
    except Exception as e:
        print(f"!{e}", flush=True)
        sys.exit(1)
