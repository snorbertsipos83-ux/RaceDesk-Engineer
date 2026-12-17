"""Read-only LMU player telemetry and adaptive local REST scheduling."""
import math
import struct
import time
from collections import deque


def number(x, low=0, high=1e6):
    return type(x) in (float,int) and math.isfinite(x) and low<=x<=high


def player(buf):
    # LMU TelemInfoV01, pack(4), 1888 bytes. No native long on non-Windows.
    slot,dt,elapsed,lap=struct.unpack_from("<idd i",buf)
    if not number(elapsed) or not number(dt,0,2) or any(v>1 for v in buf[745:749]):
        return None
    d=dict(slot=slot,elapsed=elapsed,lap=lap,lc=buf[766],steps=buf[767],wiper=buf[749])
    for i,k in enumerate(("invalid","absOn","tcOn","limiter"),745):
        d[k]=bool(buf[i])
    for i,k in enumerate(("tc","slip","cut","abs","map","migration","front","rear")):
        v,m=buf[750+i*2:752+i*2]
        d[k]=v if v<=m and m not in (0,255) else None
    for i,k in enumerate(("regen","soc","ve","elotte","mogotte","ahead","behind")):
        v=struct.unpack_from("<f",buf,768+i*4)[0]
        if k in ("ve","soc"):
            v=(v if v<=1.0001 else v/100) if number(v,0,100) else None
        elif not number(v,-1500 if k=="regen" else 0,3600):
            v=None
        d[k]=round(v,5) if v is not None else None
    return d


def trace(m,t,live):
    if not live:
        return
    for key in ("absOn","tcOn","invalid","regen","soc","ve"):
        if live.get(key) is not None:
            m[key]=live[key]
    if m["spd"]>45:
        # Large deviations only. Static radius is approximate under load.
        locked=spin=0
        for i,w in enumerate(t.mWheels):
            r=w.mStaticUndeflectedRadius
            if not 20<=r<=50 or w.mDetached or w.mFlat or w.mTireLoad<200:
                continue
            ratio=abs(w.mRotation)*r*.036/m["spd"]
            if m["brk"]>15 and ratio<.55:
                locked|=1<<i
            if m["thr"]>40 and ratio>1.25:
                spin|=1<<i
        m.update(lockMask=locked,spinMask=spin)


class Poll:
    """One worker, one in-flight request. Do not retry failed fast paths in a busy loop."""
    def __init__(self):
        self.due={}
        self.errors={}
        self.last={}
        self.calls=deque(maxlen=600)
        self.failed=0
        self.slow=0
        self.ms=None

    def request(self,key,period,fn,force=False):
        now=time.monotonic()
        if now<self.due.get(key,0) and not (force and not self.errors.get(key)):
            return
        self.calls.append(now)
        try:
            v=fn()
            if v is None or v=={} or v==[]:
                raise ValueError()
        except Exception:
            self.failed+=1
            self.errors[key]=min(6,self.errors.get(key,0)+1)
            self.due[key]=time.monotonic()+max(2**self.errors[key],min(period,10))
            return
        self.ms=round((time.monotonic()-now)*1000,1)
        self.slow+=int(self.ms>500)
        self.errors[key]=0
        self.last[key]=now
        self.due[key]=time.monotonic()+max(period,5 if self.ms>500 else 0)
        return v

    def stats(self):
        now=time.monotonic()
        return dict(rpm=sum(now-v<60 for v in tuple(self.calls)),failed=self.failed,slow=self.slow,
                    latency=self.ms,age={k:round(now-v,2) for k,v in self.last.copy().items()})


def selected(menu):
    if isinstance(menu,dict):
        menu=menu.get("pitMenu")
    result={}
    for entry in menu if isinstance(menu,list) else []:
        if not isinstance(entry,dict):
            continue
        options=entry.get("settings")
        i=entry.get("currentSetting")
        if type(i) is int and isinstance(options,list) and 0<=i<len(options) and isinstance(options[i],dict):
            value=options[i].get("text")
            if isinstance(value,str):
                result[str(entry.get("name")).strip().rstrip(":").upper()]=value[:64]
    return result


