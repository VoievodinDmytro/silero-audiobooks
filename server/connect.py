"""Give the queue access to the OpenReader next to it, using the owner account created by .env. Run once."""
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
env = dict(line.split("=", 1) for line in (HERE / ".env").read_text().splitlines() if "=" in line)
os.environ["AUDIOBOOKS_READER"] = env["BASE_URL"]
sys.path.insert(0, str(HERE.parent))
import reader  # noqa: E402

browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def post(path, body):
    request = urllib.request.Request(env["BASE_URL"] + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Origin": env["BASE_URL"]})
    try:
        return browser.open(request, timeout=30).read()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path.split('?')[0]}: {e.code} {e.read()[:300]!r}")


def approve(line):
    code = line.split()[-1]
    # Looking at the request binds the code to the signed-in owner, as the page does.
    browser.open(env["BASE_URL"] + "/api/oauth/request?" + urllib.parse.urlencode({"user_code": code}), timeout=30).read()
    post("/api/auth/device/approve?" + urllib.parse.urlencode({"scope": reader.SCOPE}), {"userCode": code})


post("/api/auth/sign-in/email", {"email": env["BOOTSTRAP_ADMIN_EMAIL"], "password": env["BOOTSTRAP_ADMIN_PASSWORD"]})
os.umask(0o077)
print("connected, books in the reader:", len(reader.Api(approve)("GET", "/documents?limit=100")["data"]))
