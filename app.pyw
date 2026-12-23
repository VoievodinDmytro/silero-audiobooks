"""Audiobooks window: every book on the left, its recording on the right."""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import books  # noqa: E402
import dialogs  # noqa: E402
import player  # noqa: E402
import reader  # noqa: E402
import settings  # noqa: E402
from narrate import PAUSE  # noqa: E402
from tkinterdnd2 import DND_FILES, TkinterDnD  # noqa: E402

TITLE = "Аудиокниги"
FLAGS = 0x08000000 | 0x00004000  # no console window, below normal priority
CLOUD = "Текст книги «{}» отправится на обработку: {}.\n\nОтправить?"


class App:
    def __init__(self, root):
        self.root, self.jobs, self.job, self.proc, self.player = root, [], None, None, None
        self.events, self.shown, self.state, self.failed = queue.Queue(), None, {}, {}
        PAUSE.unlink(missing_ok=True)
        root.title(TITLE)
        root.geometry("1120x640")
        root.minsize(820, 420)
        root.columnconfigure((0, 1), weight=1, uniform="c")
        root.rowconfigure(0, weight=1)
        self.left = self.panel(0, "Библиотека: все книги", [
            ("Подготовить к чтению", self.prepare), ("Добавить книгу…", self.pick), ("Записать в MP3", self.narrate), ("Выжимки…", lambda: self.summarize(self.left)),
            ("Читать с голосом", lambda: self.read(self.left)), ("Папка", lambda: os.startfile(books.LIBRARY))])
        self.right = self.panel(1, "Готовые аудиозаписи", [
            ("Слушать", self.play), ("Читать с голосом", lambda: self.read(self.right)),
            ("Выжимки…", lambda: self.summarize(self.right)), ("Папка", self.folder), ("Настройки", self.settings)])
        self.right.bind("<Double-1>", lambda e: self.play())
        self.by_name = False
        self.left.heading("#0", command=lambda: self.sort(True))
        self.left.heading("state", command=lambda: self.sort(False))
        self.left.bind("<<TreeviewSelect>>", lambda e: self.link(self.left, self.right))
        self.right.bind("<<TreeviewSelect>>", lambda e: self.link(self.right, self.left))
        bar = ttk.Frame(root, padding=(12, 0, 12, 12))
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.text = ttk.Label(bar, text="Перетащи сюда книги FB2 или EPUB")
        self.text.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.progress = ttk.Progressbar(bar, maximum=1000)
        self.progress.grid(row=1, column=0, sticky="ew")
        self.pause = ttk.Button(bar, text="Пауза", command=self.toggle_pause, state="disabled")
        self.pause.grid(row=1, column=1, padx=(8, 0))
        self.stop = ttk.Button(bar, text="Остановить", command=self.cancel, state="disabled")
        self.stop.grid(row=1, column=2, padx=(8, 0))
        root.drop_target_register(DND_FILES)
        root.dnd_bind("<<Drop>>", lambda e: self.add(root.tk.splitlist(e.data)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.access = threading.Lock()
        self.tick()
        self.poll()
        if not os.environ.get("AUDIOBOOKS_TEST"):
            threading.Thread(target=self.share, daemon=True).start()

    def panel(self, col, title, buttons):
        f = ttk.LabelFrame(self.root, text=title, padding=8)
        f.grid(row=0, column=col, sticky="nsew", padx=(12, 6) if col == 0 else (6, 12), pady=12)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        tree = ttk.Treeview(f, columns=("state",), selectmode="browse")
        tree.heading("#0", text="Книга", anchor="w")
        tree.heading("state", text="Состояние", anchor="w")
        tree.column("#0", width=260)
        tree.column("state", width=215, stretch=False)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(f, command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scroll.set)
        for sign, colour in (("✓", "#137333"), ("⏳", "#1a73e8"), ("◐", "#b06000"), ("○", "#5f6368"), ("✕", "#c5221f")):
            tree.tag_configure(sign, foreground=colour)
        if col == 0:
            self.left_frame = f
        row = ttk.Frame(f)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        # The main action of each list stands out, native buttons cannot be coloured.
        label, command = buttons[0]
        tk.Button(row, text=label, command=command, bg="#1a73e8", fg="white", activebackground="#1558b0", activeforeground="white",
                  relief="flat", bd=0, pady=8, cursor="hand2", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="ew", padx=2, pady=(2, 6))
        for i, (label, command) in enumerate(buttons[1:]):
            ttk.Button(row, text=label, command=command).grid(row=1 + i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
            row.columnconfigure(i % 3, weight=1)
        return tree

    # ---- lists
    def refresh(self):
        """Folders are the only truth: books put there by hand appear as well."""
        try:
            ready = books.done()
            voiced, self.partial = reader.prepared(), reader.marks("partial")
            left = [(n, self.status(n, ready, voiced)) for n in sorted(
                books.library(), key=lambda n: (not self.by_name and (n in ready or n in voiced), n.lower()))]
            count = len(set(voiced) & {n for n, _ in left})
            self.left_frame["text"] = f"Библиотека: книг {len(left)}, готовы заранее {count}"
            right = [(n, f"глав: {len(list(d.glob('*.mp3')))}") for n, d in ready.items()]
            if (left, right) != self.shown:
                self.shown = (left, right)
                for tree, rows in ((self.left, left), (self.right, right)):
                    old = tree.selection()
                    tree.delete(*tree.get_children())
                    for n, s in rows:
                        tree.insert("", "end", iid=n, text=n, values=(s,), tags=(s[0],))
                    if old and tree.exists(old[0]):
                        tree.selection_set(old[0])
        except OSError:
            pass  # a file is being changed, the next pass sees it

    def tick(self):
        self.refresh()
        self.root.after(2000, self.tick)

    def share(self):
        """Both programs show the same books in the same states: whenever the reader is open, new books
        go to it and all books are sorted into its folders."""
        filed, may_ask = None, True
        while True:
            try:
                sent, bad = reader.share()
                if sent and not self.job:
                    self.events.put(("info", f"Передано в OpenReader книг: {len(sent)}"))
                for name, error in bad:
                    self.failed[name] = "не читается"
                    self.events.put(("info", f"«{name}» не читается: {error}"))
                if not reader.alive():
                    filed = None
                elif (wanted := self.folders()) != filed and (may_ask or reader.TOKENS.exists()):
                    with self.access:
                        asked = []
                        try:
                            missing = reader.file_books(reader.Api(lambda s: (asked.append(s), self.events.put(("info", s)))), wanted)
                            filed = None if missing else wanted
                            if asked:
                                self.events.put(("info", "Доступ есть, книги разложены по папкам в OpenReader"))
                        except Exception as e:
                            if asked:  # not allowed: ask again only after a restart or with the button
                                may_ask = False
                                reader.TOKENS.unlink(missing_ok=True)
                                self.events.put(("info", f"Папки в OpenReader не обновляются: {e}"))
                            raise
            except Exception:
                (ROOT / "share.log").write_text(traceback.format_exc(), "utf-8")
                sent = []
            time.sleep(12 if sent else 10)

    def folders(self):
        busy = {j[1] for j in [self.job, *self.jobs] if j and j[0] == "reader"}
        ready = reader.prepared()
        return {doc: "busy" if n in busy else "ready" if n in ready else "live" for n, doc in reader.marks("added").items()}

    def sort(self, by_name):
        """Click on "Книга" sorts by name, on "Состояние" puts books without a recording first."""
        self.by_name = by_name
        self.refresh()

    def link(self, tree, other):
        """Show the same book in the other list."""
        name = tree.selection()[0] if tree.selection() else None
        if name is None or other.selection() == (name,):
            return
        if other.exists(name):
            other.selection_set(name)
            other.see(name)
        else:
            other.selection_set(())

    def status(self, name, ready, voiced):
        if self.job and self.job[1] == name:
            return self.state.get("short", "⏳ готовится")
        if any(j[1] == name for j in self.jobs):
            return "⏳ в очереди"
        if name in self.failed:
            return "✕ " + self.failed[name]
        mp3 = " + MP3" if name in ready else ""
        if name in voiced:
            return "✓ готова заранее" + mp3
        if name in self.partial:
            done, total = map(int, self.partial[name].split("/"))
            return f"◐ готово {done / total:.0%}, дальше на ходу" + mp3
        return "○ озвучится на ходу" + mp3

    def chosen(self, tree):
        if tree.selection():
            return tree.selection()[0]
        messagebox.showinfo(TITLE, "Сначала выбери книгу в списке.")

    # ---- actions
    def pick(self):
        self.add(filedialog.askopenfilenames(title="Выбери книги", filetypes=[("Книги", "*.fb2 *.epub *.zip")]))

    def add(self, paths):
        bad = []
        for p in paths:
            try:
                books.add(p)
            except Exception as e:
                bad.append(f"{Path(p).name}: {e}")
        if bad:
            messagebox.showwarning(TITLE, "Не добавлено:\n" + "\n".join(bad))

    def put(self, kind, name):
        if self.job == (kind, name) or (kind, name) in self.jobs:
            return
        self.failed.pop(name, None)
        self.jobs.append((kind, name))
        self.next()

    def prepare(self):
        name = self.chosen(self.left)
        if name in reader.prepared():
            self.read(self.left)
        elif name:
            self.put("reader", name)

    def narrate(self):
        name = self.chosen(self.left)
        if name in books.done():
            messagebox.showinfo(TITLE, "Эта книга уже записана, запись справа.")
        elif name and self.same_voice(name):
            self.put("voice", name)

    def same_voice(self, name):
        old, new = books.DONE / name / ".voice", settings.voice_label(settings.load()["voice"])
        old = old.read_text("utf-8") if old.exists() else new
        return old == new or messagebox.askyesno(TITLE, f"Начало книги записано другим голосом: {old}.\nСейчас выбран: {new}.\n\n"
                                                        "Продолжить новым? Готовые главы останутся со старым.")

    def settings(self):
        dialogs.Settings(self.root)

    def summarize(self, tree):
        name = self.chosen(tree)
        if name and not books.source(name):
            messagebox.showinfo(TITLE, "Рядом с записью нет файла книги, выжимки сделать не из чего.")
        elif name:
            try:
                dialogs.Summaries(self.root, name, self.generate)
            except Exception as e:
                messagebox.showwarning(TITLE, f"Не удалось прочитать книгу: {e}")

    def generate(self, name):
        s = settings.load()["summary"]
        where = "в Claude (облако), это тратит лимит твоей подписки" if s["source"] == "claude" else f"в сервис {s['url']}"
        if (s["source"] == "service" and settings.is_local(s["url"])) or messagebox.askyesno(TITLE, CLOUD.format(name, where)):
            self.put("summary", name)

    def read(self, tree):
        name = self.chosen(tree)
        if name:
            self.text["text"] = f"Открываю «{name}» в читалке…"
            threading.Thread(target=self.open_reader, args=(name,), daemon=True).start()

    def open_reader(self, name):
        try:
            copy = books.listening_copy(name)
            doc = reader.marks("added").get(name)  # known to be in the library: open the page itself
            subprocess.Popen([sys.executable, str(ROOT / "start.pyw"), f"openreader-desktop://open/epub/{doc}" if doc else str(copy)], cwd=ROOT)
            self.events.put(("info", f"«{name}» откроется в библиотеке OpenReader"))
        except Exception as e:
            self.events.put(("info", f"Не удалось открыть «{name}»: {e}"))

    def play(self):
        name = self.chosen(self.right)
        if not name:
            return
        if self.player and self.player.winfo_exists():
            if self.player.title() == name:
                self.player.lift()
                return
            self.player.close()
        try:
            self.player = player.Player(self.root, books.DONE / name)
        except OSError as e:
            messagebox.showwarning(TITLE, f"Не удалось открыть запись: {e}")

    def folder(self):
        os.startfile(books.DONE / self.right.selection()[0] if self.right.selection() else books.DONE)

    # ---- one background job at a time
    def next(self):
        if self.job or not self.jobs:
            return
        self.job, self.state = self.jobs.pop(0), {}
        self.pause.configure(state="normal" if self.job[0] == "voice" else "disabled", text="Пауза")
        self.stop["state"] = "normal"
        self.text["text"] = f"«{self.job[1]}»: готовлю"
        threading.Thread(target=self.work, args=self.job, daemon=True).start()

    def work(self, kind, name):
        error, stopped = "", False
        try:
            if kind == "voice":
                cmd = ["narrate.py", str(books.listening_copy(name)), str(books.DONE / name)]
            elif kind == "reader":
                cmd = ["reader.py", "prepare", name]
            else:
                cmd = ["summarize.py", name]
            if kind == "reader":  # the window may be waiting for the user's permission, one question is enough
                while not self.access.acquire(timeout=1):
                    if self.state.get("stop"):
                        break
                else:
                    self.access.release()
            if self.state.get("stop"):
                stopped = True
                return
            env = {**os.environ, "PYTHONUTF8": "1"}
            with open(ROOT / "job.log", "w", encoding="utf-8") as log:
                self.proc = subprocess.Popen([sys.executable, "-u", *cmd], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, encoding="utf-8", creationflags=FLAGS)
                for line in self.proc.stdout:
                    if line[0] not in "@~":
                        log.write(line)
                        log.flush()
                        error = line.strip().lstrip("!")
                    else:
                        self.events.put((kind, line.strip()))
                code = self.proc.wait()
            stopped = bool(self.state.get("stop"))
            if stopped and kind == "reader":
                subprocess.run([sys.executable, "reader.py", "stop", name], cwd=ROOT, env=env, capture_output=True, creationflags=FLAGS)
            error = "" if code == 0 or stopped else error or f"код {code}"
            if code == 0 and kind == "voice":
                books.finish(name)
        except Exception as e:
            error = str(e) or type(e).__name__
            (ROOT / "job.log").write_text(traceback.format_exc(), "utf-8")
        finally:
            self.proc = None
            self.events.put(("end", (kind, name, error, stopped)))

    def poll(self):
        while not self.events.empty():
            what, data = self.events.get()
            if what == "info" and not data.startswith("~allow"):
                self.text["text"] = data
            elif what == "end":
                self.finished(*data)
            elif data.startswith("~allow"):
                self.text["text"] = f"Один раз разреши доступ в окне OpenReader: Allow. Код должен быть {data[7:]}"
            elif data[0] == "~":
                self.text["text"] = f"«{self.job[1]}»: " + ("пауза" if data == "~paused" else "жду, пока освободится память")
            else:
                done, rest = data[1:].split("/", 1)
                total, rest = rest.split("|", 1)
                share = int(done) / int(total)
                self.progress["value"] = share * 1000
                self.state["short"] = f"⏳ { {'voice': 'MP3', 'reader': 'готовится', 'summary': 'выжимки'}[what]} {share:.0%}"
                if what == "voice":
                    i, n, left, title = rest.split("|", 3)
                    self.text["text"] = f"«{self.job[1]}»: глава {i} из {n}, осталось около {left} мин. {title[:60]}"
                elif what == "reader":
                    self.text["text"] = f"Готовлю «{self.job[1]}» к чтению: {share:.0%}. {rest[:60]}"
                else:
                    self.text["text"] = f"Выжимки к «{self.job[1]}»: {done} из {total}. {rest[:60]}"
        self.root.after(200, self.poll)

    def finished(self, kind, name, error, stopped):
        self.job = None
        PAUSE.unlink(missing_ok=True)
        self.progress["value"] = 0
        self.pause.configure(state="disabled", text="Пауза")
        self.stop["state"] = "disabled"
        if error:
            self.failed[name] = "ошибка"
            self.text["text"] = f"«{name}»: ошибка. {error[:140]}"
        elif stopped:
            self.text["text"] = f"«{name}»: остановлено, готовые главы сохранены"
        else:
            self.text["text"] = f"«{name}»: " + {"voice": "записана в MP3", "reader": "готова, нажми «Читать с голосом»", "summary": "выжимки готовы"}[kind]
        self.next()

    def toggle_pause(self):
        if PAUSE.exists():
            PAUSE.unlink()
            self.pause["text"] = "Пауза"
        else:
            PAUSE.touch()
            self.pause["text"] = "Продолжить"

    def cancel(self):
        self.state["stop"] = True
        if self.proc:
            # The venv launcher starts the real Python as a child, so end the whole tree.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, creationflags=FLAGS)

    def close(self):
        if self.job and not messagebox.askyesno(TITLE, "Работа ещё идёт. Закрыть? Готовые главы сохранятся, "
                                                       "остальное продолжится, когда снова нажмёшь кнопку."):
            return
        if self.player and self.player.winfo_exists():
            self.player.close()
        self.jobs.clear()
        self.cancel()
        PAUSE.unlink(missing_ok=True)
        self.root.destroy()


if __name__ == "__main__":
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel.CreateMutexW(None, False, "AudiobooksWindow")
    if ctypes.get_last_error() == 183:  # already open: bring it to the front
        window = ctypes.windll.user32.FindWindowW("TkTopLevel", TITLE)
        ctypes.windll.user32.ShowWindow(window, 9)
        ctypes.windll.user32.SetForegroundWindow(window)
        sys.exit()
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    # Without its own id the taskbar shows the Python icon and groups the window with other Python programs.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("audiobooks.window")
    root = TkinterDnD.Tk()
    root.iconbitmap(default=str(ROOT / "book.ico"))
    root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    ttk.Style().configure("Treeview", rowheight=int(root.winfo_fpixels("1i") / 72 * 18))
    App(root)
    root.mainloop()
