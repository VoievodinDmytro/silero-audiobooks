"""Open books in OpenReader with the local voice; the voice stops when the reader is closed.
usage: start.pyw [book.epub ...]"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import openreader_words

ROOT = Path(__file__).resolve().parent
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs/OpenReader Desktop/OpenReader Desktop.exe"
NO_WINDOW = 0x08000000


def voice_up():
    try:
        return urllib.request.urlopen("http://127.0.0.1:8123/health", timeout=2).status == 200
    except OSError:
        return False


def app_running():
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {APP.name}", "/NH"],
                       capture_output=True, creationflags=NO_WINDOW)
    return b"OpenReader" in r.stdout


if __name__ == "__main__":
    if not APP.exists():
        import webbrowser
        from tkinter import Tk, messagebox
        Tk().withdraw()
        if messagebox.askyesno("Аудиокниги", "Для чтения с голосом нужна бесплатная программа OpenReader. Открыть страницу загрузки?"):
            webbrowser.open("https://github.com/richardr1126/openreader/releases")
        sys.exit()
    server = None
    if not voice_up():
        log = open(ROOT / "start.log", "w", encoding="utf-8")
        server = subprocess.Popen([sys.executable, str(ROOT / "silero_server.py")], cwd=ROOT,
                                  stdout=log, stderr=log, creationflags=NO_WINDOW)
    if not app_running():  # an update of the reader brings its own file back, so look every time
        try:
            openreader_words.install(openreader_words.installed())
        except (ValueError, OSError) as e:  # another version or no rights: reading works, words are not highlighted
            (ROOT / "words.log").write_text(str(e), "utf-8")
    subprocess.Popen([str(APP), *sys.argv[1:]], cwd=APP.parent)
    if server:
        time.sleep(30)
        while app_running():
            time.sleep(10)
        server.terminate()
