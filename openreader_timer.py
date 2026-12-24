"""Add a sleep timer to the player of OpenReader (for the server image): a moon button next to the speed.
Browsers keep the player file for a year, so the changed one gets a new name and the pages are pointed at it.
Unknown versions are left alone.
usage: openreader_timer.py <.next folder> <output>"""
import hashlib
import sys
from pathlib import Path

START = 'e.s(["f",0,function({isPlaybackReady:'
SPEED = "children:(0,t.jsx)(k,{disabled:A,setAudioPlayerSpeedAndRestart:z})"
SPEED_NEW = f"children:(0,t.jsx)(SleepTimer,{{isPlaying:b,togglePlay:j,positionSec:V,{SPEED}}})"
# Time is compared with the clock, not counted: a locked phone slows page timers down.
# positionSec moves while the sound plays, so it wakes the check as well.
# The button appears after the first render, the server does not know about it.
TIMER = """function SleepTimer({isPlaying:e,togglePlay:a,positionSec:n,children:r}){
let[l,o]=(0,s.useState)(!1),[d,c]=(0,s.useState)(null),[,u]=(0,s.useState)(0),p=(0,s.useRef)(null);
(0,s.useEffect)(()=>{p.current={isPlaying:e,togglePlay:a}});
(0,s.useEffect)(()=>o(!0),[]);
let g=(0,s.useCallback)(()=>{if(null===d)return;if(Date.now()<d.at)return u(e=>e+1);c(null),p.current.isPlaying&&p.current.togglePlay()},[d]);
(0,s.useEffect)(()=>{if(null===d)return;let e=setInterval(g,1e3);return()=>clearInterval(e)},[d,g]);
(0,s.useEffect)(()=>{null!==d&&Date.now()>=d.at&&g()},[n,d,g]);
if(!l)return r;
let x=null===d?0:Math.max(1,Math.ceil((d.at-Date.now())/6e4)),f=null===d?"Таймер сна":`Таймер сна: осталось ${x} мин`;
return(0,t.jsxs)("div",{className:"flex items-center gap-1",children:[r,(0,t.jsxs)(b.v,{className:"relative",children:[
(0,t.jsxs)(b.J,{"aria-label":f,title:f,className:"px-1.5 py-0.5 text-xs sm:px-2 sm:py-1 sm:text-sm",children:[
(0,t.jsx)("svg",{"aria-hidden":!0,viewBox:"0 0 24 24",className:null===d?"h-3.5 w-3.5":"h-3.5 w-3.5 text-accent",fill:"none",stroke:"currentColor",strokeWidth:"2",strokeLinecap:"round",strokeLinejoin:"round",children:(0,t.jsx)("path",{d:"M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z"})}),
null!==d&&(0,t.jsx)("span",{className:"text-accent",style:{marginLeft:3},children:x})]}),
(0,t.jsx)(b.T,{anchor:"top",children:({close:e})=>(0,t.jsxs)("div",{role:"group","aria-label":"Таймер сна",style:{minWidth:150},children:[
(0,t.jsx)("div",{className:y.default.title,children:"Остановить через"}),
[5,15,30,45,60,90].map(a=>(0,t.jsx)("button",{type:"button","aria-pressed":d?.min===a,className:(0,h.f)("w-full rounded-md text-left text-sm hover:text-accent",d?.min===a?"text-accent":"text-foreground"),style:{display:"block",padding:"9px 6px"},onClick:()=>{c({min:a,at:Date.now()+6e4*a}),e()},children:`${a} мин`},a)),
null!==d&&(0,t.jsx)("button",{type:"button",className:"w-full rounded-md text-left text-sm text-danger",style:{display:"block",padding:"9px 6px"},onClick:()=>{c(null),e()},children:"Выключить таймер"})]})})]})]})}
"""


def patch(s):
    for a in (START, SPEED):
        if s.count(a) != 1:
            raise ValueError(f"this OpenReader version is different, nothing changed: {a[:60]!r} found {s.count(a)} times")
    return s.replace(SPEED, SPEED_NEW).replace(START, TIMER + START)


def build(source, target):
    source, target = Path(source), Path(target)
    found = [p for p in (source / "static/chunks").glob("*.js") if START in p.read_text("utf-8")]
    if len(found) != 1:
        raise ValueError(f"expected one file with the player, found {len(found)}")
    old = found[0]
    code = patch(old.read_text("utf-8")).encode("utf-8")
    new = f"timer-{hashlib.sha256(code).hexdigest()[:12]}"
    pages = [p for p in source.rglob("*") if p.is_file() and p != old and "cache" not in p.relative_to(source).parts[:1]
             and p.suffix in (".js", ".json", ".html", ".rsc", ".css") and old.stem.encode() in p.read_bytes()]
    if not pages:
        raise ValueError("no page uses the player")
    if any("static" in p.relative_to(source).parts[:1] for p in pages):
        raise ValueError("another cached file names the player, renaming it is not enough")
    files = {Path("static/chunks") / f"{new}.js": code}
    files.update({p.relative_to(source): p.read_bytes().replace(old.stem.encode(), new.encode()) for p in pages})
    for name, data in files.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_bytes(data)
    return sorted(map(str, files))


if __name__ == "__main__":
    try:
        print(*build(sys.argv[1], sys.argv[2]), sep="\n")
    except (ValueError, OSError) as e:
        sys.exit(str(e))
