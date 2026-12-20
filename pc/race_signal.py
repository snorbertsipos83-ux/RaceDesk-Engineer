"""LMU phase transitions, explicit announcements and delayed classification."""
import re
import time
from pathlib import Path
import xml.etree.ElementTree as ET

def parse(text):
    s=" ".join(text.lower().split()).rstrip("!. ")
    s=re.sub(r"^(?:race control|race director|warning):\s*", "", s)
    m=re.fullmatch(r"(?:the )?(?:pit ?lane|pits|pit exit) (?:is |are )?(?:now )?(open|closed)",s)
    if m:
        return ("exit_" if "pit exit" in s else "pit_")+m[1]
    m=re.fullmatch(r"(\d{1,3}) (seconds?|minutes?) (?:to|until|before) (?:the )?(?:start|race start|start of the race)",s)
    if not m:
        m=re.fullmatch(r"(?:the )?(?:race|session) starts? in (\d{1,3}) (seconds?|minutes?)",s)
    if m and 0<int(m[1])<=300:
        return "count_"+str(int(m[1])*(60 if m[2].startswith("minute") else 1))

phrases={
 "pit_open":("Nyitva a boxutca.","Pit lane open."),
 "pit_closed":("Zárva a boxutca.","Pit lane closed."),
 "exit_open":("Szabad a boxkijárat.","Pit exit open."),
 "exit_closed":("Zárva a boxkijárat.","Pit exit closed."),
 "lead_only":("A boxutca csak a vezető körben haladóknak nyitott.","Pits open to lead lap cars only."),
 "lights":("Indul a visszaszámlálás. Figyeld a rajtlámpákat!","Starting sequence. Watch the lights!"),
 "flag_end":("Kockás zászló.","Chequered flag."),
 "finished":("Célba értél.","You've crossed the finish line."),
 "dnf":("A játék kiesést jelzett.","Retirement recorded."),
 "dq":("A játék kizárást jelzett.","Disqualification recorded.")}

def words(code):
    if code.startswith("count_"):
        t=int(code[6:])
        n,hu,en=(t//60,"perc","minute") if t%60==0 else (t,"másodperc","second")
        return (f"{n} {hu} a kezdésig.",f"{n} {en}{'s' if n!=1 else ''} until the start.")
    return phrases[code]

class Signals:
    def __init__(self):
        self.prev=None
        self.done=False
        self.flag=False
        self.lights=False
        self.official=None
        self.started=time.time()
        self.seen=set()
        self.last={}
        self.watch=False
        self.review=False

    def accept(self,code,now):
        if code.startswith("count_"):
            if code in self.seen or (self.prev and self.prev[0] in (5,6,7,8)):
                return False
            self.seen.add(code)
        group="exit" if code.startswith("exit_") else "pit" if code.startswith("pit_") or code=="lead_only" else code
        old,at=self.last.get(group,(None,0))
        if code==old and now-at<8:
            return False
        self.last[group]=(code,now)
        return True

    def step(self,extra,race):
        phase=extra.get("phase")
        if phase in (None,9):
            return []
        y=extra.get("yellowState")
        light=extra.get("startLight",0)
        red=extra.get("redLights",0)
        old=self.prev
        self.prev=(phase,y,light,red)
        calls=[]
        if phase==6 and (not old or old[:2]!=(phase,y)) and y in (2,3,4):
            calls.append({2:"pit_closed",3:"lead_only",4:"pit_open"}[y])
        if not race:
            if phase==8 and old and old[0]!=8 and not self.flag:
                self.flag=True
                calls.append("flag_end")
            return calls
        if phase in (3,4) and not self.lights and (phase==4 or
                (old and old[0]==3 and old[2]==0 and 0<light<=red<=20)):
            self.lights=True
            calls.append("lights")
        status=extra.get("finishStatus")
        if not self.done and status in (1,2,3) and phase in (5,6,7,8):
            self.done=True
            calls.append({1:"finished",2:"dnf",3:"dq"}[status])
        if phase==8 and not self.flag:
            self.flag=True
            if not self.done:
                calls.append("flag_end")
        return calls

def result(path,track,length,name,started,ended):
    """Match the race start, layout and unique player. Never infer a final place."""
    try:
        if not name or not track or not length or path.stat().st_size>12000000:
            return
        data=path.read_bytes()
        # Only strip LMU's fixed, unused rFactor declaration. Reject other DTDs.
        data=re.sub(br'<!DOCTYPE rF \[\s*<!ENTITY rFEnt "rFactor Entity">\s*\]>',b'',data,count=1)
        if b"<!DOCTYPE" in data.upper() or b"\0" in data:
            return
        doc=ET.fromstring(data)
        race=doc.find(".//Race")
        if race is None or track.casefold().strip() not in [(doc.findtext(".//"+k) or "").strip().casefold() for k in ("TrackCourse","TrackVenue")]:
            return
        if not abs(float(doc.findtext(".//TrackLength"))-length)<3:
            return
        start=int(race.findtext("DateTime"))
        if not started-180<=start<=min(started+30,ended):
            return
        drivers=[a for a in race.findall("Driver") if (a.findtext("Name") or "").strip().casefold()==name.strip().casefold()]
        if len(drivers)!=1 or drivers[0].findtext("FinishStatus")!="Finished Normally":
            return
        car=drivers[0]
        pos,cls,laps=[int(car.findtext(k)) for k in ("Position","ClassPosition","Laps")]
        if 1<=cls<=pos<=len(race.findall("Driver")) and laps>0:
            return dict(position=pos,category=cls,laps=laps,source=path.name)
    except (OSError,ValueError,TypeError,ET.ParseError,LookupError):
        return

def follow(state,settings,track,length,name,archive,target):
    import lmu_telemetria
    base=lmu_telemetria.lmu_mappa(settings)
    if not base or not target:
        return
    folder=Path(base)/"UserData"/"Log"/"Results"
    ended=time.time()
    until=time.monotonic()+180
    while time.monotonic()<until:
        try:
            for file in sorted(folder.glob("*R*.xml"),reverse=True)[:5]:
                if file.stat().st_mtime<ended-5:
                    continue
                final=result(file,track,length,name,state.started,ended)
                if final:
                    state.official=final
                    target[0]["lmuResult"]=final
                    archive.kiertekeles(f"LMU végeredmény · P{final['position']} · kategória P{final['category']} · {final['laps']} kör",target)
                    return
        except OSError:
            pass
        time.sleep(2)
