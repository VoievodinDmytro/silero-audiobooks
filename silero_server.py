"""OpenAI-compatible speech server for the Silero Russian voices. Local only."""
import base64, difflib, gc, io, json, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from num2words import num2words

ROOT = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", 8123
SR = 48000
VOICES = ["eugene", "aidar", "baya", "kseniya", "xenia"]
IDLE_UNLOAD_S = 600  # the laptop has 8 GB, so the model is dropped when unused
MAX_CHARS = 600      # Silero rejects long inputs
TYPES = {"mp3": ("MP3", "audio/mpeg"), "wav": ("WAV", "audio/wav"), "flac": ("FLAC", "audio/flac")}

torch.set_num_threads(2)
_lock = threading.Lock()
_model, _last_used = None, 0.0

LATIN = dict(zip("abcdefghijklmnopqrstuvwxyz",
                 "а б к д е ф г х и дж к л м н о п к р с т у в в кс и з".split()))


# Endings of the ordinal in "в 1984 году", "XVII века", taken from the noun that follows.
ENDING = {"год": "ый", "года": "ого", "году": "ом", "годом": "ым", "годы": "ые", "годов": "ых", "годах": "ых", "годам": "ым",
          "век": "ый", "века": "ого", "веке": "ом", "веком": "ым", "веков": "ых", "веках": "ых"}
NOUN = "|".join(sorted(ENDING, key=len, reverse=True))
DATE = re.compile(rf"\b(\d{{3,4}}|[IVX]+)(?:\s*([—-]|и)\s*(\d{{3,4}}|[IVX]+))?(-(?:х|е|го|м|й))?\s+({NOUN})\b")


def roman(s):
    v = [{"I": 1, "V": 5, "X": 10}[c] for c in s]
    return sum(-a if b > a else a for a, b in zip(v, v[1:] + [0]))


def ordinal(number, ending):
    words = num2words(roman(number) if number[0] in "IVX" else int(number), lang="ru", to="ordinal").split()
    last = words[-1]
    if last == "третий":
        last = "трет" + {"ый": "ий", "ого": "ьего", "ом": "ьем", "ым": "ьим", "ые": "ьи", "ых": "ьих", "ая": "ья", "ую": "ью"}[ending]
    elif ending != "ый":
        last = last[:-2] + ending
    return " ".join(words[:-1] + [last])


def say_date(m):
    first, dash, second, plural, noun = m.groups()
    # "в 1929 и 1930 годах" is singular for each year; "в 1980-х годах" is plural.
    ending = "ом" if noun in ("годах", "веках") and not plural else ENDING[noun]
    # A cardinal like "300 годов" never precedes "год/году" in these forms, so ordinals are safe here.
    out = ordinal(first, ending)
    if second:
        out += f" {dash} " + ordinal(second, ending)
    return f"{out} {noun}"


LETTERS = dict(zip("АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЭЮЯ",
    "а бэ вэ гэ дэ е жэ зэ и ий ка эль эм эн о пэ эр эс тэ у эф ха цэ че ша ща э ю я".split()))
LATIN_NAMES = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "а бэ цэ дэ е эф гэ аш и джей ка эль эм эн о пэ ку эр эс тэ у вэ дубль-вэ икс игрек зет".split()))
AS_WORD = {"ВИЧ", "СПИД", "ВУЗ", "НАТО", "НАСА", "ГУЛАГ"}  # read as words, not letter by letter
PLAIN_CAPS = {"НЕ", "НИ", "НО", "НА", "ТО", "ВСЕ", "ВСЁ", "ЭТО", "ЕСЛИ", "ОН", "ОНА", "ОНИ", "МЫ", "ВЫ", "ТЫ", "ГДЕ", "КАК", "ЧТО", "КТО", "ДА", "НЕТ", "УЖЕ", "ТАК", "ТАМ", "МОЙ", "ЕГО", "ИХ", "ОБА", "ДВА", "ТРИ", "ИЛИ", "ПРИ", "ДЛЯ", "БЕЗ", "ВОТ"}


def acronym(m):
    w = m[0]
    if w == "США":
        return "сэ шэ а"
    if w in AS_WORD or w in PLAIN_CAPS:
        return w.lower()
    return " ".join(LETTERS[c] for c in w)


def many(n, one, few, lots):
    n = abs(int(n)) % 100
    return lots if 10 < n < 20 else one if n % 10 == 1 else few if n % 10 in (2, 3, 4) else lots


def compound(m):
    """30-летний, 50-процентный: the number joins the word in the genitive."""
    n = int(m[1])
    g = "" if n == 1 else num2words(n, lang="ru", case="g").replace(" ", "")
    return {100: "сто", 90: "девяносто", 1000: "тысяче"}.get(n, g or "одно") + m[2]


