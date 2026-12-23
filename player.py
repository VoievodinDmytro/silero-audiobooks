"""Player for finished recordings: remembers the place in every book. Uses the player built into Windows."""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from datetime import timedelta
from tkinter import ttk

from winrt.windows.media.core import MediaSource
from winrt.windows.media.playback import MediaPlayer
from winrt.windows.storage import StorageFile

SPEEDS = {"0,8×": .8, "1×": 1.0, "1,15×": 1.15, "1,25×": 1.25, "1,5×": 1.5, "1,75×": 1.75, "2×": 2.0}


def apart(work):
    """Run in another thread and wait. The window's own thread may not wait for Windows media calls."""
    box = []

    def run():
        try:
            box.append((work(), None))
        except Exception as e:
            box.append((None, e))
    t = threading.Thread(target=run)
    t.start()
    t.join()
    if box[0][1]:
        raise OSError(str(box[0][1]))
    return box[0][0]


class Sound:
    """Windows media player. The older MCI commands report wrong lengths for our MP3 files."""
    def __init__(self):
        self.error, self.ended, self.opened = "", False, threading.Event()
        apart(self.create)

    def create(self):
        self.media = MediaPlayer()
        self.session = self.media.playback_session
        self.media.add_media_opened(lambda *_: self.opened.set())
        self.media.add_media_ended(lambda *_: setattr(self, "ended", True))
        self.media.add_media_failed(self.failed)

    def failed(self, _, e):
        self.error = e.error_message or "Windows не смогла открыть файл"
        self.opened.set()

    def open(self, path):
        """Return the length in ms."""
        return apart(lambda: self.load(path))

    def load(self, path):
        self.error, self.ended = "", False
        self.opened.clear()
        self.media.source = MediaSource.create_from_storage_file(StorageFile.get_file_from_path_async(short(path)).get())
        if not self.opened.wait(10):
            self.error = "файл не открылся за 10 секунд"
        if self.error:
            raise OSError(self.error)
        return round(self.session.natural_duration.total_seconds() * 1000)

    def now(self):
        return round(self.session.position.total_seconds() * 1000)

    def seek(self, ms):
        self.ended = False
        self.session.position = timedelta(milliseconds=ms)


def short(path):
    """Windows opens files here only by paths under 260 characters."""
    out = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW("\\\\?\\" + str(path), out, 1023)
    return out.value.removeprefix("\\\\?\\") or str(path)


