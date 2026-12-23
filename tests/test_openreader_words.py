"""The change of OpenReader: made once, can be undone, other versions are left alone."""
import _root  # noqa: F401
import tempfile
from pathlib import Path

import openreader_words as w

dist = Path(tempfile.mkdtemp())
code = "// withoutResponseFormatKey\n" + "\n".join(a for a, _ in w.SWAPS)
file = dist / "app-X.js"
file.write_bytes(code.encode())
(dist / "chunk.js").write_text("other")
assert w.install(dist) and w.MARK in file.read_text("utf-8")
changed = file.read_bytes()
assert not w.install(dist) and file.read_bytes() == changed
assert w.undo(dist) and file.read_bytes() == code.encode() and not w.undo(dist)
file.write_bytes(code.replace("voiceWords", "").replace(w.SWAPS[2][0], "new code").encode())
before = file.read_bytes()
try:
    w.install(dist)
    raise SystemExit("an unknown version was changed")
except ValueError as e:
    print(e)
assert file.read_bytes() == before and {p.name for p in dist.iterdir()} == {"app-X.js", "chunk.js"}
print("all passed")
