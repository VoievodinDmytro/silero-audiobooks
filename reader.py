"""Prepare a whole book in OpenReader, so it later plays at once with highlighting.
usage: reader.py prepare <book name> | reader.py stop <book name>
Uses OpenReader's public API. The user allows access once in the OpenReader window (device sign-in)."""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import books
import settings

try:
    import msvcrt
    lock_file = lambda f, on: msvcrt.locking(f.fileno(), msvcrt.LK_LOCK if on else msvcrt.LK_UNLCK, 1)
except ImportError:
    import fcntl
    lock_file = lambda f, on: fcntl.flock(f, fcntl.LOCK_EX if on else fcntl.LOCK_UN)

ROOT = Path(__file__).resolve().parent
TOKENS = settings.FILE.with_name("reader.json")  # access to the local OpenReader: never commit it
PORT = Path(os.environ.get("APPDATA", "")) / "OpenReader" / "app-port"
SCOPE = "documents:read documents:write audio:generate offline_access"
DEVICE = "urn:ietf:params:oauth:grant-type:device_code"


class Failed(RuntimeError):
    def __init__(self, status, body):
        self.status, self.body = status, body if isinstance(body, dict) else {}
        error = self.body.get("error")
        self.code = error.get("code") if isinstance(error, dict) else error
        text = error.get("message") if isinstance(error, dict) else self.body.get("error_description")
        super().__init__(f"OpenReader ответил {status}: {text or self.code or 'без пояснения'}")


def base():
    override = os.environ.get("AUDIOBOOKS_READER")
    return override or f"http://127.0.0.1:{PORT.read_text().strip()}"


def http(method, url, data=None, headers=None, timeout=120):
    """data: dict = JSON, str = form, bytes or file = as is."""
    head = dict(headers or {})
    if isinstance(data, dict):
        data, head["Content-Type"] = json.dumps(data).encode(), "application/json"
    elif isinstance(data, str):
        data, head["Content-Type"] = data.encode(), "application/x-www-form-urlencoded"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, head, method=method), timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            raise Failed(e.code, json.loads(raw)) from None
        except ValueError:
            raise Failed(e.code, None) from None
    return json.loads(raw) if raw.strip().startswith((b"{", b"[")) else raw


def alive():
    try:
        urllib.request.urlopen(base() + "/api/auth/ok", timeout=3).close()
        return True
    except (OSError, ValueError):
        return False


def start():
    """Open the reader and its voice when they are not running."""
    subprocess.Popen([sys.executable, str(ROOT / "start.pyw")], cwd=ROOT, creationflags=0x08000000)
    for _ in range(90):
        if alive():
            return
        time.sleep(2)
    raise RuntimeError("OpenReader не открылся")


