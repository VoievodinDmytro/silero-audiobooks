import _root  # noqa: F401
import io, json, urllib.request, urllib.error, soundfile as sf
B="http://127.0.0.1:8123"
def say(t,**k):
    r=urllib.request.Request(B+"/v1/audio/speech",json.dumps({"input":t,"voice":"eugene",**k}).encode(),{"Content-Type":"application/json"})
    with urllib.request.urlopen(r,timeout=90) as x: a,s=sf.read(io.BytesIO(x.read())); return round(len(a)/s,2),round(float(abs(a).max()),2),x.headers["Content-Type"]
print(json.load(urllib.request.urlopen(B+"/v1/audio/voices")))
for t in ["Пиво и воды.","В 1984 году было 13,8 млрд лет и 50 % звёзд, кв. N 50.","NASA и Big Bang, E = mc²","***","12","А"*30,"Очень длинное предложение, "*60]: print(repr(t[:40]),say(t))
print("wav",say("Проверка.",response_format="wav"),"unknown voice",say("Проверка.",voice="alloy",response_format="opus"))
