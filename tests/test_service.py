"""Voice and summary services against a small fake server; no network."""
import _root  # noqa: F401
import json, os, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
os.environ["AUDIOBOOKS_TEST"] = tempfile.mkdtemp()
import io, numpy as np, soundfile as sf, settings, voices, summarize
seen = []; fail = [0]
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); seen.append((self.path, self.headers["Authorization"], b))
        if fail[0]: fail[0] -= 1; self.send_response(503); self.end_headers(); return
        if b["model"] == "bad": self.send_response(401); self.end_headers(); self.wfile.write(b"no key"); return
        if "speech" in self.path: f = io.BytesIO(); sf.write(f, np.ones(2400, "f4") * .1, 24000, format="WAV"); out = f.getvalue()
        else: out = json.dumps({"choices": [{"message": {"content": "<think>x</think>" + "Глава о маяке и смотрителе. " * 5}}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(out)
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/v1/"
v = voices.make({"source": "service", "url": url, "model": "m", "voice": "v", "key": "k"})
assert v.sr == 24000 and seen[0][:2] == ("/v1/audio/speech", "Bearer k")
long = "Предложение номер один. " * 200; seen.clear(); n = len(v.say(long)); assert n == 2400 * len(seen) and "".join(x[2]["input"] for x in seen).replace(" ", "") == long.replace(" ", "")
fail[0] = 1; assert len(v.say("Повтор.")) == 2400; assert len(v.say("***")) == 6000
for bad in ({"url": url, "model": "bad"}, {"url": "http://127.0.0.1:9/v1", "model": "m"}):
    try: voices.make({"source": "service", "voice": "", "key": "", **bad}); raise SystemExit("no error")
    except RuntimeError as e: print("error text:", e)
s = {**settings.DEFAULT["summary"], "source": "service", "url": url, "model": "m", "length": "short", "no_spoilers": False, "extra": "Без имён."}
seen.clear(); p = summarize.ask("К", "Т", s); body = seen[0][2]["messages"][0]["content"]
assert "think" not in p[0] and "30–60 слов" in body and "Без имён." in body and "развязку" not in body and settings.is_local(url) and not settings.is_local("https://api.x.com/v1")
print("all passed")
