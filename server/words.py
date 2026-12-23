"""How many of the voiced sentences carry word times, asked the way the reading page does. usage: words.py [part of the name]"""
import os
import sys
import time
from pathlib import Path

# The address must be the one OpenReader calls itself, access is bound to it.
ENV = Path(__file__).resolve().with_name(".env").read_text().splitlines()
os.environ.setdefault("AUDIOBOOKS_READER", next(x[9:] for x in ENV if x.startswith("BASE_URL=")))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import reader  # noqa: E402

api = reader.Api()
for d in api("GET", "/documents?limit=100")["data"]:
    if not all(a.lower() in d["name"].lower() for a in sys.argv[1:]):
        continue
    path = f"/documents/{d['id']}/playback"
    for _ in range(10):
        plan = api("POST", path + "/prepare", {})
        if plan["status"] == "ready":
            break
        time.sleep(2)
    session = api("POST", path + "/sessions", {k: plan[k] for k in ("planId", "planSignature")} | {"ordinal": 0})
    voiced = words = 0
    bare = []
    for start in range(0, len(plan["segments"]), 64):
        rows = api("GET", session["timelineUrl"].split("/api/v1")[1] + f"?minOrdinal={start}&limit=64&rows=window")["segments"]
        ready = [r for r in rows if r.get("generated")]
        if not ready:
            break
        for r in ready:
            voiced += 1
            if (r.get("alignment") or {}).get("words"):
                words += 1
            else:
                bare.append(r["ordinal"])
    texts = {s["ordinal"]: s["text"] for s in plan["segments"]}
    print(f"{d['name']}: озвучено {voiced} из {len(texts)}, со словами {words}")
    for o in bare[:8]:
        print("   без слов:", texts[o][:110])