def service(raw,me,box,menu=None):
    """What-if service durations. Unknown rates must not produce zero-second stops."""
    if not isinstance(raw,dict):
        return {}
    times=(raw.get("pitStopTimes") or {})
    t=times.get("times") if isinstance(times,dict) else None
    if not isinstance(t,dict):
        t={}
    settings=selected(menu) or selected(raw.get("pitMenu"))
    advice=raw.get("pitRecommendations")
    advice=advice if isinstance(advice,dict) else {}
    game=raw.get("pitStopLength")
    game=game.get("timeInSeconds") if isinstance(game,dict) else None
    out=dict(menu=settings,game=game if number(game,.01,3600) else None,
             recommended={k:v for k,v in advice.items() if number(v)},warnings=[],options={})
    if settings.get("REPLACE BRAKES","").lower()=="yes":
        out["warnings"].append("brakes")
    out["jobs"]={k:t[k] for k in ("DriverChange","BrakeChange","FixAeroDamage","FixAllDamage","FourTireChange","FrontWingReplace") if number(t.get(k),0,3600)}
    if not box or not box.get("target") or box.get("unknown") or box.get("now")!=me.get("lap"):
        return out
    target=box["target"]
    remaining=box["finish"]-target
    if box.get("stops")!=1 or remaining<1:
        return out
    after=remaining+box.get("reserve",.3)
    before=max(0,box["left"]-remaining)
    fuel,rate=me.get("fuel"),me.get("fuelPerLap")
    if not number(rate,.001,100) or not number(fuel):
        return out
    litres=max(0,after*rate-max(0,fuel-before*rate))
    out["litres"]=round(litres,2)
    if number(me.get("fuelCap"),1) and after*rate>me["fuelCap"]:
        out["warnings"].append("tank")
    ve,usage=me.get("ve"),box.get("veRate")
    energy=0
    if number(ve,0,1) and number(usage,.00001,1):
        need=after*usage
        energy=max(0,need-max(0,ve-before*usage))
        out["energy"]=round(energy*100,1)
        if need>1:
            out["warnings"].append("capacity")
        try:
            pct=float(settings["VIRTUAL ENERGY"].split("%")[0])/100
            if "%" in settings["VIRTUAL ENERGY"] and pct+.0001<energy:
                out["warnings"].append("energy")
        except (ValueError,KeyError):
            pass
    elif box.get("vePending") or box.get("ve"):
        out["warnings"].append("unknownVE")
        return out
    for key in ("FUEL","FUEL AMOUNT"):
        if key in settings:
            import re
            match=re.fullmatch(r"\s*([0-9]+(?:[.,][0-9]+)?)\s*[lL]\s*",settings[key])
            if match and float(match[1].replace(",","."))+.05<litres:
                out["warnings"].append("fuel")
                break
    def duration(amount,prefix):
        if not amount:
            return 0
        fill,add,remove=(t.get(prefix+x) for x in ("FillRate","Insert","Remove"))
        if number(fill,.00001) and number(add) and number(remove):
            return amount/fill+add+remove
    fuelTime=duration(litres,"Fuel")
    veTime=duration(energy,"virtualEnergy")
    if fuelTime is None or veTime is None:
        return out
    jobs=[(fuelTime,"FuelTimeConcurrent"),(veTime,"virtualEnergyTimeConcurrent")]
    for name,key,flag in (("fill",None,None),("tyres","FourTireChange","TireTimeConcurrent"),
                          ("aero","FixAeroDamage","FixTimeConcurrent"),("repair","FixAllDamage","FixTimeConcurrent"),
                          ("brakes","BrakeChange","BrakeTimeConcurrent"),("driver","DriverChange","DriverConcurrent")):
        if key and key not in out["jobs"]:
            continue
        work=jobs+([(t[key],flag)] if key else [])
        serial=sum(v for v,f in work if t.get(f)!=1)
        parallel=max([v for v,f in work if t.get(f)==1] or [0])
        out["options"][name]=round(max(serial,parallel),1)
    out["breakEven"]={key:round((v-out["options"]["fill"])/remaining,3)
                      for key,v in out["options"].items() if key in ("repair","aero","tyres")}
    return out


def effects(trace,apices,length):
    """Time integration over real samples. Do not bridge a missing telemetry interval."""
    if not apices:
        return {}
    bins=[dict(n=n+1,abs=0.,tc=0.,lock=0.,spin=0.,trail=0.,samples=0,lockMask=0,spinMask=0) for n in range(len(apices))]
    regen=0
    seconds=0
    for a,b in zip(trace,trace[1:]):
        dt=b["t"]-a["t"]
        if not 0<dt<=.2 or not all(k in a for k in ("absOn","tcOn")):
            continue
        seconds+=dt
        if number(a.get("regen"),0,1500):
            regen+=a["regen"]*dt
        dist,i=min((abs((a["d"]-x+length/2)%length-length/2),i) for i,x in enumerate(apices))
        if dist>180:
            continue
        z=bins[i]
        z["samples"]+=1
        for key,source in (("abs","absOn"),("tc","tcOn"),("lock","lockMask"),("spin","spinMask")):
            if a.get(source):
                z[key]+=dt
        for k in ("lockMask","spinMask"):
            z[k]|=a.get(k,0)
        if a["brk"]>5 and abs(a["str"])>.1:
            z["trail"]+=dt
    if not seconds:
        return {}
    return dict(seconds=round(seconds,2),regenKJ=round(regen,1) if any(number(x.get("regen"),0,1500) for x in trace) else None,
                corners=[{k:round(v,2) for k,v in x.items()} for x in bins if x["samples"]])


def coaching(rows,apex,length):
    if not rows or rows[-1]["trace"][0].get("excluded"):
        return {}
    d=effects(rows[-1]["trace"],apex,length)
    if not d:
        return {}
    older=[effects(r["trace"],apex,length) for r in rows[-4:-1] if not r["trace"][0].get("excluded")]
    for c in d["corners"]:
        for key in ("abs","tc"):
            c[key+"Laps"]=int(c[key]>=.3)+sum(any(v["n"]==c["n"] and v[key]>=.3 for v in lap.get("corners",[])) for lap in older)
    return d