def clock(ms):
    s = int(ms) // 1000
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Player(tk.Toplevel):
    def __init__(self, parent, folder):
        super().__init__(parent)
        self.title(folder.name)
        self.geometry("720x480")
        self.minsize(560, 320)
        self.place, self.files = folder / ".place", sorted(folder.glob("*.mp3"))
        self.index, self.length, self.playing, self.drag, self.saved_at = 0, 0, False, False, 0.0
        self.sound, self.at = Sound(), 0
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.list = ttk.Treeview(self, show="tree", selectmode="browse")
        self.list.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)
        for i, f in enumerate(self.files):
            self.list.insert("", "end", iid=str(i), text=f.stem)
        self.list.bind("<Double-1>", lambda e: self.list.selection() and self.load(int(self.list.selection()[0]), 0, True))
        self.bar = ttk.Scale(self, from_=0, to=1)
        self.bar.grid(row=1, column=0, sticky="ew", padx=12)
        self.bar.bind("<ButtonPress-1>", self.grab)
        self.bar.bind("<B1-Motion>", self.move)
        self.bar.bind("<ButtonRelease-1>", self.drop)
        row = ttk.Frame(self, padding=12)
        row.grid(row=2, column=0, sticky="ew")
        for label, command in (("◀ глава", lambda: self.step(-1)), ("−30 с", lambda: self.jump(-30_000)), ("▶ Слушать", self.toggle),
                               ("+30 с", lambda: self.jump(30_000)), ("глава ▶", lambda: self.step(1))):
            b = ttk.Button(row, text=label, command=command)
            b.pack(side="left", padx=2)
            if command == self.toggle:
                self.button = b
        self.speed = tk.StringVar(self, "1×")
        box = ttk.Combobox(row, textvariable=self.speed, values=list(SPEEDS), state="readonly", width=6)
        box.pack(side="left", padx=8)
        box.bind("<<ComboboxSelected>>", lambda e: self.set_speed())
        self.time = ttk.Label(row)
        self.time.pack(side="right")
        self.bind("<space>", lambda e: self.toggle())
        self.protocol("WM_DELETE_WINDOW", self.close)
        try:
            saved = json.loads(self.place.read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        if saved.get("speed") in SPEEDS:
            self.speed.set(saved["speed"])
        names = [f.name for f in self.files]
        known = saved.get("file") in names
        self.load(names.index(saved["file"]) if known else 0, saved.get("ms", 0) if known else 0, False)
        self.tick()

    def load(self, index, ms, play):
        self.sound.media.pause()
        self.index = index
        self.length = self.sound.open(self.files[index])
        self.bar.configure(to=self.length)
        self.seek(min(ms, max(self.length - 1000, 0)), play)
        self.list.selection_set(str(index))
        self.list.see(str(index))

    def seek(self, ms, play=None):
        self.playing = self.playing if play is None else play
        self.at = int(ms)
        self.sound.seek(self.at)
        self.sound.session.playback_rate = SPEEDS[self.speed.get()]
        self.sound.media.play() if self.playing else self.sound.media.pause()
        self.button["text"] = "❚❚ Пауза" if self.playing else "▶ Слушать"
        self.show()
        self.save()

    def now(self):
        """While paused the exact place is known, the player itself may lag behind a jump."""
        return self.sound.now() if self.playing else self.at

    def set_speed(self):
        self.sound.session.playback_rate = SPEEDS[self.speed.get()]
        self.save()

    def toggle(self):
        if self.playing:
            self.at = self.now()
            self.sound.media.pause()
            self.playing = False
            self.button["text"] = "▶ Слушать"
            self.save()
        else:
            self.seek(0 if self.at >= self.length - 500 else self.at, True)
        return "break"

    def jump(self, ms):
        self.seek(min(max(self.now() + ms, 0), max(self.length - 500, 0)))

    def step(self, n):
        if 0 <= self.index + n < len(self.files):
            self.load(self.index + n, 0, self.playing)

    def grab(self, e):
        self.drag = True
        return self.move(e)

    def move(self, e):
        """A click on the bar goes straight to that place."""
        self.bar.set(min(max(e.x / max(self.bar.winfo_width(), 1), 0), 1) * self.length)
        self.time["text"] = f"{clock(self.bar.get())} / {clock(self.length)}"
        return "break"

    def drop(self, _):
        self.drag = False
        self.seek(self.bar.get())
        return "break"

    def show(self):
        if not self.drag:
            ms = self.now()
            self.bar.set(ms)
            self.time["text"] = f"{clock(ms)} / {clock(self.length)}"

    def save(self):
        self.saved_at = time.time()
        tmp = self.place.with_suffix(".tmp")
        tmp.write_text(json.dumps({"file": self.files[self.index].name, "ms": self.now(), "speed": self.speed.get()}, ensure_ascii=False), "utf-8")
        os.replace(tmp, self.place)

    def tick(self):
        self.show()
        if self.playing:
            if self.sound.ended and not self.drag:
                if self.index + 1 < len(self.files):
                    self.load(self.index + 1, 0, True)
                else:
                    self.playing, self.at = False, self.length
                    self.button["text"] = "▶ Слушать"
            elif time.time() - self.saved_at > 5:  # survives a crash or an empty battery
                self.save()
        self.after(300, self.tick)

    def close(self):
        self.save()
        self.sound.media.pause()
        self.sound.media.close()
        self.destroy()
