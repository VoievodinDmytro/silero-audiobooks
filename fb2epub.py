"""Convert FB2 to EPUB with pictures, chapters and contents. Notes are left out: the voice would read them."""
import base64, html, re, uuid, zipfile
import xml.etree.ElementTree as ET

INLINE = {"strong": "b", "emphasis": "i", "strikethrough": "s", "sub": "sub", "sup": "sup", "code": "code"}
XHTML = ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}"><head><title>{title}</title>'
         '<style>img{{max-width:100%;max-height:95vh}} .c{{text-align:center}}</style></head><body>{body}</body></html>')


def tag(e):
    return e.tag.rpartition("}")[2]


def href(e):
    return next((v for k, v in e.attrib.items() if k.rpartition("}")[2] == "href"), "")


def esc(s):
    return html.escape(s or "", quote=False)


def text(e):
    return re.sub(r"\s+", " ", "".join(e.itertext())).strip()


def readable(raw):
    """Decode by the declared encoding; a few damaged characters must not make the whole book unreadable."""
    m = re.match(rb"(?:\xef\xbb\xbf)?\s*<\?xml[^>]*?encoding=[\"']([\w.-]+)", raw)
    s = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else m[1].decode() if m else "utf-8", "replace")
    s = re.sub(r"^\ufeff?\s*<\?xml.*?\?>", "", s, flags=re.S)
    s = re.sub(r"&#(?:x0*(?:[0-8bcef]|1[0-9a-f])|0*(?:[0-8]|1[124-9]|2\d|3[01]));", "", s, flags=re.I)
    return re.sub("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", s)


def mended(s):
    """Rebuild well-formed XML from a damaged file: stray signs become text, unpaired tags are closed or dropped."""
    out, stack = [], []
    attr = r"\s+([A-Za-z_][\w:.-]*)\s*=\s*(\"[^\"<]*\"|'[^'<]*')"
    amp = lambda t: re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[\da-fA-F]+);)", "&amp;", t)
    pos = 0
    for m in re.finditer(rf"<(/?)([A-Za-z][\w:-]*)((?:{attr})*)\s*(/?)>|<!--.*?-->", s, re.S):
        out.append(amp(s[pos:m.start()]).replace("<", "&lt;"))
        pos = m.end()
        name = m[2]
        if not name:
            continue
        if m[1]:
            if name in stack:
                while True:
                    top = stack.pop()
                    out.append(f"</{top}>")
                    if top == name:
                        break
            continue
        if name == "p" and "p" in stack:  # its closing tag was lost
            while "p" in stack:
                out.append(f"</{stack.pop()}>")
        attrs = dict((k, v) for k, v in re.findall(attr, m[3]))
        out.append(f"<{name}" + "".join(f" {k}={amp(v)}" for k, v in attrs.items()) + ("/>" if m[6] else ">"))
        if not m[6]:
            stack.append(name)
    out += [amp(s[pos:]).replace("<", "&lt;")] if stack else []
    return "".join(out) + "".join(f"</{t}>" for t in reversed(stack))


