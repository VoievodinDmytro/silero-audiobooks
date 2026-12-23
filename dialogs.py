"""Settings window and the summary editor."""
import os
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import winsound
from pathlib import Path
from tkinter import messagebox, ttk

import settings
import summarize

ROOT = Path(__file__).resolve().parent


class Settings(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Настройки")
        self.transient(parent)
        self.resizable(False, False)
        self.data, self.vars = settings.load(), {}
        v = self.box("Голос для записи в MP3")
        self.radio(v, "voice", "silero", "Silero: на этом компьютере, бесплатно, для русского")
        self.choice(v, "voice", "silero", "Голос", settings.SILERO)
        self.radio(v, "voice", "service", "Свой сервис озвучки (совместимый с OpenAI)")
        for key, label in (("url", "Адрес"), ("model", "Модель"), ("voice", "Голос"), ("key", "Ключ, если нужен")):
            self.entry(v, "voice", key, label)
        row = ttk.Frame(v)
        row.grid(columnspan=2, sticky="w", pady=(6, 0))
        self.test = ttk.Button(row, text="Прослушать", command=self.sample)
        self.test.pack(side="left")
        self.note = ttk.Label(row, wraplength=420)
        self.note.pack(side="left", padx=8)
        s = self.box("Выжимки перед главами")
        self.radio(s, "summary", "claude", "Claude Code: текст уходит в облако, тратит лимит подписки")
        self.choice(s, "summary", "claude_model", "Модель", {"sonnet": "Sonnet", "haiku": "Haiku, экономнее"})
        self.radio(s, "summary", "service", "Другая нейросеть (совместимая с OpenAI, можно локальную: Ollama)")
        for key, label in (("url", "Адрес"), ("model", "Модель"), ("key", "Ключ, если нужен")):
            self.entry(s, "summary", key, label)
        t = self.box("Какими делать выжимки")
        self.choice(t, "summary", "length", "Длина", {k: x[0] for k, x in settings.LENGTHS.items()})
        self.choice(t, "summary", "style", "Стиль", {k: x[0] for k, x in settings.STYLES.items()})
        spoil = self.vars["summary", "no_spoilers"] = tk.BooleanVar(self, self.data["summary"]["no_spoilers"])
        ttk.Checkbutton(t, text="Не раскрывать развязку", variable=spoil).grid(columnspan=2, sticky="w", pady=2)
        self.entry(t, "summary", "extra", "Своё пожелание")
        row = ttk.Frame(self, padding=12)
        row.pack(fill="x")
        ttk.Button(row, text="Отмена", command=self.destroy).pack(side="right")
        ttk.Button(row, text="Сохранить", command=self.done).pack(side="right", padx=8)

    def box(self, title):
        f = ttk.LabelFrame(self, text=title, padding=8)
        f.pack(fill="x", padx=12, pady=(12, 0))
        f.columnconfigure(1, weight=1)
        return f

    def radio(self, f, part, value, label):
        var = self.vars.setdefault((part, "source"), tk.StringVar(self, self.data[part]["source"]))
        ttk.Radiobutton(f, text=label, value=value, variable=var).grid(columnspan=2, sticky="w", pady=2)

    def entry(self, f, part, key, label):
        var = self.vars[part, key] = tk.StringVar(self, self.data[part][key])
        ttk.Label(f, text=label).grid(column=0, sticky="w", padx=(24, 8))
        ttk.Entry(f, textvariable=var, width=52, show="•" if key == "key" else "").grid(
            column=1, row=f.grid_size()[1] - 1, sticky="ew", pady=2)

    def choice(self, f, part, key, label, names):
        var = tk.StringVar(self, names.get(self.data[part][key], next(iter(names.values()))))
        self.vars[part, key] = (var, {v: k for k, v in names.items()})
        ttk.Label(f, text=label).grid(column=0, sticky="w", padx=(24, 8))
        ttk.Combobox(f, textvariable=var, values=list(names.values()), state="readonly", width=24).grid(
            column=1, row=f.grid_size()[1] - 1, sticky="w", pady=2)

    def save(self):
        for (part, key), var in self.vars.items():
            self.data[part][key] = var[1][var[0].get()] if isinstance(var, tuple) else var.get()
        for part in ("voice", "summary"):
            d = self.data[part]
            if d["source"] == "service" and not (d["url"].startswith(("http://", "https://")) and d["model"].strip()):
                messagebox.showwarning("Настройки", "Для своего сервиса нужны адрес (http://…/v1) и модель.", parent=self)
                return False
        settings.save(self.data)
        return True

    def done(self):
        if self.save():
            self.destroy()

    def sample(self):
        """The sample uses the saved settings, so save them first."""
        if not self.save():
            return
        self.test["state"], self.note["text"] = "disabled", "Готовлю пример…"
        out, result = os.path.join(tempfile.gettempdir(), "audiobooks-sample.wav"), []

        def work():
            r = subprocess.run([sys.executable, "voices.py", out], cwd=ROOT, capture_output=True, encoding="utf-8",
                               env={**os.environ, "PYTHONUTF8": "1"}, creationflags=0x08000000)
            lines = (r.stdout + r.stderr).strip().splitlines()
            result.append((lines[-1].lstrip("!") if lines else "ошибка") if r.returncode else "")

        def wait():
            if not self.winfo_exists():
                return
            if not result:
                self.after(200, wait)
                return
            self.test["state"], self.note["text"] = "normal", result[0][:200]
            if not result[0]:
                winsound.PlaySound(out, winsound.SND_FILENAME | winsound.SND_ASYNC)
        threading.Thread(target=work, daemon=True).start()
        wait()


class Summaries(tk.Toplevel):
    """Chapters on the left, the summary of the chosen one on the right: write it, fix it or let the AI do the rest."""
    def __init__(self, parent, name, generate):
        super().__init__(parent)
        self.title(f"Выжимки: {name}")
        self.geometry("980x520")
        self.name, self.file, self.saved = name, None, ""
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.list = ttk.Treeview(self, show="tree", selectmode="browse")
        self.list.column("#0", width=360)
        self.list.grid(row=0, column=0, sticky="nsew", padx=(12, 6), pady=12)
        self.text = tk.Text(self, wrap="word", font=("Segoe UI", 11), padx=8, pady=8, undo=True)
        self.text.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        row = ttk.Frame(self, padding=(12, 0, 12, 12))
        row.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Button(row, text="Сделать недостающие нейросетью", command=lambda: self.keep() and generate(name)).pack(side="left")
        ttk.Label(row, text="Пустой текст: главы без выжимки. Правки сохраняются сами.").pack(side="left", padx=12)
        ttk.Button(row, text="Закрыть", command=self.close).pack(side="right")
        self.titles = {f: t for f, t, _ in summarize.chapters(name)}
        for f in self.titles:
            self.list.insert("", "end", iid=f)
        self.marks()
        self.list.bind("<<TreeviewSelect>>", self.show)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if self.titles:
            self.list.selection_set(next(iter(self.titles)))
        self.follow()

    def marks(self):
        ready = summarize.read(self.name)
        for f, t in self.titles.items():
            label = ("✓ " if f in ready else "    ") + t
            if self.list.item(f, "text") != label:
                self.list.item(f, text=label)
        return ready

    def typed(self):
        return self.text.get("1.0", "end").strip()

    def keep(self):
        if self.file and self.typed() != self.saved:
            self.saved = self.typed()
            summarize.write(self.name, self.file, [p.strip() for p in self.saved.splitlines() if p.strip()])
            self.marks()
        return True

    def show(self, _=None):
        self.keep()
        self.file = self.list.selection()[0]
        self.fill(summarize.read(self.name))

    def fill(self, ready):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", "\n\n".join(ready.get(self.file, [])))
        self.text.edit_reset()
        self.saved = self.typed()

    def follow(self):
        """Show what a running job adds, but never replace text being typed."""
        ready = self.marks()
        if self.file and not self.typed() and not self.saved and ready.get(self.file):
            self.fill(ready)
        self.after(1500, self.follow)

    def close(self):
        self.keep()
        self.destroy()
