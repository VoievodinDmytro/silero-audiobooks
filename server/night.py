"""Voice every book of ./library in OpenReader, one after another, without disturbing the machine.
Steps aside while somebody uses the desktop, on battery, when it is hot, or when memory or disk runs short.
usage: night.py            the queue (run by the systemd service)
       night.py status     what is done"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The address must be the one OpenReader calls itself, access is bound to it.
ENV = Path(__file__).resolve().with_name(".env").read_text().splitlines()
os.environ.setdefault("AUDIOBOOKS_READER", next(x[9:] for x in ENV if x.startswith("BASE_URL=")))
sys.path.insert(0, str(ROOT))
import reader  # noqa: E402

LIBRARY, DONE, STATE = ROOT / "library", ROOT / "done", ROOT / "state.json"
VOICE = "audiobooks-voice.service"


def read(path, default=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def reasons(resting):
    """Why to rest now. Limits to come back are stricter than limits to leave, so it does not flap."""
    out = []
    memory = next(int(x.split()[1]) // 1024 for x in read("/proc/meminfo").splitlines() if x.startswith("MemAvailable"))
    if memory < (1300 if resting else 450):
        out.append(f"мало памяти: {memory} МБ")
    s = os.statvfs(ROOT)
    if s.f_bavail * s.f_frsize < 15e9:
        out.append("мало места на диске")
    heat = max([int(read(p, "0") or 0) for p in Path("/sys/class/thermal").glob("thermal_zone*/temp")] or [0]) / 1000
    if heat > (75 if resting else 88):
        out.append(f"горячо: {heat:.0f}°")
    if any(read(p / "type") == "Mains" and read(p / "online") == "0" for p in Path("/sys/class/power_supply").glob("*")):
        out.append("работа от батареи")
    if any(read(p) in ("gnome-shell", "plasmashell") for p in Path("/proc").glob("[0-9]*/comm")):
        out.append("включён рабочий стол")
    return out


def note(**kw):
    kw["time"] = time.strftime("%F %T")
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(kw, ensure_ascii=False), "utf-8")
    tmp.replace(STATE)
    print(kw, flush=True)


def voice(on):
    subprocess.run(["systemctl", "--user", "start" if on else "stop", VOICE], check=False)
    for _ in range(60 if on else 0):
        try:
            urllib.request.urlopen("http://127.0.0.1:8123/health", timeout=3).close()
            return
        except OSError:
            time.sleep(1)


IDS = {}  # book -> document id


def shelve(api, current=None):
    """All books are in the reader from the start, sorted into folders by state."""
    reader.FOLDERS["live"] = ("audiobooks-live", "○ Ждут озвучки")
    for copy in LIBRARY.glob("*.epub"):
        if copy.stem not in IDS:
            IDS[copy.stem] = reader.document(api, copy)
    reader.file_books(api, {doc: "ready" if DONE.joinpath(name).exists() else "busy" if name == current else "live"
                            for name, doc in IDS.items()})


def cancel(api, doc):
    for job in api("GET", f"/documents/{doc}/audiobooks").get("data", []):
        if job.get("status") not in ("ready", "cancelled", "failed"):
            api("POST", f"/documents/{doc}/audiobooks/{job['id']}/cancel")


def book(api, copy):
    """True when every sentence is voiced. False: had to rest, what is voiced stays."""
    voice(True)
    doc = reader.document(api, copy)

    def leave(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        cancel(api, doc)
        time.sleep(8)
        sys.exit(0)

    signal.signal(signal.SIGTERM, leave)
    job, idle, began, first, shown, again = reader.request(api, doc), 0, time.time(), None, 0, 0
    while True:
        seg, gen = job.get("segments") or {}, job.get("generation") or {}
        total = seg.get("plannedSegments") or 0
        done = (seg.get("completedSegments") or 0) + (seg.get("skippedSegments") or 0)
        first = done if first is None and total else first
        if total and time.time() - shown > 60:
            shown = time.time()
            rate = (done - (first or 0)) / max(shown - began, 1)
            note(book=copy.stem, done=done, total=total, left_minutes=round((total - done) / rate / 60) if rate else None)
        if total and done >= total or job.get("status") == "ready":
            cancel(api, doc)  # playback does not need the single big file it would build next
            if seg.get("skippedSegments") and again < 3:  # the voice was away for a moment
                again += 1
                time.sleep(10)
                job, shown = api("POST", f"/documents/{doc}/audiobooks", {"format": "mp3", "speed": 1, "retrySkipped": True}), 0
                time.sleep(20)
                continue
            DONE.joinpath(copy.stem).write_text(json.dumps({"id": doc, "skipped": seg.get("skippedSegments", 0), "total": total}), "utf-8")
            return True
        why = reasons(False)
        if why:
            cancel(api, doc)
            time.sleep(10)  # the sentence being voiced must not fail
            voice(False)
            note(book=copy.stem, done=done, total=total, resting=why)
            return False
        if gen.get("issue") or job.get("status") in ("cancelled", "stopped", "failed"):
            raise RuntimeError(f"{job.get('status')} {gen.get('issue')}")
        idle = idle + 1 if gen.get("state") == "idle" else 0
        time.sleep(10)
        job = reader.request(api, doc) if idle >= 3 else api("GET", f"/documents/{doc}/audiobooks/{job['id']}")
        idle %= 3


def main():
    DONE.mkdir(exist_ok=True)
    failures = {}
    while True:
        # Short books first: more books are ready sooner. order.json {"book": number} puts some before the others.
        left = [p for p in sorted(LIBRARY.glob("*.epub"), key=lambda p: (order().get(p.stem, 1e9), p.stat().st_size))
                if not DONE.joinpath(p.stem).exists() and failures.get(p.stem, 0) < 3]
        if not left:
            voice(False)
            try:
                shelve(reader.Api())
            except Exception as e:
                print(f"folders: {type(e).__name__}: {e}", flush=True)
            note(finished=True, failed=[n for n, k in failures.items() if k >= 3])
            time.sleep(600)
            failures.clear()
            continue
        try:
            shelve(reader.Api(), left[0].stem)
        except Exception as e:
            print(f"folders: {type(e).__name__}: {e}", flush=True)
        why = reasons(True)
        if why:
            voice(False)  # its own memory would keep us below the limit to come back
            note(resting=why, next=left[0].stem)
            time.sleep(120)
            continue
        try:
            if not book(reader.Api(), left[0]):
                time.sleep(120)
        except Exception as e:  # the server restarts, the voice is gone, one bad book: go on
            failures[left[0].stem] = failures.get(left[0].stem, 0) + (0 if isinstance(e, OSError) else 1)
            note(book=left[0].stem, error=f"{type(e).__name__}: {e}")
            time.sleep(60)


def order():
    try:
        return json.loads(read(ROOT / "order.json", "{}"))
    except ValueError:
        return {}


if __name__ == "__main__":
    if sys.argv[1:] == ["status"]:
        print(read(STATE))
        print(f"готово {len(list(DONE.glob('*')))} из {len(list(LIBRARY.glob('*.epub')))}:", *sorted(p.name for p in DONE.glob("*")), sep="\n  ")
    else:
        main()
