"""The sleep timer patch on a made-up OpenReader folder."""
import _root  # noqa: F401
import tempfile
from pathlib import Path
import openreader_timer as timer

T = Path(tempfile.mkdtemp())
player = "x;" + timer.START + "e=!0}){return " + timer.SPEED + "}])"


def make(name, code=player, extra=None):
    src = T / name
    page = src / "server/app/(app)/epub/[id]/page.js"
    page.parent.mkdir(parents=True), (src / "static/chunks").mkdir(parents=True)
    (src / "static/chunks/abc123.js").write_text(code, "utf-8")
    page.write_text('["/_next/static/chunks/abc123.js","/_next/static/chunks/other.js"]', "utf-8")
    (src / "static/chunks/other.js").write_text(extra or "nothing", "utf-8")
    return src


def refused(src):
    try:
        timer.build(src, T / "never")
    except ValueError as e:
        return str(e)
    raise AssertionError("must be refused")


files = timer.build(make("good"), T / "out")
assert len(files) == 2, files
chunk = next((T / "out/static/chunks").iterdir())
code, page = chunk.read_text("utf-8"), (T / "out/server/app/(app)/epub/[id]/page.js").read_text("utf-8")
assert code.count("function SleepTimer(") == 1 and code.count("(SleepTimer,") == 1
assert chunk.name in page and "abc123" not in page and "other.js" in page
print("new name in the page, old one is gone")
assert "different" in refused(make("changed", player.replace(timer.SPEED, "children:null")))
assert "expected one" in refused(make("unknown", "nothing"))
assert "another cached file" in refused(make("linked", extra='import("abc123.js")'))
assert not (T / "never").exists()
print("unknown versions are left alone\nall passed")
