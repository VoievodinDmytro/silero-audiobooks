"""Drive the real window with a tiny FB2 book in a temporary folder.  usage: test_app.py [cloud]"""
import _root  # noqa: F401
import importlib.machinery, importlib.util, json, os, sys, tempfile, time
from pathlib import Path
T = Path(tempfile.mkdtemp()); os.environ["AUDIOBOOKS_TEST"] = str(T)
load = importlib.machinery.SourceFileLoader("app", str(_root.ROOT / "app.pyw"))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("app", load)); load.exec_module(app)
import books, soundfile as sf
said = []
for n in ("showinfo", "showwarning"): setattr(app.messagebox, n, lambda t, m: said.append(m))
app.messagebox.askyesno = lambda t, m: said.append(m) or True
para = "Маяк стоял на краю мыса, и каждый вечер смотритель поднимался наверх, чтобы зажечь лампу для рыбаков. "
sec = "".join(f"<section><title><p>Глава {i}. Маяк</p></title>" + f"<p>{para * 4}</p>" * 6 + "</section>" for i in (1, 2, 3))
book = T / "Тест & маяк.fb2"
book.write_text(f'<?xml version="1.0" encoding="utf-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info><book-title>Маяк</book-title><lang>ru</lang></title-info></description><body>{sec}</body></FictionBook>', "utf-8")
(T / "bad.epub").write_text("not a zip"); (T / "x.txt").write_text("x")
root = app.TkinterDnD.Tk(); a = app.App(root); name = "Тест & маяк"
def until(f, limit=240, what=""):
    t = time.time()
    while not f():
        root.update(); time.sleep(.05)
        assert time.time() - t < limit, (what, a.text["text"], a.state)
def check(what, ok): print("ok  " if ok else "FAIL", what, flush=True); globals().__setitem__("bad", globals().get("bad", 0) + (not ok))
mp3 = lambda: list((books.DONE / name).glob("*.mp3"))
a.add([str(book), str(T / "x.txt")]); a.add([str(book)]); a.add([str(T / "bad.epub")])
check("add copies, rejects txt and duplicates", book.exists() and name in books.library() and len(said) == 2 and "x.txt" in said[0] and "уже есть" in said[1])
until(lambda: a.left.exists(name), what="list"); a.left.selection_set(name)
a.left.selection_set("bad"); a.narrate(); until(lambda: a.job is None); check("broken book gives an error: " + a.text["text"], a.failed.get("bad") == "ошибка")
a.left.selection_set(name)
if "cloud" in sys.argv:
    a.generate(name); until(lambda: a.job is None, 150, "summary"); s = books.SUMMARIES / f"{name}.json"
    check("summaries: " + a.text["text"], s.exists() and len(json.loads(s.read_text("utf-8"))) == 3)
    if s.exists(): print(json.dumps(json.loads(s.read_text("utf-8")), ensure_ascii=False)[:700])
import summarize, settings, dialogs
d = dialogs.Summaries(root, name, a.generate); root.update(); files = list(d.titles)
check("editor lists chapters", len(files) == 3)
d.text.delete("1.0", "end"); d.text.insert("1.0", "Моя выжимка.\n\nВторой абзац."); d.list.selection_set(files[1]); root.update()
check("own summary is saved", summarize.read(name).get(files[0]) == ["Моя выжимка.", "Второй абзац."] and d.typed() != "Моя выжимка.\n\nВторой абзац.")
d.close(); import zipfile; z = zipfile.ZipFile(books.listening_copy(name)); check("own summary is in the book", any("Моя выжимка." in z.read(n).decode() for n in z.namelist() if n.endswith("xhtml")))
w = dialogs.Settings(root); root.update(); w.vars["voice", "silero"][0].set("Айдар"); w.done(); check("settings are saved", settings.load()["voice"]["silero"] == "aidar" and settings.load()["summary"]["length"] == "medium")
a.narrate(); until(lambda: len(mp3()) >= 1, 300, "first chapter")
a.toggle_pause(); until(lambda: a.text["text"].endswith("пауза"), 60, "pause"); n = len(mp3()); t = time.time(); until(lambda: time.time() - t > 4); check("pause holds", len(mp3()) == n)
a.toggle_pause(); until(lambda: "глава" in a.text["text"], 120, "resume"); check("resume", True)
a.cancel(); until(lambda: a.job is None, 20, "stop"); check("stop keeps chapters: " + a.text["text"], 1 <= len(mp3()) < 3 and name not in books.done())
stamp = {p.name: p.stat().st_mtime_ns for p in mp3()}
a.narrate(); until(lambda: a.job is None, 400, "finish")
check("continue without redoing", len(mp3()) == 3 and all((books.DONE / name / k).stat().st_mtime_ns == v for k, v in stamp.items()))
check("book stays in the library, recording is complete", name in books.library() and name in books.done() and not list((books.DONE / name).glob("*.part")))
print([(p.name, round(sf.info(p).duration)) for p in sorted(mp3())]); until(lambda: a.right.exists(name))
check("books without a recording come first", a.left.get_children() == ("bad", name) and a.left.set(name, "state").endswith("+ MP3"))
(T / "in" / "яяя.epub").write_text("x"); a.refresh(); check("sort", a.left.get_children() == ("bad", "яяя", name)); a.sort(True); check("sort by name", a.left.get_children() == ("bad", name, "яяя"))
a.left.selection_set("bad"); root.update(); check("no recording, nothing linked", a.right.selection() == ()); a.left.selection_set(name); root.update(); check("left selects right", a.right.selection() == (name,))
a.left.selection_set("bad"); root.update(); a.right.selection_set(name); root.update(); check("right selects left", a.left.selection() == (name,))
a.narrate(); check("finished book is not narrated again", a.job is None and "уже записана" in said[-1]); root.destroy()
print("FAILED" if globals().get("bad") else "all passed"); sys.exit(bool(globals().get("bad")))
