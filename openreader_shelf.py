"""Make OpenReader show the whole library at once (for the server image): no "Load more" up to 200 books,
and the last seen list is on the screen while the fresh one loads.
Browsers keep these files for a year, so the changed ones get new names and the pages are pointed at them.
Unknown versions are left alone.
usage: openreader_shelf.py <.next folder> <output>"""
import hashlib
import sys
from pathlib import Path

LIMIT = "limit:String(n?20:24)"
LIMIT_NEW = "limit:String(n?20:200)"  # 200 is the most the server gives in one answer
QUERY = 'queryFn:({pageParam:e,signal:t})=>(0,eh.J)(q,e,t),initialPageParam:null,'
# Only first pages without a search are kept. The key holds the user and the view, so lists do not mix.
QUERY_NEW = ('queryFn:({pageParam:e,signal:t})=>(0,eh.J)(q,e,t).then(t=>{if(!e&&!q.q)try{localStorage.setItem('
             '"shelf:"+JSON.stringify([L,q]),JSON.stringify(t))}catch{}return t}),'
             'placeholderData:()=>{if(q.q)return;try{let e=JSON.parse(localStorage.getItem("shelf:"+JSON.stringify([L,q])));'
             'if(Array.isArray(e?.data))return{pages:[e],pageParams:[null]}}catch{}},initialPageParam:null,')
# The reading pages have their own copy of the list request, but show no list: left as it is.
PAGE = "app/page_client-reference-manifest.js"


def build(source, target):
    source, target = Path(source), Path(target)
    chunks = {p: p.read_text("utf-8") for p in (source / "static/chunks").glob("*.js")}
    pages = {p: p.read_bytes() for p in source.rglob("*") if p.is_file() and p.suffix in (".js", ".json", ".html", ".rsc", ".css")
             and "cache" not in p.relative_to(source).parts[:1]}
    library = next(b for p, b in pages.items() if p.as_posix().endswith("(app)/" + PAGE))
    files, names = {}, {}
    for old, new in ((LIMIT, LIMIT_NEW), (QUERY, QUERY_NEW)):
        found = [p for p, s in chunks.items() if old in s and p.stem.encode() in library]
        if len(found) != 1 or chunks[found[0]].count(old) != 1:
            raise ValueError(f"this OpenReader version is different, nothing changed: {old[:60]!r} is in {len(found)} files")
        code = chunks[found[0]].replace(old, new).encode("utf-8")
        name = f"shelf-{hashlib.sha256(code).hexdigest()[:12]}"
        names[found[0].stem.encode()] = name.encode()
        files[Path("static/chunks") / f"{name}.js"] = code
    for p, data in pages.items():
        if not any(n in data for n in names):
            continue
        if "static" in p.relative_to(source).parts[:1]:
            raise ValueError("another cached file names the changed one, renaming it is not enough")
        for n, m in names.items():
            data = data.replace(n, m)
        files[p.relative_to(source)] = data
    for name, data in files.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_bytes(data)
    return sorted(map(str, files))


if __name__ == "__main__":
    try:
        print(*build(sys.argv[1], sys.argv[2]), sep="\n")
    except (ValueError, OSError, StopIteration) as e:
        sys.exit(str(e) or "the library page was not found")
