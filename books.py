"""Two storages: LIBRARY keeps every book, DONE keeps recordings (one folder per book). The name links them."""
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEST = os.environ.get("AUDIOBOOKS_TEST")  # tests work in their own folder
LIBRARY = Path(TEST) / "in" if TEST else Path.home() / "Documents" / "Книги для прослушивания"
DONE = Path(TEST) / "done" if TEST else Path.home() / "Music" / "Аудиокниги"
READY = Path(TEST or ROOT) / "ready"  # copies for the reader: summaries added, notes removed
SUMMARIES = Path(TEST or ROOT) / "summaries"
MARK = ".complete"  # written when every chapter is recorded
EXT = re.compile(r"(\.fb2\.zip|\.fb2|\.epub)$", re.I)


def base(path):
    return EXT.sub("", Path(path).name).strip(" .")


def library():
    LIBRARY.mkdir(parents=True, exist_ok=True)
    return {base(p): p for p in sorted(LIBRARY.iterdir()) if p.is_file() and EXT.search(p.name)}


def done():
    """Complete recordings, and folders with recordings that have no book in the library."""
    DONE.mkdir(parents=True, exist_ok=True)
    ours = library()
    return {d.name: d for d in sorted(DONE.iterdir())
            if d.is_dir() and ((d / MARK).exists() or d.name not in ours) and any(d.glob("*.mp3"))}


def source(name):
    """The book file, wherever it is now."""
    if name in library():
        return library()[name]
    folder = DONE / name
    return next((p for p in sorted(folder.iterdir()) if EXT.search(p.name)), None) if folder.is_dir() else None


def add(path):
    """Copy a book to the library. The user's own file stays where it was."""
    path = Path(path)
    if not EXT.search(path.name):
        raise ValueError("подходят только FB2 и EPUB")
    name = base(path)
    if source(name) or (DONE / name).exists():
        raise ValueError("такая книга уже есть")
    LIBRARY.mkdir(parents=True, exist_ok=True)
    tmp = LIBRARY / (path.name + ".copying")
    shutil.copy2(path, tmp)
    os.replace(tmp, LIBRARY / (name + EXT.search(path.name)[1]))
    return name


def finish(name):
    (DONE / name / MARK).touch()


def listening_copy(name):
    from fb2epub import convert
    from prepare import main as prepare
    src, summary, dst = source(name), SUMMARIES / f"{name}.json", READY / f"{name}.epub"
    if not src:
        raise ValueError("файл книги не найден")
    newest = max(p.stat().st_mtime for p in (src, summary) if p.exists())
    if dst.exists() and dst.stat().st_mtime >= newest:
        return dst
    READY.mkdir(exist_ok=True)
    raw, tmp = READY / f"{name}.raw", READY / f"{name}.tmp"
    try:
        if not src.name.lower().endswith(".epub"):
            convert(str(src), raw)
        prepare(str(raw if raw.exists() else src), str(summary) if summary.exists() else None, tmp)
        os.replace(tmp, dst)
    finally:
        raw.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    return dst