def expand(t):
    t = re.sub(r"\bт\.\s*е\.", "то есть", t)
    t = re.sub(r"\bи\s+т\.\s*д\.", "и так далее", t)
    t = re.sub(r"\bи\s+т\.\s*п\.", "и тому подобное", t)
    t = re.sub(r"\bи\s+др\.", "и другие", t)
    t = re.sub(r"\bт\.\s*к\.", "так как", t)
    t = re.sub(r"\b(см|См)\.", "смотри", t)
    t = re.sub(r"\b[Рр]ис\.\s*(?=\d)", "рисунок ", t)
    t = re.sub(r"\b(в|во|о|об|на)(\s[^.;]{0,20}?\d+-х)\s*гг\.", r"\1\2 годах", t, flags=re.I)
    t = re.sub(r"(\d(?:-х)?)\s*гг\.", r"\1 годов", t)
    t = re.sub(r"\b(в|В)\s+(\d{4})\s*г\.", r"\1 \2 году", t)
    t = re.sub(r"(\d{4})\s*г\.", r"\1 года", t)
    t = re.sub(r"\$(\d+),(\d\d)\b", lambda m: f"{m[1]} {many(m[1], 'доллар', 'доллара', 'долларов')} {int(m[2])} {many(m[2], 'цент', 'цента', 'центов')}", t)
    t = re.sub(r"\$(\d+(?:[ \u00a0]\d{3})*)", lambda m: f"{m[1]} " + many(re.sub(r"\D", "", m[1]), "доллар", "доллара", "долларов"), t)
    t = re.sub(r"(\d+)\s*[–—-]\s*(\d+)(?=\s*%)", r"\1 — \2", t)
    t = re.sub(r"(\d+(?:[,.]\d+)?)\s*%", lambda m: f"{m[1]} " + ("процента" if re.search("[,.]", m[1]) else many(m[1], "процент", "процента", "процентов")), t)
    t = re.sub(r"(\d+)[-–](летн\w*|процентн\w*|минутн\w*|секундн\w*|месячн\w*|дневн\w*|часов\w*|кратн\w*|недельн\w*|этажн\w*|метров\w*|тысячн\w*)", compound, t)
    return t


SUFFIX = {"х": "ых", "е": "ые", "го": "ого", "м": "ом", "й": "ый", "я": "ая", "ю": "ую"}


def load_stress():
    """stress.txt lines: `plain phrase = phrase with + before the stressed vowel`."""
    pairs = []
    path = ROOT / "stress.txt"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.startswith("#"):
                a, b = (x.strip() for x in line.split("=", 1))
                pairs.append((re.compile(rf"(?<!\w){re.escape(a)}(?!\w)", re.I), b))
    return pairs