class Api:
    def __init__(self, say=lambda s: print(s, flush=True)):
        self.url, self.say = base(), say
        self.load()

    def load(self):
        try:
            self.saved = json.loads(TOKENS.read_text("utf-8"))
        except (OSError, ValueError):
            self.saved = {}
        if self.saved.get("url") != self.url:  # the grant belongs to one address
            self.saved = {}
        self.access, self.until = self.saved.get("access", ""), self.saved.get("until", 0)

    def endpoints(self):
        return http("GET", self.url + "/.well-known/oauth-authorization-server/api/auth")

    def store(self, answer):
        self.access, self.until = answer["access_token"], time.time() + answer.get("expires_in", 900) - 60
        self.saved.update(refresh=answer.get("refresh_token", self.saved.get("refresh")), access=self.access, until=self.until)
        tmp = TOKENS.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.saved), "utf-8")
        os.replace(tmp, TOKENS)

    def connect(self):
        found, resource = self.endpoints(), self.url + "/api/v1"
        client = http("POST", found["registration_endpoint"], {
            "client_name": "Аудиокниги", "application_type": "native", "redirect_uris": ["http://127.0.0.1:43210/callback"],
            "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token", DEVICE],
            "response_types": ["code"], "scope": SCOPE, "resources": [resource]})["client_id"]
        self.saved = {"url": self.url, "client": client}
        form = {"client_id": client, "resource": resource}
        device = http("POST", found["device_authorization_endpoint"], urllib.parse.urlencode({**form, "scope": SCOPE}))
        self.say(f"~allow {device['user_code']}")
        if not os.environ.get("AUDIOBOOKS_READER"):
            os.startfile("openreader-desktop://oauth/device?" + urllib.parse.urlencode({"user_code": device["user_code"]}))
        pause, end = device.get("interval", 5), time.time() + device.get("expires_in", 600)
        while time.time() < end:
            time.sleep(pause)
            try:
                return self.store(http("POST", found["token_endpoint"], urllib.parse.urlencode(
                    {**form, "grant_type": DEVICE, "device_code": device["device_code"]})))
            except Failed as e:
                if e.code == "slow_down":
                    pause += 5
                elif e.code == "access_denied":
                    raise RuntimeError("доступ в OpenReader не разрешён") from None
                elif e.code != "authorization_pending":
                    raise
        raise RuntimeError("разрешение в OpenReader не нажато, попробуй ещё раз")

    def token(self):
        if time.time() < self.until:
            return self.access
        # A refresh token works once: the window and a running preparation must not both spend it.
        with open(TOKENS.with_suffix(".lock"), "a+b") as lock:
            lock.seek(0)
            lock_file(lock, True)
            try:
                old = self.access
                self.load()
                if self.access != old and time.time() < self.until:
                    return self.access  # the other one has just renewed it
                if self.saved.get("refresh"):
                    try:
                        self.store(http("POST", self.endpoints()["token_endpoint"], urllib.parse.urlencode(
                            {"grant_type": "refresh_token", "client_id": self.saved["client"], "refresh_token": self.saved["refresh"],
                             "resource": self.url + "/api/v1"}), timeout=8))
                        return self.access
                    except Failed as e:
                        if e.status >= 500 or e.status == 429:
                            raise
            finally:
                lock.seek(0)
                lock_file(lock, False)
        self.connect()  # never allowed, or disconnected in OpenReader
        return self.access

    def __call__(self, method, path, data=None):
        for attempt in range(6):
            try:
                return http(method, self.url + "/api/v1" + path, data, {"Authorization": "Bearer " + self.token()})
            except Failed as e:
                if e.status == 401 and attempt == 0:
                    self.until = 0
                elif e.status in (429, 503) and attempt < 5:
                    error = e.body.get("error")
                    time.sleep(min((error.get("retryAfterMs") if isinstance(error, dict) else 0) or 5000, 60_000) / 1000)
                else:
                    raise


def file_id(path):
    """OpenReader's document id is the SHA-256 of the file."""
    with open(path, "rb") as f:
        h = hashlib.sha256()
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def document(api, copy):
    """Put the book into the library when it is not there yet."""
    doc = file_id(copy)
    try:
        api("GET", f"/documents/{doc}")
        return doc
    except Failed as e:
        if e.status != 404:
            raise
    data = copy.read_bytes()
    up = api("POST", "/uploads", {"name": copy.name, "size": len(data)})
    url = urllib.parse.urljoin(api.url, up["url"])
    head = dict(up.get("headers") or {})
    if url.startswith(api.url + "/"):
        head["Authorization"] = "Bearer " + api.token()
    http(up.get("method", "PUT"), url, data, head, 600)
    made = api("POST", "/documents", {"source": {"type": "upload", "uploadId": up.get("uploadId") or up["id"]}})
    return (made.get("document") or made)["id"]


def mark(name):
    return books.READY / f"{name}.prepared"


def prepared():
    """{name: document id} of books whose current copy is fully prepared."""
    return marks("prepared")


def marks(kind):
    """{name: content} of mark files that are not older than the book's copy.
    prepared: every sentence is voiced; partial: "done/total"; added: the reader has the book."""
    out = {}
    for m in books.READY.glob(f"*.{kind}"):
        copy = m.with_suffix(".epub")
        if copy.exists() and m.stat().st_mtime >= copy.stat().st_mtime:
            out[m.stem] = m.read_text("utf-8").strip()
    return out


def share(limit=8):
    """Hand library books to the open reader, a few at a time. Returns [names], [(name, error)]."""
    app, known, sent, bad = Path(os.environ["LOCALAPPDATA"]) / "Programs/OpenReader Desktop/OpenReader Desktop.exe", marks("added"), {}, []
    if not app.exists() or not alive():
        return [], []
    for name in books.library():
        if name not in known and name not in SKIP and len(sent) < limit:
            try:
                sent[name] = books.listening_copy(name)
            except Exception as e:
                SKIP.add(name)
                bad.append((name, str(e) or type(e).__name__))
    if sent:
        subprocess.Popen([str(app), *map(str, sent.values())], cwd=app.parent)
        for name, copy in sent.items():
            mark(name).with_suffix(".added").write_text(file_id(copy), "utf-8")
    return list(sent), bad


