"""Teach OpenReader to take word times from the voice (for highlighting in books prepared in advance).
One file of OpenReader is changed, the original stays next to it. Unknown versions are left alone. Safe to run twice.
usage: openreader_words.py                         the installed Windows program (start.pyw does this itself)
       openreader_words.py undo                    put the original back
       openreader_words.py <dist folder> <output>  write the changed file elsewhere (for the server image)"""
import os
import sys
from pathlib import Path

MARK = "/* audiobooks: word times from the voice */"
SWAPS = [
    ("  let withoutResponseFormatKey;\n", "  let withoutResponseFormatKey;\n  let voiceWords;\n"),
    ("    withoutResponseFormatKey = fallbackFormatKey;\n    return audio2;\n",
     "    withoutResponseFormatKey = fallbackFormatKey;\n"
     '    if (request.provider === "custom-openai" && audio2[0] === 123) {\n'
     "      const answer = parseOpenRouterTimedSpeech(audio2, request.text);\n"
     "      voiceWords = answer.words;\n      return answer.audio;\n    }\n    return audio2;\n"),
    ("return { audio: audio2, ...timed?.words ? { words: timed.words } : {} };",
     "return { audio: audio2, ...timed?.words ?? voiceWords ? { words: timed?.words ?? voiceWords } : {} };"),
    ("return timed?.words ? { audio, words: timed.words.map((word) => ({",
     "const words = timed?.words ?? voiceWords;\n  return words ? { audio, words: words.map((word) => ({"),
    ("  if (request.instructions) {\n    createParams.instructions = request.instructions;\n  }\n",
     "  if (request.instructions) {\n    createParams.instructions = request.instructions;\n  }\n"
     f'  {MARK}\n  if (request.provider === "custom-openai") createParams.timestamp_granularities = ["word"];\n'),
]


def patch(s):
    if MARK in s:
        return s
    for a, b in SWAPS:
        if s.count(a) != 1:
            raise ValueError(f"this OpenReader version is different, nothing changed: {a.strip()[:60]!r} found {s.count(a)} times")
        s = s.replace(a, b)
    return s


def voice_file(dist):
    found = [p for p in Path(dist).glob("*.js") if "withoutResponseFormatKey" in p.read_text("utf-8")]
    if len(found) != 1:
        raise ValueError(f"expected one file with the voice code, found {len(found)}")
    return found[0]


def installed():
    return Path(os.environ["LOCALAPPDATA"]) / "Programs/OpenReader Desktop/resources/runtime/embedded-compute-worker/dist"


def write(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def install(dist):
    """Change the file in place. OpenReader must be closed. True when something was changed."""
    file = voice_file(dist)
    old = file.read_bytes()
    new = patch(old.decode("utf-8")).encode("utf-8")
    if new == old:
        return False
    write(file.with_name(file.name + ".original"), old)
    write(file, new)
    return True


def undo(dist):
    file = voice_file(dist)
    saved = file.with_name(file.name + ".original")
    if not saved.exists():
        return False
    os.replace(saved, file)
    return True


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3:
            source, target = voice_file(sys.argv[1]), Path(sys.argv[2])
            target.mkdir(exist_ok=True)
            write(target / source.name, patch(source.read_text("utf-8")).encode("utf-8"))
        elif sys.argv[1:] == ["undo"]:
            print("original is back" if undo(installed()) else "nothing to undo")
        else:
            print("changed" if install(installed()) else "already done")
    except (ValueError, OSError) as e:
        sys.exit(str(e))
