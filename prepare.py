"""Make a listening copy of an EPUB: add chapter summaries, drop pull quotes that repeat the text.
The source file is never changed.  usage: prepare.py book.epub summaries.json out.epub"""
import html, json, re, sys, zipfile, zlib

BLOCK = re.compile(r"<(p|h[1-6]|blockquote|div)\b[^>]*>(?:(?!<(?:p|h[1-6]|blockquote|div)\b).)*?</\1>", re.S)
HEAD = re.compile(r"<h[12]\b[^>]*>.*?</h[12]>", re.S)


def plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def drop_repeats(page):
    blocks = [(m.start(), m.end(), plain(m[0]), m[0]) for m in BLOCK.finditer(page)]
    cut = [(a, b, t) for i, (a, b, t, raw) in enumerate(blocks)
           if len(t) > 60 and "<img" not in raw
           and any(j != i and len(o) > len(t) and t in o for j, (_, _, o, _) in enumerate(blocks))]
    for a, b, _ in reversed(cut):
        page = page[:a] + page[b:]
    return page, [t for _, _, t in cut]


NOTE = re.compile(r"footnote|superscript|noteref", re.I)


def drop_notes(page):
    """Remove note numbers and note lists: the voice would read hundreds of references."""
    out, pos, depth, start, name = [], 0, 0, 0, ""
    for m in re.finditer(r"<(/?)([a-zA-Z][\w:]*)\b([^>]*?)(/?)>", page):
        close, tag, attrs, single = m.groups()
        if depth:
            if tag == name and not single:
                depth += -1 if close else 1
                if not depth:
                    out.append(page[pos:start])
                    pos = m.end()
        elif not close and not single and tag != "body":
            cls = re.search(r'class="([^"]*)"', attrs)
            if cls and NOTE.search(cls[1]):
                depth, start, name = 1, m.start(), tag
    return "".join(out) + page[pos:]


def add_summary(page, summaries, file=""):
    m = HEAD.search(page)
    if not m:
        return page, None
    title = plain(m[0])
    for key, paras in summaries.items():
        if key == file or title.startswith(key):
            body = "".join(f"<p>{html.escape(p, quote=False)}</p>" for p in paras)
            box = ('<div style="border-left:3px solid #888;padding:0 0 0 1em;margin:1em 0 2em">'
                   f"<p><b>О чём эта глава.</b></p>{body}<p><b>Начало главы.</b></p></div>")
            return page[:m.end()] + box + page[m.end():], title
    return page, None


def main(src, summary_file, dst):
    summaries = json.load(open(summary_file, encoding="utf-8")) if summary_file else {}
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            try:
                data = zin.read(item)
            except (zipfile.BadZipFile, zlib.error):
                if item.filename.lower().endswith((".html", ".xhtml", ".htm", ".opf", ".ncx", ".xml")):
                    raise
                print("damaged, left out:", item.filename)
                continue
            if item.filename.lower().endswith((".html", ".xhtml", ".htm")):
                page, cut = drop_repeats(drop_notes(data.decode("utf-8")))
                page, title = add_summary(page, summaries, item.filename)
                data = page.encode("utf-8")
                for t in cut:
                    print("repeat:", item.filename, t[:90])
                if title:
                    print("summary:", item.filename, title)
            zout.writestr(item, data, zipfile.ZIP_STORED if item.filename == "mimetype" else zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    main(*sys.argv[1:])