def convert(src, dst):
    raw = open(src, "rb").read()
    if src.lower().endswith(".zip"):
        with zipfile.ZipFile(src) as z:
            raw = z.read(next(n for n in z.namelist() if n.lower().endswith(".fb2")))
    source = readable(raw)
    try:
        root = ET.fromstring(source)
    except ET.ParseError:
        root = ET.fromstring(mended(source))
    info = next(e for e in root.iter() if tag(e) == "title-info")
    get = lambda n: next((text(e) for e in info if tag(e) == n), "")
    title, lang = get("book-title") or "Без названия", get("lang") or "ru"
    author = next((" ".join(filter(None, (text(c) for c in e if tag(c) in ("first-name", "middle-name", "last-name")))) for e in info if tag(e) == "author"), "")
    images = {}
    for i, b in enumerate(e for e in root if tag(e) == "binary"):
        data = base64.b64decode(re.sub(r"\s", "", b.text or "") + "==")
        ext = "png" if data[:4] == b"\x89PNG" else "gif" if data[:3] == b"GIF" else "jpg"
        images[b.get("id")] = (f"img/{i}.{ext}", data, {"png": "image/png", "gif": "image/gif", "jpg": "image/jpeg"}[ext])

    def img(e):
        f = images.get(href(e).lstrip("#"))
        return f'<img src="{f[0]}" alt=""/>' if f else ""

    def inline(e):
        out = esc(e.text)
        for c in e:
            n = tag(c)
            if n == "image":
                out += img(c)
            elif n == "a" and (c.get("type") == "note" or re.fullmatch(r"\W*\d+\W*", text(c) or "x")):
                pass
            else:
                out += f"<{INLINE[n]}>{inline(c)}</{INLINE[n]}>" if n in INLINE else inline(c)
            out += esc(c.tail)
        return out

    def block(e):
        n = tag(e)
        if n in ("p", "v", "text-author"):
            return f"<p>{inline(e)}</p>"
        if n == "subtitle":
            return f"<h3>{inline(e)}</h3>"
        if n == "image":
            return f'<p class="c">{img(e)}</p>'
        if n == "empty-line":
            return "<br/>"
        if n == "table":
            return "<table>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in e) + "</table>"
        inner = "".join(block(c) for c in e)
        return f"<blockquote>{inner}</blockquote>" if n in ("epigraph", "cite", "poem") else inner

    pages = []  # (title, depth, body)

    def section(e, depth):
        head = " ".join(text(p) for t in e if tag(t) == "title" for p in t if text(p))
        own = "".join(block(c) for c in e if tag(c) not in ("section", "title"))
        subs = [c for c in e if tag(c) == "section"]
        if head or not pages:
            pages.append([head or title, depth, (f"<h1>{esc(head)}</h1>" if head else "") + own])
        else:
            pages[-1][2] += own
        for c in subs:
            section(c, depth + bool(head))

    cover = next((img(i) for e in info if tag(e) == "coverpage" for i in e), "")
    if cover:
        pages.append(["Обложка", 0, f'<p class="c">{cover}</p>'])
    for body in (e for e in root if tag(e) == "body" and (e.get("name") or "") not in ("notes", "comments", "footnotes")):
        section(body, 0)
    uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, title + author)}"
    manifest = "".join(f'<item id="p{i}" href="p{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(pages)))
    manifest += "".join(f'<item id="i{i}" href="{f}" media-type="{m}"' + (' properties="cover-image"' if cover and f in cover else "") + "/>" for i, (f, _, m) in enumerate(images.values()))
    nav = "".join(f'<li><a href="p{i}.xhtml">{esc(t)}</a></li>' for i, (t, _, _) in enumerate(pages))
    ncx = "".join(f'<navPoint id="n{i}" playOrder="{i + 1}"><navLabel><text>{esc(t)}</text></navLabel><content src="p{i}.xhtml"/></navPoint>' for i, (t, _, _) in enumerate(pages))
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("content.opf", f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{uid}</dc:identifier><dc:title>{esc(title)}</dc:title><dc:language>{esc(lang)}</dc:language><dc:creator>{esc(author)}</dc:creator><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>{manifest}</manifest><spine toc="ncx">' + "".join(f'<itemref idref="p{i}"/>' for i in range(len(pages))) + "</spine></package>")
        z.writestr("nav.xhtml", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{esc(title)}</title></head><body><nav epub:type="toc"><ol>{nav}</ol></nav></body></html>')
        z.writestr("toc.ncx", f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{esc(title)}</text></docTitle><navMap>{ncx}</navMap></ncx>')
        for i, (t, _, body) in enumerate(pages):
            z.writestr(f"p{i}.xhtml", XHTML.format(lang=esc(lang), title=esc(t), body=body))
        for f, data, _ in images.values():
            z.writestr(f, data)
    return title, len(pages), len(images)