def clean(t):
    t = t.replace("\xa0", " ").replace("\u0301", "").replace("–", "—")
    t = DATE.sub(say_date, expand(t))
    t = re.sub(r"\b(\d+)-(х|е|го|м|й|я|ю)\b", lambda m: ordinal(m[1], SUFFIX[m[2]]), t)
    t = re.sub(r"\b(?!XX\b)[IVX]{2,}\b", lambda m: str(roman(m[0])), t)
    t = re.sub(r"\bN\s*(?=\d)|№\s*", "номер ", t)
    t = re.sub(r"(?<=\d)[ \u202f](?=\d{3}\b)", "", t)
    t = re.sub(r"(\d+)[,.](\d+)", lambda m: num2words(float(f"{m[1]}.{m[2]}"), lang="ru"), t)
    t = re.sub(r"\d+", lambda m: num2words(int(m[0]), lang="ru"), t)
    t = t.replace("%", " процентов").replace("°", " градусов ")
    t = re.sub(r"\b[А-ЯЁ]{2,5}\b", acronym, t)
    t = re.sub(r"\b[A-Z]{1,2}\b", lambda m: " ".join(LATIN_NAMES[c] for c in m[0]), t)
    t = re.sub(r"[A-Za-z]", lambda m: LATIN[m[0].lower()], t)
    for pattern, repl in load_stress():
        t = pattern.sub(repl, t)
    # Silero has no pause for brackets, a comma gives one.
    t = re.sub(r"\s*[(\[]\s*", ", ", t)
    t = re.sub(r"\s*[)\]]", ",", t)
    t = re.sub(r"^[,\s]+|,(?=\s*[,.!?:;…])|(?<=[.!?…]),", "", t)
    t = re.sub(r"[^А-Яа-яЁё+\s.,!?:;…—\-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def chunks(t):
    buf = ""
    for s in re.split(r"(?<=[.!?…])\s+", t):
        while len(s) > MAX_CHARS:
            cut = max(s.rfind(",", 0, MAX_CHARS), s.rfind(" ", 0, MAX_CHARS) if "," not in s[:MAX_CHARS] else -1)
            cut = cut if cut > 0 else MAX_CHARS - 1
            if buf:
                yield buf
                buf = ""
            yield s[:cut + 1].strip()
            s = s[cut + 1:].strip()
        if buf and len(buf) + len(s) > MAX_CHARS:
            yield buf
            buf = ""
        buf = (buf + " " + s).strip()
    if buf:
        yield buf


class Listening:
    """Passes calls to the voice network and keeps the length of every sound, which the package throws away."""
    def __init__(self, net):
        self.net, self.sounds = net, None

    def __getattr__(self, name):
        return getattr(self.net, name)

    def __call__(self, **kw):
        out = self.net(**kw)
        self.sounds = kw["sequence"][0].tolist(), out[1].reshape(-1).tolist()
        return out


def spoken_words(pack, net, seconds):
    """[(word, start, end)] of the last phrase, or [] when the lengths do not add up to the sound."""
    ids, lengths = net.sounds
    if len(ids) != len(lengths) or abs(sum(lengths) * pack.window - seconds) > 0.1:
        return []
    out, at, word, start = [], 0.0, "", 0.0
    for i, n in zip(ids, lengths):
        c = pack.id_to_symbol[i]
        if re.match("[а-яё+-]", c):
            if not word:
                start = at
            word += c
        elif word:
            out.append((word, start, at))
            word = ""
        at += n * pack.window
    return [(w.replace("+", ""), a, b) for w, a, b in out if re.search("[а-яё]", w)]


def written_words(text, spoken):
    """Give the words as written ("1984", "США") the time of what was said for them."""
    norm = lambda w: re.sub(r"[\W_]", "", w.lower()).replace("ё", "е")
    words = [w for w in text.split() if norm(w)]
    if not words or not spoken:
        return []
    times = [None] * len(words)
    for op, a, b, c, d in difflib.SequenceMatcher(None, [norm(w) for w in words], [norm(w) for w, *_ in spoken], False).get_opcodes():
        if op == "equal":
            times[a:b] = [t[1:] for t in spoken[c:d]]
        elif b > a:
            if d > c:
                start, end = spoken[c][1], spoken[d - 1][2]
            elif a:  # not pronounced: share the time of the word before
                a -= 1
                start, end = times[a]
            else:
                start, end = 0.0, max(spoken[0][1], 0.02)
            size = [len(norm(w)) for w in words[a:b]]
            for i in range(a, b):
                step = (end - start) * size[i - a] / sum(size[i - a:])
                times[i] = start, start + step
                start += step
    return [{"text": w, "start": round(x, 4), "end": round(max(y, x + 0.001), 4)} for w, (x, y) in zip(words, times)]


def speak(text, voice):
    return speak_timed(text, voice)[0]


def speak_timed(text, voice):
    global _model, _last_used
    parts = [c for c in chunks(clean(text)) if re.search("[А-Яа-яЁё]", c)]
    if not parts:
        return np.zeros(SR // 4, "f4"), []
    with _lock:
        if _model is None:
            _model = torch.package.PackageImporter(str(ROOT / "model/v5_6_ru.pt")).load_pickle("tts_models", "model")
            _model.to(torch.device("cpu"))
            for pack in _model.packages:
                pack.models = [Listening(net) for net in pack.models]
        pack = _model.packages[_model.speaker_to_package[voice]]
        net = pack.models[pack.speaker_to_model[voice]]
        audio, spoken, at, timed = [], [], 0.0, True
        for c in parts:
            sound = _model.apply_tts(text=c, speaker=voice, sample_rate=SR).numpy().astype("f4") * 0.85
            said = spoken_words(pack, net, len(sound) / SR)
            timed = timed and bool(said)
            spoken += [(w, at + a, at + b) for w, a, b in said]
            audio += [sound, np.zeros(int(SR * 0.15), "f4")]
            at += len(sound) / SR + 0.15
        _last_used = time.time()
    return np.concatenate(audio), written_words(text, spoken) if timed else []


def unload():
    global _model
    with _lock:
        _model = None
        gc.collect()


def unload_when_idle():
    global _model
    while True:
        time.sleep(30)
        with _lock:
            if _model is not None and time.time() - _last_used > IDLE_UNLOAD_S:
                _model = None
                gc.collect()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send(self, code, body, ctype="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        if path == "/v1/audio/voices":
            self.send(200, {"voices": VOICES})
        elif path == "/v1/models":
            self.send(200, {"object": "list", "data": [{"id": "silero-v5-ru", "object": "model"}]})
        elif path == "/health":
            self.send(200, {"ok": True, "loaded": _model is not None})
        else:
            self.send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.split("?")[0] != "/v1/audio/speech":
            return self.send(404, {"error": {"message": "not found"}})
        try:
            req = json.loads(raw)
            voice = req.get("voice") if req.get("voice") in VOICES else VOICES[0]
            fmt, ctype = TYPES.get(req.get("response_format"), TYPES["mp3"])
            buf = io.BytesIO()
            sound, words = speak_timed(str(req["input"]), voice)
            sf.write(buf, sound, SR, format=fmt)
            if "word" in (req.get("timestamp_granularities") or []):
                self.send(200, {"audio": base64.b64encode(buf.getvalue()).decode(), "words": words})
            else:
                self.send(200, buf.getvalue(), ctype)
        except (KeyError, ValueError) as e:
            self.send(400, {"error": {"message": f"{type(e).__name__}: {e}"}})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=unload_when_idle, daemon=True).start()
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
