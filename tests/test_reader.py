"""The OpenReader connection against a small fake of its public API; no network, no real library."""
import _root  # noqa: F401
import hashlib, json, os, sys, tempfile, threading, urllib.parse, zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
T = Path(tempfile.mkdtemp()); os.environ["AUDIOBOOKS_TEST"] = str(T)
st = dict(polls=0, refresh=0, docs={}, up={}, jobs={}, posts=0, log=[], live="", old=set(), drop=0, deny=False, folders={})
class H(BaseHTTPRequestHandler):
    def out(self, code, body): b = json.dumps(body).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def err(self, code, name): self.out(code, {"error": {"code": name, "message": name, "retryAfterMs": 10}})
    def grant(self): st["old"].add(st["live"]); st["live"] = f"t{len(st['old'])}"; self.out(200, {"access_token": st["live"], "refresh_token": "r" + st["live"], "expires_in": 900})
    def go(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); p = self.path; m = self.command; st["log"].append(m + " " + p)
        if p == "/api/auth/ok": return self.out(200, {})
        if "well-known" in p: return self.out(200, {"registration_endpoint": U + "/reg", "device_authorization_endpoint": U + "/dev", "token_endpoint": U + "/tok"})
        if p == "/reg": return self.out(201, {"client_id": "c1"})
        if p == "/dev": return self.out(200, {"device_code": "d", "user_code": "ABCD-1234", "interval": 0, "expires_in": 60})
        if p == "/tok":
            f = dict(urllib.parse.parse_qsl(raw.decode())); assert f["resource"] == U + "/api/v1" and f["client_id"] == "c1"
            if f["grant_type"] == "refresh_token": st["refresh"] += 1; assert f["refresh_token"] == "r" + st["live"], "reused refresh token"; return self.grant()
            st["polls"] += 1
            if st["deny"]: return self.out(400, {"error": "access_denied"})
            return self.out(400, {"error": "authorization_pending"}) if st["polls"] < 3 else self.grant()
        if self.headers.get("Authorization") != "Bearer " + st["live"]: return self.err(401, "INVALID_TOKEN")
        p = p.removeprefix("/api/v1")
        if p == "/uploads": st["name"] = json.loads(raw)["name"]; return self.out(201, {"id": "u1", "url": "/api/v1/uploads/u1/file", "headers": {"X-Need": "1"}, "expiresAt": 1})
        if p == "/uploads/u1/file": assert self.headers["X-Need"] == "1"; st["up"]["u1"] = raw; return self.out(200, {})
        if p.startswith("/documents?"): ids = sorted(st["docs"]); c = int(dict(urllib.parse.parse_qsl(p.split("?")[1])).get("cursor", 0)); return self.out(200, {"data": [{"id": i, **({"folderId": st["docs"][i]} if isinstance(st["docs"][i], str) else {})} for i in ids[c:c + 2]], "nextCursor": str(c + 2) if c + 2 < len(ids) else None})
        if p == "/folders?limit=200": return self.out(200, {"data": [{"id": i} for i in st["folders"]]})
        if p == "/folders": f = json.loads(raw); assert f["id"] not in st["folders"]; st["folders"][f["id"]] = f["name"]; return self.out(201, f)
        if p == "/documents" and m == "PATCH": f = json.loads(raw); assert f["folderId"] in st["folders"]; st["docs"].update({i: f["folderId"] for i in f["ids"]}); return self.out(200, {})
        if p == "/documents": d = hashlib.sha256(st["up"]["u1"]).hexdigest(); st["docs"][d] = 1; return self.out(201, {"id": d})
        doc = p.split("/")[2]
        if doc not in st["docs"]: return self.err(404, "NOT_FOUND")
        if p.endswith("/cancel"): st["cancelled"] = True; return self.out(200, {})
        if "/audiobooks" in p:
            if m == "POST": st["posts"] += 1; assert json.loads(raw) == {"format": "mp3", "speed": 1}
            elif p.endswith("/audiobooks"): return self.out(200, {"data": [{"id": "j1", "status": "generating"}], "nextCursor": None})
            if st["drop"]: st["drop"] -= 1; return self.err(503, "BUSY")
            n = st["n"] = st.get("n", 0) + 5; idle = st.get("idle") and st["posts"] < 2
            return self.out(200, {"id": "j1", "status": st.get("status", "generating"), "retryAfterMs": None, "generation": {"state": "idle" if idle else "generating", "issue": st.get("issue")},
                "segments": {"plannedSegments": 10, "completedSegments": 3 if idle else min(n, 10), "skippedSegments": 0, "chapters": [{"title": "Глава", "plannedSegments": 10, "completedSegments": min(n, 9), "skippedSegments": 0}]}})
        return self.out(200, {"id": doc})
    do_GET = do_POST = do_PUT = do_PATCH = go
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); U = f"http://127.0.0.1:{srv.server_port}"; os.environ["AUDIOBOOKS_READER"] = U; threading.Thread(target=srv.serve_forever, daemon=True).start()
import books, reader
reader.time.sleep = lambda s: None
books.library(); src = books.LIBRARY / "Маяк.epub"
with zipfile.ZipFile(src, "w") as z: z.writestr("a.xhtml", "<html><body><h1>Г</h1><p>т</p></body></html>")
reader.prepare("Маяк"); assert st["polls"] == 3 and reader.prepared() == {"Маяк": next(iter(st["docs"]))} and st["name"] == "Маяк.epub"
def expire(): s = json.loads(reader.TOKENS.read_text()); s["until"] = 0; reader.TOKENS.write_text(json.dumps(s))
reader.prepare("Маяк"); assert st["refresh"] == 0; expire()
st["log"].clear(); st["drop"] = 1; reader.prepare("Маяк"); assert st["refresh"] == 1 and "POST /reg" not in st["log"] and not any("uploads" in x for x in st["log"]); print("second time: no approval, no upload, survives 503")
assert set(reader.marks("added")) == {"Маяк"} and not reader.marks("partial"); reader.stop("Маяк"); assert st["cancelled"]
st.update(idle=True, posts=0, n=0); reader.prepare("Маяк"); assert st["posts"] == 2; print("idle job is requested again"); st["idle"] = False
for k, v, word in (("issue", "PROVIDER_UNAVAILABLE", "PROVIDER"), ("status", "cancelled", "остановили")):
    st.update({k: v, "n": -99})
    try: reader.prepare("Маяк"); raise SystemExit("no error for " + k)
    except RuntimeError as e: assert word in str(e), e
    st.pop(k)