SKIP = set()  # books that could not be read, not tried again until the next start


# Fixed ids: the folders are found again even when the user renames them.
FOLDERS = {"ready": ("audiobooks-ready", "✓ Готовы заранее"), "busy": ("audiobooks-busy", "⏳ Готовятся"),
           "live": ("audiobooks-live", "○ Озвучатся на ходу")}


def file_books(api, wanted):
    """Sort books into folders by state. wanted: {document id: "ready" | "busy" | "live"}.
    Books the user keeps in folders of their own stay there. Returns ids the reader does not have (yet)."""
    have, ours, cursor = {}, {i for i, _ in FOLDERS.values()}, None
    while True:
        page = api("GET", "/documents?" + urllib.parse.urlencode({"limit": 100, **({"cursor": cursor} if cursor else {})}))
        have.update((d["id"], d.get("folderId")) for d in page["data"])
        cursor = page.get("nextCursor")
        if not cursor:
            break
    exist = {f["id"] for f in api("GET", "/folders?limit=200")["data"]}
    for state, (folder, title) in FOLDERS.items():
        if folder not in exist:
            api("POST", "/folders", {"id": folder, "name": title})
            time.sleep(0.01)  # folders are ordered by creation time
        move = [d for d, s in wanted.items() if s == state and d in have and have[d] != folder and (not have[d] or have[d] in ours)]
        for i in range(0, len(move), 100):
            api("PATCH", "/documents", {"ids": move[i:i + 100], "folderId": folder})
    return set(wanted) - set(have)


def request(api, doc):
    # No voice here: the reader's own choice for the book is used, otherwise the audio would not fit playback.
    return api("POST", f"/documents/{doc}/audiobooks", {"format": "mp3", "speed": 1})


def prepare(name):
    copy = books.listening_copy(name)
    if not os.environ.get("AUDIOBOOKS_READER") and not (alive() and voice()):
        start()
    api = Api()
    doc = document(api, copy)
    job, idle = request(api, doc), 0
    while True:
        seg, gen = job.get("segments") or {}, job.get("generation") or {}
        total = seg.get("plannedSegments") or 0
        done = (seg.get("completedSegments") or 0) + (seg.get("skippedSegments") or 0)
        if total:
            chapter = next((c["title"] for c in seg.get("chapters") or [] if c["completedSegments"] + c["skippedSegments"] < c["plannedSegments"]), "")
            print(f"@{done}/{total}|{chapter}", flush=True)
            mark(name).with_suffix(".partial").write_text(f"{done}/{total}", "utf-8")
        # The sound of every sentence is ready. The reader would now also build one big file, playback does not need it.
        if job.get("status") == "ready" or total and done >= total:
            break
        if job.get("status") in ("cancelled", "stopped"):
            raise RuntimeError("подготовку остановили в OpenReader")
        if gen.get("issue"):
            raise RuntimeError(f"OpenReader остановил озвучку: {gen['issue']}")
        idle = idle + 1 if gen.get("state") == "idle" else 0
        time.sleep(max(3, min((job.get("retryAfterMs") or 0) / 1000, 60)))
        job = request(api, doc) if idle >= 3 else api("GET", f"/documents/{doc}/audiobooks/{job['id']}")
        idle = idle % 3
    if seg and seg.get("skippedSegments", 0) > total / 20:
        raise RuntimeError(f"не озвучено фрагментов: {seg['skippedSegments']} из {total}")
    mark(name).write_text(doc, "utf-8")
    mark(name).with_suffix(".added").write_text(doc, "utf-8")
    mark(name).with_suffix(".partial").unlink(missing_ok=True)


def voice():
    try:
        urllib.request.urlopen("http://127.0.0.1:8123/health", timeout=3).close()
        return True
    except OSError:
        return False


def stop(name):
    """Ending our process does not end the work inside OpenReader."""
    if alive() and TOKENS.exists():
        api = Api()
        doc = file_id(books.listening_copy(name))
        for job in api("GET", f"/documents/{doc}/audiobooks").get("data", []):
            if job.get("status") not in ("ready", "cancelled", "failed"):
                api("POST", f"/documents/{doc}/audiobooks/{job['id']}/cancel")


if __name__ == "__main__":
    try:
        {"prepare": prepare, "stop": stop}[sys.argv[1]](sys.argv[2])
    except Exception as e:
        print(f"!{e}", flush=True)
        sys.exit(1)
