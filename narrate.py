"""Narrate an EPUB chapter by chapter. Finished chapters are kept, so a stopped run continues.
usage: narrate.py book.epub out_dir   (the voice comes from settings.json)"""
import os, posixpath, re, sys, time, zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "blockquote", "div", "tr"}
VOID = {"img", "br", "hr", "meta", "link", "input", "col"}
PAUSE = Path(__file__).with_name("pause.flag")  # created by the window
SKIP_CLASS = re.compile(r"footnote|superscript|noteref", re.I)


class Text(HTMLParser):
    """Collect (is_heading, text) blocks without notes and note numbers."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.stack, self.skip, self.head = [], [], [], 0, False

    def flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf).replace("\xad", "")).strip()
        if t:
            self.out.append((self.head, t))
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "br":
            self.buf.append(" ")
        if tag in VOID:
            return
        bad = tag in ("sup", "script", "style", "title") or bool(SKIP_CLASS.search(a.get("class") or ""))
        self.stack.append((tag, bad))
        self.skip += bad
        if tag in BLOCKS:
            self.flush()
            self.head = tag[0] == "h" and tag[1:].isdigit()

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag in BLOCKS:
            self.flush()
            self.head = False
        while self.stack:
            t, bad = self.stack.pop()
            self.skip -= bad
            if t == tag:
                break

    def handle_data(self, d):
        if not self.skip:
            self.buf.append(d)


def pages(path):
    """Text blocks of every page in reading order."""
    with zipfile.ZipFile(path) as z:
        tag = lambda e: e.tag.rpartition("}")[2]
        opf = next(e.get("full-path") for e in ET.fromstring(z.read("META-INF/container.xml")).iter() if tag(e) == "rootfile")
        root = ET.fromstring(z.read(opf))
        items = {e.get("id"): e for e in root.iter() if tag(e) == "item"}
        for ref in (e.get("idref") for e in root.iter() if tag(e) == "itemref"):
            item = items.get(ref)
            if item is None or "html" not in item.get("media-type", "html") or "nav" in (item.get("properties") or "").split():
                continue
            p = Text()
            p.feed(z.read(posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(item.get("href"))))).decode("utf-8"))
            p.flush()
            yield p.out


def chapters(path):
    """(title, blocks) per chapter. Pages without a heading continue the chapter before them,
    short pages with a heading (part titles) open the next one, so no text is lost."""
    title, blocks, lead = "", [], []
    for page in pages(path):
        head, size = next((t for h, t in page if h), ""), sum(len(t) for _, t in page)
        if head and size > 300:
            if blocks:
                yield title, blocks
            title, blocks, lead = head, lead + page, []
        elif head:
            lead += page
        elif blocks or size > 300:
            title = title or "Начало"
            blocks = blocks + lead + page
            lead = []
    if blocks:
        yield title, blocks + lead


def free_mb():
    import ctypes
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                    ("total", "avail", "page_total", "page_avail", "v_total", "v_avail", "v_ext")]
    st = Status(); st.size = ctypes.sizeof(st)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
    return st.avail // 2**20


def wait_for_memory(voice, low=700, ok=1500):
    """The laptop has 8 GB: give the voice model's memory back while others need it or while paused."""
    if (free_mb() > low or not voice.heavy) and not PAUSE.exists():
        return
    voice.free()
    while PAUSE.exists() or (voice.heavy and free_mb() < ok):
        print("~paused" if PAUSE.exists() else "~memory", flush=True)
        time.sleep(2)


def main(src, out_dir):
    import numpy as np, soundfile as sf
    import settings, voices
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    todo = list(chapters(src))
    if not todo:
        raise SystemExit("!в книге не нашлось текста")
    voice = voices.make(); SR = voice.sr
    (out / ".voice").write_text(settings.voice_label(settings.load()["voice"]), "utf-8")
    total = sum(len(t) for _, b in todo for _, t in b); done = 0; t0 = time.time(); made = 0
    for i, (title, blocks) in enumerate(todo, 1):
        name = f"{i:02d} " + re.sub(r'[<>:"/\\|?*]', "", re.sub(r"^\d+\.\s*", "", title)).strip(" .")[:80]
        dst, size = out / f"{name}.mp3", sum(len(t) for _, t in blocks)
        if not dst.exists():
            said = 0
            part = out / f"{name}.part"
            with sf.SoundFile(part, "w", SR, 1, format="MP3") as f:
                for head, t in blocks:
                    wait_for_memory(voice)
                    if head and t[-1] not in ".!?…":
                        t += "."
                    f.write(np.zeros(int(SR * (0.7 if head else 0)), "f4"))
                    f.write(voice.say(t))
                    f.write(np.zeros(int(SR * (0.8 if head else 0.3)), "f4"))
                    said += len(t); now = made + said
                    print(f"@{done + said}/{total}|{i}|{len(todo)}|{(total - done - said) / now * (time.time() - t0) / 60:.0f}|{title}", flush=True)
            os.replace(part, dst)
            made += size
        done += size
        el = time.time() - t0
        print(f"{time.strftime('%H:%M')} {i}/{len(todo)} {done * 100 // total}% {name} | left ~{(total - done) / max(made / max(el, 1), 1) / 60:.0f} min", flush=True)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except RuntimeError as e:
        print(f"!{e}", flush=True)
        sys.exit(1)
