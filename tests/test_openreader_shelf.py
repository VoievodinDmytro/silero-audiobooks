"""The whole-library patch on a made-up OpenReader folder."""
import _root  # noqa: F401
import tempfile
from pathlib import Path
import openreader_shelf as shelf

T = Path(tempfile.mkdtemp())


def make(name, query=shelf.QUERY, extra="nothing"):
    src = T / name
    page, chunks = src / "server/app/(app)" / shelf.PAGE, src / "static/chunks"
    page.parent.mkdir(parents=True), chunks.mkdir(parents=True)
    page.write_text('["chunks/list1.js","chunks/view1.js","chunks/other.js"]', "utf-8")
    (chunks / "list1.js").write_text("a({" + shelf.LIMIT + "})", "utf-8")
    (chunks / "reading1.js").write_text("b({" + shelf.LIMIT + "})", "utf-8")
    (chunks / "view1.js").write_text("c({" + query + "})", "utf-8")
    (chunks / "other.js").write_text(extra, "utf-8")
    return src


def refused(src):
    try:
        shelf.build(src, T / "never")
    except ValueError as e:
        return str(e)
    raise AssertionError("must be refused")


files = shelf.build(make("good"), T / "out")
assert len(files) == 3, files
codes = [p.read_text("utf-8") for p in (T / "out/static/chunks").iterdir()]
page = (T / "out/server/app/(app)" / shelf.PAGE).read_text("utf-8")
assert sum(shelf.LIMIT_NEW in c for c in codes) == 1 and sum(shelf.QUERY_NEW in c for c in codes) == 1
assert "list1" not in page and "view1" not in page and "other.js" in page and page.count("shelf-") == 2
print("new names in the page, old ones are gone, reading pages untouched")
assert "different" in refused(make("changed", query="queryFn:0"))
assert "another cached file" in refused(make("linked", extra='import("view1.js")'))
assert not (T / "never").exists()
print("unknown versions are left alone\nall passed")
