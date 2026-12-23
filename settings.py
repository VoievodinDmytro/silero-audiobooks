"""User choices, kept in settings.json next to the program. The file may hold service keys: never commit it."""
import json
import os
from pathlib import Path

FILE = Path(os.environ.get("AUDIOBOOKS_TEST") or Path(__file__).resolve().parent) / "settings.json"
SILERO = {"eugene": "Евгений", "aidar": "Айдар", "baya": "Байя", "kseniya": "Ксения", "xenia": "Ксения 2"}
LENGTHS = {"short": ("Коротко", "1–2 коротких абзаца, всего 30–60 слов"),
           "medium": ("Средне", "2–4 коротких абзаца, всего 60–120 слов"),
           "long": ("Подробно", "4–6 абзацев, всего 150–250 слов")}
STYLES = {"plain": ("Нейтрально", "спокойный нейтральный тон"),
          "simple": ("Простыми словами", "простые слова, термины сразу объясняй"),
          "study": ("Для учёбы", "выдели ключевые понятия и вопросы, на которые отвечает глава")}
DEFAULT = {
    "voice": {"source": "silero", "silero": "eugene", "url": "http://127.0.0.1:8880/v1", "model": "", "voice": "", "key": ""},
    "summary": {"source": "claude", "claude_model": "sonnet", "url": "http://127.0.0.1:11434/v1", "model": "", "key": "",
                "length": "medium", "style": "plain", "no_spoilers": True, "extra": ""},
}


def load():
    try:
        saved = json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {part: {**values, **saved.get(part, {})} for part, values in DEFAULT.items()}


def save(data):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, FILE)


def voice_label(v):
    return f"Silero, {SILERO[v['silero']]}" if v["source"] == "silero" else f"{v['voice'] or v['model']} ({v['url']})"


def is_local(url):
    return url.split("//")[-1].split("/")[0].rsplit(":", 1)[0] in ("127.0.0.1", "localhost", "[::1]")
