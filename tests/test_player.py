"""Silent recordings, real Windows playback: the place survives closing, chapters follow each other."""
import _root  # noqa: F401
import json, tempfile, time, tkinter as tk
from pathlib import Path
import numpy as np, soundfile as sf
import player
d = Path(tempfile.mkdtemp()) / ("Очень длинное название книги, которое не помещается в старые ограничения Windows " * 2).strip(); d.mkdir()
for i, sec in ((1, 40), (2, 4), (3, 60)): sf.write(d / f"0{i} Глава {i}.mp3", np.zeros(48000 * sec, "f4"), 48000, format="MP3")
import ctypes; ctypes.windll.ole32.OleInitialize(None)  # drag and drop does this in the real window
root = tk.Tk(); root.withdraw()
def run(s):
    t = time.time()
    while time.time() - t < s: root.update(); time.sleep(.02)
p = player.Player(root, d); assert (p.index, p.now(), p.playing) == (0, 0, False) and abs(p.length - 40000) < 300, p.length
p.toggle(); run(2); a = p.now(); assert 1000 < a < 3000, a
p.jump(30000); run(.5); a = p.now(); assert 31500 < a < 34500, a
p.close(); saved = json.loads((d / ".place").read_text("utf-8")); print("saved", saved)
p = player.Player(root, d); assert p.index == 0 and abs(p.now() - saved["ms"]) < 100 and not p.playing, p.now(); print("reopened at", p.now())
p.jump(-60000); assert p.now() == 0; p.speed.set("2×"); p.toggle(); run(3); a = p.now(); assert 4500 < a < 7500, a; print("2x: 3 s =", a)
p.load(1, 0, True); run(4); assert p.index == 2 and p.playing, p.index; run(.6); p.toggle(); a = p.now(); run(1); assert p.now() == a
p.sound.media.close(); p.destroy()  # like a crash: no save on closing
p = player.Player(root, d); assert p.index == 2 and p.speed.get() == "2×" and abs(p.now() - a) < 100
p.close(); print("all passed")
