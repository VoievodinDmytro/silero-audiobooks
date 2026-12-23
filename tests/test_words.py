"""Word times come from the voice itself: check them against the real sound."""
import _root  # noqa: F401
import re, numpy as np, silero_server as s
norm = lambda t: re.sub(r"[\W_]", "", t.lower())
TEXTS = ["В 1984 году учёный открыл молекулу — и не поверил. Он помолчал. Потом рассмеялся!",
         "По данным ООН, 30-летний инженер из США потратил $20,50 (около 15%) на IBM и т. д.",
         "Глава XVII. " + "Он шёл долго, очень долго, и дождь не кончался. " * 16]
for t in TEXTS:
    a, w = s.speak_timed(t, "eugene"); dur = len(a) / s.SR
    assert w and norm("".join(x["text"] for x in w)) == norm(t), (t, w)
    assert all(x["end"] > x["start"] for x in w) and all(x["start"] <= y["start"] + 1e-6 for x, y in zip(w, w[1:])) and w[-1]["end"] <= dur, w
    # pauses between sentences must be quiet and words loud, otherwise the times are shifted
    loud = lambda x, y: float(np.sqrt(np.mean(a[int(x * s.SR):max(int(y * s.SR), int(x * s.SR) + 1)] ** 2)))
    gaps = [(x["end"], y["start"]) for x, y in zip(w, w[1:]) if y["start"] - x["end"] > .12]
    inside, between = np.median([loud(x["start"], x["end"]) for x in w]), np.median([loud(x + .03, y - .03) for x, y in gaps]) if gaps else 0
    print(f"{dur:5.1f} s, words {len(w)}, pauses {len(gaps)}, loudness in words {inside:.3f}, in pauses {between:.4f}")
    assert between < inside / 5
    if len(w) < 20: print(" ".join(f"{x['text']}[{x['start']:.2f}-{x['end']:.2f}]" for x in w))
print("all passed")