real = dict(st["docs"]); st["docs"] = {"a": 1, "b": 1, "c": 1, "mine": "own-folder"}
want = {"a": "ready", "b": "busy", "c": "live", "mine": "live", "gone": "live"}
assert reader.file_books(reader.Api(), want) == {"gone"} and st["docs"] == {"a": "audiobooks-ready", "b": "audiobooks-busy", "c": "audiobooks-live", "mine": "own-folder"} and len(st["folders"]) == 3
st["log"].clear(); reader.file_books(reader.Api(), {**want, "b": "ready"}); assert st["docs"]["b"] == "audiobooks-ready" and sum(x.startswith("PATCH") for x in st["log"]) == 1 and "POST /folders" not in st["log"]; print("folders follow the state, own folders stay")
import concurrent.futures as cf
expire(); r0 = st["refresh"]
with cf.ThreadPoolExecutor(6) as ex: assert len({f.result() for f in [ex.submit(reader.Api().token) for _ in range(6)]}) == 1
assert st["refresh"] == r0 + 1; print("six at once spend the refresh token once"); st["docs"] = real
reader.TOKENS.unlink(); st["deny"] = True; st["polls"] = 9
try: reader.prepare("Маяк"); raise SystemExit("denied but passed")
except RuntimeError as e: assert "не разрешён" in str(e), e
os.utime(books.READY / "Маяк.epub", (9e9, 9e9)); assert reader.prepared() == {}; print("changed copy must be prepared again\nall passed")
