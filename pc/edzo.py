"""RaceDesk 2.0 – local, evidence-based coaching. No API calls or setup changes."""
import json
import os
import palyak
import math
import threading
import time
from statistics import median

import atlasz
import lmu_line
import rc9
import taktika
import lmu_live
import coach


KNOWLEDGE = """
E) Pályaedzés
- A pályahatáron belüli, ismételhető köröket hasonlítsd össze. A leggyorsabb mért ív
  csak referencia. A minimumsebesség helye a geometriai kanyarcsúcs becslése.
- Kanyarsornál az utolsó kijárat és az utána jövő egyenes is számít. Egy gyorsabb
  bejáratért elveszhet a jó pozíció a következő kanyarban. Ne erőltesd a belső ívet.
- Fékezés és fordulás ugyanazt a tapadási tartalékot használja. A kormányzás és
  fékezés átfedéséből önmagában nem következik tapadáshiány vagy vezetési hiba.
- A késői teljes gáz oka lehet forgalom, eltérő ív, tapadás vagy vezetői döntés.
  Külön vizsgáld a fordulás kezdetét, a fék felengedését, az ívet és a kijáratot.
- Egyszerre egy kísérletet kérj. Hasonló körülmények között ellenőrizd az eredményt.
  A korreláció nem bizonyít okot. Egyetlen lassú körből ne diagnosztizálj setuphibát.
- A pulzusváltozás nem diagnózis. Ne következtess egészségi állapotra.
Források: Driver61 https://driver61.com/uni/different-corner-technique/
https://driver61.com/uni/grip/ és https://driver61.com/uni/corner-phases/
"""


def mode(name, phase):
    if phase == 8:
        return "review"
    return {"TESZTNAP": "practice", "SZABADEDZÉS": "practice", "IDŐMÉRŐ": "qualifying",
            "BEMELEGÍTÉS": "warmup", "VERSENY": "race"}.get(name, "monitor")


def med(xs, digits=2):
    vs = [x for x in xs if x is not None and math.isfinite(x)]
    return round(median(vs), digits) if vs else None


import boxfal
import muhely
import futam
compatible = boxfal.compatible


def valid(m, L, lap):
    return (not any(x.get("invalid") for x in m) and coach.teljes_kor(m, L) and m[0]["t"] <= 2 and abs(m[-1]["t"]-lap)<1.5
            and m[0]["d"] < 65 and m[-1]["d"] > L-65
            and all(0 <= b["d"]-a["d"] < 75 and b["t"] >= a["t"] for a,b in zip(m,m[1:])))


def style(m):
    # Per-sample shares, normalised steering reversals per minute.
    clean = [p for p in m if str(int(p["d"]//25)) not in m[0].get("excluded", {})]
    if len(clean)<30:
        return {}
    brake = [p for p in clean if p["brk"]>5]
    rev = 0
    last = direction = 0
    for p in clean:
        angle = p.get("str",0)
        if abs(angle-last)<.025:
            continue
        sign = 1 if angle>last else -1
        if sign == -direction and abs(angle)>.08:
            rev += 1
        last, direction = angle, sign
    pct = lambda n: round(100*n/len(clean),1)
    return dict(trail=round(100*sum(abs(p.get("str",0))>.12 for p in brake)/len(brake),1) if brake else None,
                overlap=pct(sum(p["thr"]>=10 and p["brk"]>=5 for p in clean)),
                full=pct(sum(p["thr"]>=95 for p in clean)),
                coast=pct(sum(p["thr"]<10 and p["brk"]<5 for p in clean)),
                peak=round(max(p["brk"] for p in clean),1),
                steering=round(rev*60/max(1,m[-1]["t"]*len(clean)/len(m)),1))


def joined(apex, L):
    # Only switch between laps on the long gaps between linked corners.
    if len(apex)<2:
        return []
    cuts = [((a+b)/2)%L for a,b in zip(apex,apex[1:]+[apex[0]+L]) if b-a>=320]
    cuts.sort()
    return list(zip(cuts,cuts[1:]+[cuts[0]+L])) if len(cuts)>1 else []


def segments(rows, apex, L):
    groups = []
    for a,b in joined(apex,L):
        candidates = []
        for r in rows:
            m=r["trace"]
            if coach.zavart(m,a,b,L):
                continue
            t=coach._ido(m,b,L)-coach._ido(m,a,L)+(r["ido"] if b>=L else 0)
            if t>0:
                candidates.append((t,r))
        if not candidates:
            return [], None
        dt,src=min(candidates,key=lambda x:x[0])
        groups.append(dict(start=round(a,1),end=round(b,1),lap=src["kor"],sid=src["szakasz_id"],
                           time=round(dt,4),count=len(candidates)))
    estimate=None
    if groups and len(rows)>=2 and all(g["count"]>=2 for g in groups):
        estimate=round(sum(g["time"] for g in groups),3)
    return groups,estimate


def sample(m,L):
    step=max(1,len(m)//750)
    return [[round(p["d"],1),round(p["x"],2),round(p["z"],2),round(p["spd"],1),
             round(p["brk"]),round(p["thr"]),round(p["t"],3)] for p in m[::step]
            if "x" in p and "z" in p]


def reason(e):
    if e["ido_kul"]<.08 or e.get("linkedDelta", .08)<.08:
        return None
    if (e.get("gaz_kul_m") or 0)>8 and e["kijarat_kul"]<-3:
        return "exit"
    if abs(e.get("vonal_m") or 0)>1 and e["kijarat_kul"]<-2:
        return "line"
    if -55 < (e.get("fekpont_kul_m") or 0)<-6:
        return "brake"
    if coach.extra_coast(e):
        return "coast"
    if e["min_seb_kul"]<-4:
        return "speed"


TIPS = {
    "exit": ("Figyeld a kormány visszanyitását a kigyorsításnál.", "Check how you unwind the steering on exit."),
    "line": ("Hasonlítsd össze az ívedet a gyorsabb kijárattal.", "Compare your line with the faster exit."),
    "brake": ("Próbáld megismételni a referencia fékpontját.", "Try matching the reference braking point."),
    "coast": ("Figyeld a fék és a gáz közötti szünetet.", "Check the pause between braking and throttle."),
    "speed": ("Figyeld a fék felengedését a befordulásnál.", "Check brake release at turn-in.")
}


def focus_for(comparisons, history, require=2):
    scores=[]
    for e in comparisons[-1] if comparisons else []:
        code=reason(e)
        if not code:
            continue
        n=e["kanyar"]
        matched=[x for lap in comparisons[-5:] for x in lap if x["kanyar"]==n and reason(x)==code]
        if len(matched)<require:
            continue
        hu,en=TIPS[code]
        if code=="line" and e.get("vonal_m") is not None:
            v=e["vonal_m"]
            matched=[x for x in matched if (x.get("vonal_m") or 0)*v>0]
            if len(matched)<require:
                continue
            metres=round(abs(med([x["vonal_m"] for x in matched],2)),1)
            direction="beljebb" if v>0 else "kijjebb"
            hu=f"A csúcspontnál {metres:.1f} méterrel {direction} mész a referenciánál.".replace(".",",",1)
            en=f"At the apex you are {metres:.1f} metres {'inside' if v>0 else 'outside'} the reference."
        key=str(round(e["apex_m"]/50))+"-"+code
        past=history.get(key, {})
        loss=med([x["ido_kul"] for x in matched],3)
        score=loss*len(matched)*(1+past.get("better",0))/(1+past.get("trials",0))
        scores.append((score,dict(key=key,corner=n,code=code,loss=loss,count=len(matched),
                                  hu=hu,en=en,trials=past.get("trials",0),
                                  better=past.get("better",0),time=e["most"]["ido"],apex=e["apex_m"])))
    return max(scores,key=lambda x:x[0])[1] if scores else None


def profile(rows):
    clean=[r for r in rows if not r["trace"][0].get("excluded")]
    times=[r["ido"] for r in clean]
    values=[style(r["trace"]) for r in clean[-5:]]
    p={k:med([v.get(k) for v in values],1) for k in ("trail","peak","full","overlap","coast","steering")}
    p.update(clean=len(clean),n=len(rows),times=[round(x,3) for x in times],best=min(times,default=None))
    if len(times)>=3:
        p["spread"]=med([abs(x-median(times)) for x in times],3)
    if len(times)>=6:
        p["trend"]=round(median(times[-3:])-median(times[-6:-3]),3)
    recent=[r for r in clean if r["szakasz_id"]==rows[-1]["szakasz_id"]][-6:]
    if len(recent)==6 and all(b["kor"]==a["kor"]+1 for a,b in zip(recent,recent[1:])):
        change=median(r["ido"] for r in recent[3:])-median(r["ido"] for r in recent[:3])
        corrections=[style(r["trace"]).get("steering",0) for r in recent]
        p["reviewBreak"]=change>max(.7,median(times)*.01) and median(corrections[3:])>median(corrections[:3])*1.25+3
        if all((r.get("pulzus") or 0)>0 for r in recent):
            p["pulseDelta"]=round(median(r["pulzus"] for r in recent[3:])-median(r["pulzus"] for r in recent[:3]))
    return p


def setup_test(rows):
    return rc9.setup(rows)


def phase_metrics(trace,start,end):
    """Distance window around a measured minimum. Require continuous clean coverage."""
    pts=[p for p in trace if start<=p["d"]<end]
    if len(pts)<5 or pts[-1]["d"]-pts[0]["d"]<.75*(end-start):
        return None
    blocked=trace[0].get("excluded",{})
    if any(p.get("invalid") or str(int(p["d"]//25)) in blocked for p in pts):
        return None
    pairs=list(zip(pts,pts[1:]))
    if any(not 0<b["t"]-a["t"]<=.25 or not 0<=b["d"]-a["d"]<18 for a,b in pairs):
        return None
    def duration(test):
        return round(sum(b["t"]-a["t"] for a,b in pairs if test(a)),3)
    # A track heading is not chassis yaw. It only measures how tightly the path bends.
    path=[pts[0]]
    for p in pts[1:]:
        if p["d"]-path[-1]["d"]>=8:
            path.append(p)
    angles=[math.atan2(b["z"]-a["z"],b["x"]-a["x"]) for a,b in zip(path,path[1:])
            if all(p.get(k) is not None for p in (a,b) for k in ("x","z"))]
    turn=sum(abs((b-a+math.pi)%(2*math.pi)-math.pi) for a,b in zip(angles,angles[1:]))
    return dict(speed=round(median(p["spd"] for p in pts),1),
                steering=round(median(abs(p.get("str",0)) for p in pts),3),
                turn=round(turn,3) if len(angles)>=3 else None,
                tc=duration(lambda p:p.get("tcOn")) if all(p.get("tcOn") is not None for p in pts) else None,
                abs=duration(lambda p:p.get("absOn")) if all(p.get("absOn") is not None for p in pts) else None,
                power=duration(lambda p:p["thr"]>=45 and abs(p.get("str",0))>.25),
                seconds=round(pts[-1]["t"]-pts[0]["t"],3))


def phase_hint(m,r):
    if not m or not r:
        return None
    if m["turn"] and r["turn"] and r["turn"]>.15 and abs(m["speed"]-r["speed"])<=5:
        if m["steering"]>r["steering"]+.08 and m["turn"]<r["turn"]*.8:
            return "front"
        if m["steering"]+.08<r["steering"] and m["turn"]>r["turn"]*1.25:
            return "rotation"
    if m["tc"] is not None and r["tc"] is not None and m["tc"]-r["tc"]>=.3 and m["power"]>=.15:
        return "traction"
    return None


def phase_analysis(rows,ref,corners,memory):
    patterns=[]
    for c in corners:
        d=c["apex"]
        c["phases"]=[]
        for phase,a,b in (("entry",-100,-30),("mid",-30,30),("exit",30,130)):
            values=[phase_metrics(row["trace"],d+a,d+b) for row in rows[-5:]]
            r=phase_metrics(ref["trace"],d+a,d+b)
            m=values[-1]
            hint=phase_hint(m,r)
            count=sum(phase_hint(x,r)==hint for x in values) if hint else 0
            c["phases"].append(dict(phase=phase,lap=m,ref=r,hint=hint,count=count))
            if hint:
                key=f"phase-{round(d/50)}-{phase}-{hint}"
                past=memory.get(key,{})
                patterns.append(dict(key=key,corner=c["n"],apex=d,phase=phase,hint=hint,count=count,
                                     seen=past.get("seen",0),trials=past.get("trials",0),better=past.get("better",0)))
    return sorted(patterns,key=lambda x:(x["count"],x["seen"]),reverse=True)


def analyse(rows,L,memory):
    if not rows:
        return {"n":0},{}
    current=rows[-1]
    pool=[r for r in rows if compatible(r,current)]
    comparable = [r for r in pool if r.get("setup_id")==current.get("setup_id")]
    clean=[r for r in comparable if not r["trace"][0].get("excluded")]
    ref=min([r for r in clean if r is not current] or [current],key=lambda r:r["ido"])
    m=ref["trace"]
    apex=coach.kanyarok(m,L)
    groups,theory=segments(comparable,apex,L)
    trial=boxfal.setup_trial(rows)
    data=dict(n=len(pool),profile=profile(pool),sameSetupBest=min((r["ido"] for r in clean),default=None),setup=trial if trial and trial["choice"]!="wait" else None,trial=trial,theory=theory,
              ref=ref["ido"],lap=current["kor"],time=current["ido"],refLap=ref["kor"],
              sid=current["szakasz_id"],refSid=ref["szakasz_id"],date=current["datum"],
              excluded=sorted({v for vs in current["trace"][0].get("excluded",{}).values() for v in vs}))
    if theory is not None and (not clean or theory>data["sameSetupBest"]+.002):
        data["theory"]=None
    comparisons=[coach.kor_elemzes(r["trace"],m,L) if r is not ref else [] for r in comparable[-5:]]
    last=comparisons[-1]
    data["comparable"] = len(comparable)
    data["selfReference"] = current is ref
    data["focus"]=focus_for(comparisons,memory,1 if current["szakasz"]=="IDŐMÉRŐ" else 2)
    data["drills"]=boxfal.exercises(comparisons,memory,reason,TIPS) if current is not ref else []
    data["form"]=boxfal.progress(rows)
    corners=[]
    for i,ap in enumerate(apex,1):
        e=next((x for x in last if x["kanyar"]==i),None)
        item=dict(n=i,apex=round(ap),valid=bool(e))
        brakes=[x["fekpont_kul_m"] for seq in comparisons for x in seq
                if x["kanyar"]==i and x.get("fekpont_kul_m") is not None and abs(x["fekpont_kul_m"])<=75]
        if len(brakes)>=2:
            item["brakeRange"]=round(max(brakes+[0])-min(brakes+[0]),1)
        if e:
            item.update(pedal=e["most"].get("pedal_s"),refPedal=e["ref"].get("pedal_s"),
                        linkedDelta=e.get("linkedDelta"),delta=e["ido_kul"],line=e["vonal_m"],exit=e["kijarat_kul"],
                        brake=e["fekpont_kul_m"],gas=e["gaz_kul_m"],speed=e["min_seb_kul"],
                        start=e["ref"]["fekpont"],power=e["ref"]["gaz_teljes"])
        corners.append(item)
    data["patterns"]=phase_analysis(comparable,ref,corners,memory) if current is not ref else []
    if current is ref:
        data["focus"]=None
        for c in corners:
            c["phases"]=[]
    braking=[x for x in corners if x.get("brakeRange",0)>=10]
    if braking and not data["focus"]:
        spread=max(braking,key=lambda c:c["brakeRange"])
        data["exercise"]=dict(corner=spread["n"],spread=spread["brakeRange"],
                              goal=round(.8*spread["brakeRange"],1))
    data["effects"]=lmu_live.coaching(comparable,apex,L)
    data["gains"]=sorted((x for x in corners if x.get("delta",0)<-.05),key=lambda x:x["delta"])[:3]
    data["losses"]=sorted((x for x in corners if x.get("delta",0)>.05),key=lambda x:-x["delta"])[:3]
    data["brakeSpread"]=med([abs(x["brake"]) for x in corners if x.get("brake") is not None and abs(x["brake"])<80],1)
    options=[dict(id=str(x["szakasz_id"])+"-"+str(x["kor"]),date=x["datum"],lap=x["kor"],time=x["ido"]) for x in reversed(rows)]
    # Disjoint measured polylines. Never interpolate a join between different laps.
    ideal=[]
    if data["theory"] is not None:
        for g in groups:
            src=next(r for r in pool if (r["szakasz_id"],r["kor"])==(g["sid"],g["lap"]))
            pts=sample(src["trace"],L)
            for offset in (0,L):
                section=[p[:3] for p in pts if g["start"]<=p[0]+offset<g["end"]]
                if len(section)>1:
                    ideal.append(section)
    personal=rc9.line_and_loss(comparable,corners,L)
    # line_and_loss checks both traces over each segment. It can supply clean
    # local evidence even if there is no completely clean full-lap reference.
    data["observations"]=boxfal.loss_review(corners)
    bends=atlasz.bends(m,L)
    for bend in bends:
        a,b=bend["start"],bend["end"]
        if current is ref or coach.zavart(m,a,b,L) or coach.zavart(current["trace"],a,b,L):
            continue
        def duration(trace):
            return coach._ido(trace,b,L)-coach._ido(trace,a,L)
        delta=duration(current["trace"])-duration(m)
        if abs(delta)<3:
            bend["delta"]=round(delta,3)
    return data,dict(length=L,personal=personal,bends=bends,edges=atlasz.coverage(rows,L),ideal=ideal,options=options,refTime=ref["ido"],current=sample(current["trace"],L),ref=sample(m,L),
                     corners=corners,groups=groups,revision=str(current["szakasz_id"])+"-"+str(current["kor"]))


def traffic(st,car,pace,box):
    L=st.get("trackLen") or 0
    if not L or not pace or pace<=0 or car.get("inPit") or car.get("total") is None:
        return {}
    others=[x for x in st["cars"] if not x.get("me") and not x.get("inPit") and x.get("total") is not None]
    result={}
    for side,sign in (("ahead",1),("behind",-1)):
        pool=[x for x in others if x.get("cls")==car.get("cls") and (x["total"]-car["total"])*sign>0]
        if not pool:
            continue
        x=min(pool,key=lambda x:abs(x["total"]-car["total"]))
        gap=abs(x["total"]-car["total"])*pace/L
        delta=(x["last"]-pace)*sign if .85*pace<(x.get("last") or 0)<1.15*pace else None
        sectors=[(i,round((x["ls"+str(i)]-car["ls"+str(i)])*sign,2)) for i in range(1,4)
                 if (x.get("ls"+str(i)) or 0)>0 and (car.get("ls"+str(i)) or 0)>0]
        best=max(sectors,key=lambda z:z[1],default=None)
        result[side]=dict(samples=x.get("paceSamples",0),num=x.get("num") or "?",gap=round(gap,2),gain=round(delta,2) if delta is not None else None,
                          catch=round(gap/delta,1) if delta and delta>.05 and gap/delta<=30 else None,
                          sector=best[0] if best and best[1]>.05 else None)
    approaching=[]
    for x in others:
        lap=x.get("last") or 0
        if x.get("cls") and car.get("cls") and x["cls"]!=car["cls"] and .55*pace<lap<pace-.5:
            eta=((car["total"]-x["total"])%L)/L/(1/lap-1/pace)
            if 0<eta<=pace:
                approaching.append((eta,x))
    if approaching:
        eta,x=min(approaching,key=lambda pair:pair[0])
        result["traffic"]=dict(num=x.get("num"),cls=x["cls"],seconds=round(eta,1))
    if box and box.get("target") and (st.get("pitLoss") or 0)>0 and others:
        # Project each opponent to our estimated exit time at constant lap pace.
        choices=[]
        for lap in sorted(set([box["target"],max(box["start"],box["target"]-1),min(box["end"],box["target"]+1)])):
            dt=(lap-box["now"]+1-(car.get("lapDist") or 0)/L)*pace+st["pitLoss"]+(box.get("service") or 0)
            gaps=[]
            for x in others:
                if .65*pace<(x.get("last") or 0)<1.4*pace:
                    d=(x["total"]/L+dt/x["last"])%1
                    gaps.append(min(d,1-d)*pace)
            if gaps:
                choices.append(dict(lap=lap,space=round(min(gaps),1),cars=len(gaps)))
        result["windows"]=choices
    return result


class Diagnostics:
    def __init__(self):
        self.lock=threading.Lock()
        self.events={}
        self.bad=0
        self.mismatch=0
        self.since=None

    def flags(self,expected,actual,now):
        if set(expected)==set(actual):
            self.since=None
        elif self.since is None:
            self.since=now
        elif now-self.since>=1:
            self.mismatch+=1
            self.since=math.inf

    def event(self,m,status,ms):
        if m["kind"] in ("pilot","log"):
            return
        with self.lock:
            if status=="created":
                self.events[m["id"]]=dict(kind=m["kind"],code=m.get("code"),time=m["t"],status=status)
                if len(self.events)>1000:
                    self.events.pop(next(iter(self.events)))
            x=self.events.get(m["id"])
            if not x:
                return
            x["status"]=status
            if status=="ready":
                x["ready"]=ms
            if status=="requested":
                x["requested"]=ms
            if status=="playing":
                x.setdefault("start",ms)

    def report(self):
        with self.lock:
            events=[x.copy() for x in self.events.values()]
        flags=[x for x in events if x["kind"] in ("flag","critical","blue")]
        failed=("expired","unavailable","error","timeout","interrupted")
        waits=sorted(x["start"] for x in flags if "start" in x)
        return dict(priorityP95=waits[math.ceil(.95*len(waits))-1] if waits else None,
                    prioritySamples=len(waits),requested=sum("requested" in x for x in events),
                    total=len(events),played=sum("start" in x for x in events),
                    ready=med([x.get("ready") for x in events],0),
                    delay=med([x.get("start") for x in events],0),
                    slow=sum(x.get("start",0)>1000 for x in flags),
                    missed=sum(x["status"] in failed and "start" not in x for x in flags),
                    errors=sum(x["status"] in ("unavailable","timeout","error") for x in events),
                    expired=sum(x["status"]=="expired" for x in events),
                    muted=sum(x["status"]=="muted" for x in events),
                    stale=sum(x["status"] in ("superseded","obsolete","duplicate") for x in events),
                    unconfirmed=sum(x["status"] in ("created","ready") and time.time()-x["time"]>20 for x in events),
                    telemetry=self.bad,mismatch=self.mismatch)


def local_review(laps,report,identity,lang):
    hu=lang=="hu"
    timed=[x for x in laps if x.get("ido_s") and not x.get("box")]
    clean=[x for x in timed if not x.get("excluded")]
    lines=[(identity.get("model") or identity.get("maker") or "")+
           ((" · fix beállítás" if hu else " · fixed setup") if identity.get("fixed") else "")]
    lines.append((f"{len(timed)} mért kör, ebből {len(clean)} zavaró jelzés nélkül." if hu else
                  f"{len(timed)} timed laps, {len(clean)} without flagged interference."))
    if timed:
        best=min(timed,key=lambda x:x["ido_s"])
        lines.append(("Legjobb" if hu else "Best")+f' · #{best.get("kor","–")} · {best["ido_s"]//60:.0f}:{best["ido_s"]%60:06.3f}')
        if report.get("gap") is not None:
            lines.append(("Eltérés a kategória legjobbjától" if hu else "Gap to class best")+f' {report["gap"]:+.3f} s')
    if len(clean)>=2:
        spread=max(x["ido_s"] for x in clean)-min(x["ido_s"] for x in clean)
        lines.append(("Szűrt köridők tartománya" if hu else "Filtered lap spread")+f" {spread:.3f} s")
    else:
        lines.append("További tiszta körök szükségesek az összevetéshez." if hu else "More clean laps needed for comparison.")
    return "\n".join(filter(None,lines))


class Garage:
    """One visit per driven stint. Stopping in pit lane alone never ends a stint."""
    def __init__(self):
        self.inside=False
        self.since=None
        self.armed=False
        self.laps=[]
        self.report=None
        self.pending=False

    def update(self,signals,car,speed,now):
        if signals is None:
            self.since=None
            return
        realtime,stall=signals
        if realtime or not car.get("inPit"):
            self.since=None
            self.inside=False
            self.pending=False
            if realtime and not car.get("inPit") and speed>10:
                self.armed=True
            return
        if not stall or speed>2:
            self.since=None
            return
        if self.since is None:
            self.since=now
        if not self.inside and now-self.since>=.75:
            self.inside=True
            self.pending=self.armed
            self.armed=False

    def finish(self,cars,own):
        times=[x["ido_s"] for x in self.laps if x.get("ido_s") and not x.get("box")]
        field=[c["best"] for c in cars if c.get("cls")==own.get("cls") and (c.get("best") or 0)>0]
        self.report=dict(valid=len(times),best=min(times,default=None),leader=min(field,default=None),
                         gap=round(min(times)-min(field),3) if times and field else None)
        self.pending=False
        self.laps=[]
        return self.report


class Trainer:
    def __init__(self,archive,sid,st):
        self.archive,self.sid=archive,sid
        self.track,self.car=st["session"].get("track"),st["me"].get("carName")
        self.game=st.get("game") or "lmu"
        self.names=None
        self.venue=atlasz.identify(self.track) if self.game=="lmu" else {}
        self.turns=[]
        self.pit_marks={}
        self.sectors=[]
        self.was_pit=None
        self.key="coach2:"+json.dumps([self.track,self.car],ensure_ascii=False)
        self.L=st.get("trackLen") or 0
        self.layout=atlasz.identity(self.game,self.track,self.L)
        self.old_key=self.key
        self.key="coach3:"+self.layout+":"+str(self.car)
        self.diag=Diagnostics()
        self.details,self.map={"n":0},{}
        self.cache=[]
        self.summary={}
        self.mode="monitor"
        self.last=0
        self.weather=[]
        self.grid=futam.Grid()
        self.training={}
        self.feedback=None
        self.fixed=bool((st["me"].get("identity") or {}).get("fixed"))
        self.memory={}
        self.record={}
        self.pending=None
        self.position=None
        self.notified=None
        self.lock=threading.Lock()
        self.work=threading.Lock()
        self.stopped=False
        self.trail=[]
        self.battle=0
        self.status="loading"
        self.error=""
        self.previous={}
        self.lastSave=0

    def request(self,lap=None):
        threading.Thread(target=self.refresh,args=(lap,),daemon=True).start()

    def rows(self):
        if not self.track or not self.car or self.L<=0:
            return []
        a=self.archive
        with a.lock:
            records=a.db.execute("""SELECT k.szakasz_id,k.kor,k.ido,k.palya_hom,k.nedves,k.eso,k.uzemanyag,
                     k.setup_id,k.pulzus,k.gumi,s.szakasz,s.datum FROM korok k JOIN szakaszok s ON s.id=k.szakasz_id
                     WHERE s.palya=? AND s.auto=? AND k.ervenyes=1 AND k.box=0 AND k.ido>0
                     ORDER BY s.kezd DESC,k.kor DESC LIMIT 512""",(self.track,self.car)).fetchall()
        rows=[]
        history=[]
        for row in records:
            r=dict(row)
            tyres=json.loads(r.pop("gumi") or "{}") or {}
            if not isinstance(tyres,dict):
                tyres={}
            if tyres.get("game") and tyres["game"]!=self.game:
                continue
            if tyres.get("length") and abs(tyres["length"]-self.L)>1:
                continue
            history.append(r)
            if len(rows)>=24:
                continue
            r["compound"]=tuple(x for x in tyres.get("compound") or [] if x)
            r["wear"]=med([x for x in tyres.get("kopas") or [] if isinstance(x,(int,float))])
            m=a.nyom_olvas(r["szakasz_id"],r["kor"])
            if m and valid(m,self.L,r["ido"]):
                rows.append(dict(r,trace=m))
        self.progress=rc9.history(history)
        return rows[::-1]

    def outcome(self,rows):
        # Only evaluate a tip whose audio actually finished on the previous lap.
        cur=rows[-1]
        with self.lock:
            task=self.pending
            if not task or cur["kor"]<=task["lap"] or cur["szakasz_id"]!=self.sid:
                return None
            self.pending=None
        last=next((x for x in rows if x["kor"]==task["lap"] and x["szakasz_id"]==self.sid),None)
        if (cur["kor"]!=task["lap"]+1 or not last or not compatible(last,cur)
                or last.get("setup_id")!=cur.get("setup_id")
                or any(r["trace"][0].get("excluded") for r in (last,cur))):
            return None
        check=coach.kor_elemzes(cur["trace"],last["trace"],self.L)
        corner=min(check,key=lambda x:abs(x["apex_m"]-task["apex"]),default=None)
        if not corner or abs(corner["apex_m"]-task["apex"])>60:
            return None
        gain=round(-corner.get("linkedDelta",corner["ido_kul"]),3)
        score=self.memory.setdefault(task["key"],dict(trials=0,better=0))
        score["trials"]+=1
        score["better"]+=int(gain>.05)
        score["lastGain"]=gain
        return dict(gain=gain,corner=task["corner"],code=task["code"])

    def remember_patterns(self,data):
        identity=[self.sid,data["lap"]]
        for x in data.get("patterns",[])+data.get("drills",[]):
            rec=self.memory.setdefault(x["key"],dict(trials=0,better=0))
            if rec.get("last")!=identity:
                rec["last"]=identity
                rec["seen"]=rec.get("seen",0)+1
            x["seen"]=rec["seen"]

    def refresh(self,lap=None):
        with self.work:
            if self.stopped:
                return
            try:
                if self.status=="loading":
                    with self.archive.lock:
                        row=self.archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",(self.key,)).fetchone()
                        if not row and self.game=="lmu":
                            row=self.archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",(self.old_key,)).fetchone()
                        stored=self.archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",("turns3:"+self.layout,)).fetchone()
                        if stored:
                            self.turns=json.loads(stored[0])
                        marks=self.archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",("marks3:"+self.layout,)).fetchone()
                        if marks:
                            saved_marks=json.loads(marks[0])
                            self.pit_marks={**saved_marks.get("pit",{}),**self.pit_marks}
                            self.sectors=self.sectors or saved_marks.get("sectors",[])
                    if not self.turns and self.game=="lmu" and hasattr(self.archive,"mappa"):
                        self.turns=atlasz.local_pack(os.path.dirname(self.archive.mappa),self.track,self.L)
                    if row:
                        saved=json.loads(row[0])
                        self.training=saved.get("training",{})
                        self.memory=saved.get("scores",{})
                        self.record=saved.get("record",{})
                        self.previous=saved.get("report",{})
                rows=self.rows()
                result=self.outcome(rows) if lap and rows else None
                data,track=analyse(rows,self.L,self.memory)
                if track:
                    lmu_line.attach(track,self.venue)
                    persisted=atlasz.store_edges(self.archive,self.layout,rows,self.L)
                    if persisted.get("observed"):
                        track["edges"]=persisted
                    self.label(track,rows,data)
                if rows and data.get("sid")==self.sid:
                    self.training=muhely.advance(rows,track.get("corners",[]),self.L,self.training)
                    data["training"]=muhely.training_view(self.training)
                    if self.feedback and self.feedback.get("setup")!=rows[-1].get("setup_id"):
                        self.feedback=None
                    muhely.controlled_test(data,self.archive,self.fixed)
                    muhely.crosscheck(data.get("trial"),rows)
                    data["diagnosis"]=muhely.diagnosis(data,self.fixed,self.feedback)
                if lap and data.get("sid")==self.sid:
                    self.remember_patterns(data)
                self.record=boxfal.driving_record(rows,self.sid,self.record)
                data["baseline"]=boxfal.baseline(self.record,self.sid)
                data["progress"]=getattr(self,"progress",[])
                data["result"]=result
                data["trials"]=sum(x["trials"] for x in self.memory.values())
                data["better"]=sum(x["better"] for x in self.memory.values())
                data["historical"]=data.get("sid")!=self.sid
                if self.stopped:
                    return
                self.cache=rows
                if not track and self.game=="lmu":
                    track=lmu_line.preview(self.venue,self.L)
                    if track:
                        bends=atlasz.bends([dict(d=p[0],x=p[1],z=p[2]) for p in track["aiLine"]],self.L)
                        track["guideTurns"]=[dict(marker=b["marker"]) for b in bends]
                        if track["aiLayout"]=="WatkinsGlen":
                            track["guideTurns"]=[dict(marker=round(c["poz"]*self.L),name=c["nev"])
                                                 for c in palyak.PALYAK["watkins"]["kanyarok"] if "poz" in c]
                self.details,self.map=data,track
                self.status="ready"
                self.error=""
                if lap and rows and rows[-1]["szakasz_id"]==self.sid:
                    self.save()
            except Exception as exc:
                self.error=type(exc).__name__
                self.status="error"

    def label(self,track,rows,data):
        ref=next((x for x in rows if x["szakasz_id"]==data.get("refSid") and x["kor"]==data.get("refLap")),None)
        if not ref:
            return
        turns=track.get("corners",[])
        names={}
        if self.names:
            measured=coach.kanyar_lista(ref["trace"],self.L)
            for x in measured:
                x["poz"]=x["apex_m"]/self.L
            if len(measured)==len(turns):
                names=self.names.nevek(self.track,[x["apex"] for x in turns],measured,self.L)
        for x in turns:
            matches=[t for t in self.turns if atlasz.contains(t,x["apex"])]
            x["name"]=names.get(x["n"]) or (matches[0]["name"] if len(matches)==1 else "")
            if data.get("exercise") and data["exercise"]["corner"]==x["n"]:
                data["exercise"]["name"]=x["name"]
            if data.get("focus") and data["focus"]["corner"]==x["n"]:
                data["focus"]["name"]=x["name"]

    def import_turns(self,data):
        turns=atlasz.match_turns(data,self.track,self.L) if self.game=="lmu" else []
        if not turns or not self.archive or self.stopped:
            return False
        with self.archive.lock:
            self.archive.db.execute("INSERT OR REPLACE INTO meta(kulcs,ertek) VALUES (?,?)",
                                    ("turns3:"+self.layout,json.dumps(turns)))
            self.archive.db.commit()
        self.turns=turns
        self.request()
        return True

    def select(self,key):
        if not key or key==self.map.get("revision"):
            return self.map
        rows=self.cache
        r=next((x for x in rows if str(x["szakasz_id"])+"-"+str(x["kor"])==key),None)
        if not r:
            return self.map
        data,track=analyse(rows[:rows.index(r)+1],self.L,{})
        lmu_line.attach(track,self.venue)
        self.label(track,rows,data)
        track["edges"]=self.map.get("edges",track.get("edges",{}))
        track["options"]=self.map.get("options",[])
        return track

    def save(self):
        d=self.details
        report=dict(track=self.track,car=self.car,session=self.sid,date=time.strftime("%Y-%m-%d %H:%M"),
                    diagnostics=self.diag.report(),mode=self.mode)
        if d.get("sid")==self.sid:
            report.update({k:d.get(k) for k in ("time","profile","losses","gains","focus","exercise","theory","result","drills","form","trial")})
        with self.archive.lock:
            if self.stopped or self.status!="ready":
                return
            self.archive.db.execute("INSERT OR REPLACE INTO meta(kulcs,ertek) VALUES (?,?)",
                (self.key,json.dumps(dict(scores=self.memory,record=self.record,report=report,training=self.training),allow_nan=False)))
            self.archive.db.execute("INSERT OR REPLACE INTO meta(kulcs,ertek) VALUES (?,?)",
                ("marks3:"+self.layout,json.dumps(dict(pit=self.pit_marks,sectors=self.sectors))))
            self.archive.db.commit()
        self.lastSave=time.monotonic()

    def event(self,m,status,ms):
        self.diag.event(m,status,ms)
        if status=="created" and m.get("code") in ("sp_left","sp_right","sp_three"):
            self.battle=time.monotonic()+5
        if status=="ended" and m.get("lesson") and m["lesson"].get("sid")==self.sid:
            with self.lock:
                lesson=m["lesson"]
                if self.position:
                    lap,d=self.position
                    if lap!=lesson["lap"]+1 or d is None or d>=lesson["apex"]:
                        return
                self.pending=lesson

    def update(self,st,car,phase,plan):
        now=time.monotonic()
        old=self.mode
        self.mode="review" if st.get("garageMenu") else mode(st["session"].get("name"),phase)
        if old=="review" and self.mode!="review":
            self.reviewSaved=False
        d=car.get("lapDist")
        self.position=(st["me"].get("lap"),d)
        if self.was_pit is not None and self.was_pit!=bool(car.get("inPit")) and d is not None and 0<=d<self.L and (st["me"].get("speed") or 0)>5:
            self.pit_marks["in" if car.get("inPit") else "out"]=round(d)
        self.was_pit=bool(car.get("inPit"))
        if len(st.get("sectors") or [])==2 and 0<st["sectors"][0]<st["sectors"][1]<self.L:
            self.sectors=list(st["sectors"])
        if phase!=5 or car.get("inPit") or any(car.get(k) is None for k in ("x","z","lapDist")):
            self.trail=[]
        else:
            if self.trail and (d<self.trail[-1][0]-2 or d-self.trail[-1][0]>80):
                self.trail=[]
            if not self.trail or d-self.trail[-1][0]>=2:
                self.trail=(self.trail+[[round(d,1),round(car["x"],2),round(car["z"],2)]])[-60:]
        if old==self.mode and now-self.last<1:
            return
        self.last=now
        me=st["me"]
        if not self.L or me.get("speed") is None or not 0<=me["speed"]<=600:
            self.diag.bad+=1
        if not self.L and st.get("trackLen"):
            self.L=st["trackLen"]
            self.layout=atlasz.identity(self.game,self.track,self.L)
            self.key="coach3:"+self.layout+":"+str(self.car)
            self.status="loading"
            self.request()
        wet=st["session"].get("wetAvg")
        if st.get("paused"):
            self.weather=[]
            wet=None
        if wet is not None and 0<=wet<=1:
            self.weather=[p for p in self.weather if now-p[0]<60]+[(now,wet)]
        conditions=boxfal.weather(self.weather) if wet is not None and 0<=wet<=1 else {}
        trend=conditions.get("rate")
        pace=(plan.get("pace") or {}).get("pace") or me.get("lastLap") or me.get("best")
        # A lap is counted once, even when scoring repeats it for a minute.
        green=phase==5 and not st.get("paused") and st["session"].get("flag")=="GREEN"
        field=self.grid.update(st.get("cars",[]),green)
        tactical=traffic(dict(st,cars=field),car,pace,plan.get("box") if self.mode=="race" else None) if phase==5 else {}
        temps=[x.get("carcass") for x in me.get("tyres",[]) if (x.get("carcass") or 0)>0]
        alternatives=taktika.scenarios(st,plan,tactical,trend) if self.mode=="race" else {}
        me=st.get("me") or {}
        service=lmu_live.service(st.get("pitRaw"),me,plan.get("box"))
        race=boxfal.strategy(st,car,pace,plan.get("box"),field,tactical,alternatives,conditions) if self.mode=="race" and phase==5 and (plan.get("pace") or {}).get("n",0)>=3 else {}
        if (st.get("paused") or self.mode!="race" or phase!=5
                or (st.get("session") or {}).get("flag") in ("FCY","SC","RED")):
            race={}
            alternatives.pop("preferred",None)
        if not green:
            race={}
            tactical={}
        if race and not alternatives.get("limits") and conditions.get("direction")=="steady":
            race["duel"]=boxfal.pit_duel(tactical.get("ahead"),plan.get("drift"),plan.get("age",0),
                                          plan.get("box") or {},me.get("lap") or 0)
        identity=me.get("identity") or {}
        self.fixed=bool(identity.get("fixed"))
        outlook=futam.forecast(st,car,field,plan,conditions,green) if self.mode=="race" else {}
        if outlook and outlook["reason"]!="plan":
            alternatives.pop("preferred",None)
        elif outlook.get("pick"):
            alternatives["preferred"]=outlook["pick"][0]
        decision=boxfal.instructions(self.mode,self.details,identity,race,conditions,tactical,plan.get("box") or {})
        brief=boxfal.brief(decision,self.details,self.turn_title)
        if self.mode=="race":
            brief=futam.radio(outlook,brief)
            if outlook.get("reason")=="plan" and brief["code"]=="race":
                lap=outlook["pick"][0]
                brief=dict(code="race",hu=f"A becsült kiállás a {lap}. kör végén.",en=f"Projected pit stop at the end of lap {lap}.")
            if not green:
                brief=dict(code="hold",hu="A taktikai becslés szünetel.",en="Race projection paused.")
        if self.mode in ("practice","review") and not self.details.get("historical"):
            block=(self.details.get("training") or {}).get("block")
            closest=min(self.map.get("corners",[]),key=lambda c:abs(c["apex"]-block["apex"]),default=None) if block else None
            if closest and abs(closest["apex"]-block["apex"])<=60:
                brief=muhely.objective(self.details,brief,lambda n:self.turn_title(closest["n"]))
        if st.get("paused") and self.mode!="review":
            brief=dict(code="paused",hu="Nincs friss minta.",en="Waiting for live data.")
        self.summary=dict(brief=brief,outlook=outlook,projection=race,weather=conditions,identity=me.get("identity"),setupNames=st.get("setupNames"),systems=me.get("systems"),health=st.get("diagnostics"),service=service,length=self.L,alternatives=alternatives,requiredStops=st.get("requiredStops"),plan={k:plan.get(k) for k in ("setup","box","tyres","issues")},mode=self.mode,state=self.status,error=self.error,track=self.track,car=self.car,
            venue=self.venue,sectors=self.sectors,turns=self.turns,pitMarks=self.pit_marks,session=self.sid,trail=self.trail,diagnostics=self.diag.report(),tactical=tactical,wetTrend=trend,
            cold=min(temps) if temps else None,fuel=me.get("fuel"),data=self.details,
            previous=self.previous,revision=self.map.get("revision"))
        if self.mode=="review" and self.status=="ready" and not getattr(self,"reviewSaved",False):
            self.save()
            self.reviewSaved=True

    def turn_title(self,n):
        name=next((c.get("name") for c in self.map.get("corners",[]) if c["n"]==n),None)
        if name and name.startswith("T") and name[1:].isdigit():
            number=name[1:]
            return ("Tizenegyes kanyar" if number=="11" else f"{number}. kanyar",f"Turn {number}")
        return name or f"{n}. szakasz",name or f"Segment {n}"

    def advice(self,lap):
        d=self.details
        if self.mode not in ("practice","qualifying") or d.get("sid")!=self.sid or d.get("lap")!=lap-1:
            return None
        if self.notified==lap or time.monotonic()<self.battle:
            return None
        if self.mode=="practice":
            b=(getattr(self,"summary",{}) or {}).get("brief") or {}
            if b.get("code") in ("reset","repeat"):
                return None
            if b.get("code") in ("gain","loss","retry"):
                return b["hu"],b["en"],None
            exercise=(d.get("training") or {}).get("block")
            if exercise and b.get("code")=="training":
                c=min(self.map.get("corners",[]),key=lambda x:abs(x["apex"]-exercise["apex"]),default=None)
                if not c or abs(c["apex"]-exercise["apex"])>60:
                    return None
                if self.position and (self.position[1] or 0)+250>=exercise["apex"]:
                    return None
                return b["hu"],b["en"],dict(key="block-"+exercise["key"],lap=d["lap"],sid=self.sid,
                        apex=exercise["apex"],corner=c["n"],code=exercise["phase"])
        if self.mode=="practice" and not d.get("focus") and not d.get("patterns") and d.get("observations"):
            b=(getattr(self,"summary",{}) or {}).get("brief") or {}
            obs=d["observations"][0]
            if b.get("code")=="check" and self.position and (self.position[1] or 0)+200<obs["apex"]:
                return b["hu"],b["en"],dict(key=str(round(obs["apex"]/50))+"-check",lap=d["lap"],
                    apex=obs["apex"],sid=self.sid,corner=obs["corner"],code="check")
        if d.get("selfReference"):
            return None
        f=d.get("focus")
        if self.mode=="practice" and d.get("drills"):
            primary=d["drills"][0]
            if not f or f["key"]!=primary["key"]:
                f=primary
        result=d.get("result")
        if result and result["gain"]>.05:
            n=result["corner"]
            hu,en=self.turn_title(n)
            gain=f'{result["gain"]:.2f}'
            return (f'{hu}. Itt {gain.replace(".",",")} másodpercet javultál. Tartsd ezt a ritmust!',
                    f'{en}, you gained {gain} seconds. Keep that rhythm.',None)
        if self.mode=="practice" and not f:
            for x in d.get("patterns",[]):
                if x["count"]<2 or (self.position and (self.position[1] or 0)>=x["apex"]):
                    continue
                hu,en=self.turn_title(x["corner"])
                where,at={"entry":("bejárat","entry"),"mid":("kanyarközép","mid-corner"),"exit":("kijárat","exit")}[x["phase"]]
                tip,eng={"traction":("Finomabban a gázzal.","Feed in throttle smoothly."),
                         "front":("Több kormány, tágabb ív. Figyeld az első tapadást.","More steering, wider line. Check front grip."),
                         "rotation":("Erősebb fordulás. Figyeld a hátulját.","Tighter line. Check rear stability.")}[x["hint"]]
                return (f"{hu}, {where}. {tip}",f"{en}, {at}. {eng}",dict(x,code=x["hint"],lap=d["lap"],sid=self.sid))
            for c in d.get("effects",{}).get("corners",[]):
                n=c["n"]
                hu,en=self.turn_title(n)
                if c["tcLaps"]>=3 and c["tc"]>=.3:
                    return (f"{hu}. Több körben dolgozott a kipörgésgátló. Próbálj finomabban gázt adni.",
                            f"{en}. Repeated traction control intervention. Try a smoother throttle.",None)
                if c["absLaps"]>=3 and c["abs"]>=.3:
                    return (f"{hu}. Több körben dolgozott az ABS. Figyeld a fék felengedését.",
                            f"{en}. Repeated ABS intervention. Check your brake release.",None)
        if not f or (self.position and (self.position[1] or 0)>=f["apex"]):
            return None
        n=f["corner"]
        hu,en=self.turn_title(n)
        return (hu+". "+f["hu"],en+". "+f["en"],dict(f,lap=d["lap"],sid=self.sid))


def sessions(archive):
    """Offer sessions with valid non-pit laps and stored trace files."""
    with archive.lock:
        rows=archive.db.execute("""SELECT s.id,s.datum,s.szakasz,s.palya,s.auto,k.kor
            FROM szakaszok s JOIN korok k ON s.id=k.szakasz_id
            WHERE k.ervenyes=1 AND k.box=0 AND k.ido>0 ORDER BY s.kezd DESC,k.kor DESC LIMIT 2000""").fetchall()
    result={}
    for sid,date,mode,track,car,lap in rows:
        if sid not in result and os.path.isfile(os.path.join(archive.mappa,"nyom",str(sid),str(lap)+".json.gz")):
            result[sid]=dict(id=sid,date=date,mode=mode,track=track,car=car)
    return list(result.values())


def replay_systems(archive,sid,rows,length,road):
    path=os.path.join(archive.mappa,f"systems-{int(sid)}.json")
    try:
        if os.path.getsize(path)>16000000:
            return {}
        with open(path,encoding="utf8") as f:
            extra=json.load(f)
        times=[r["ido"] for r in rows]
        laps=extra["laps"]
        matching=[r for r in laps if times.count(r["time"])==1]
        chosen=[r for r in matching if r["time"]==times[-1]]
        if abs(extra["length"]-length)>15 or len({r["time"] for r in matching})<2 or len(chosen)!=1:
            return {}
        trace=chosen[0]["trace"]
        if abs(trace[-1]["t"]-times[-1])>.2 or trace[0]["t"]>.2:
            return {}
        d=lmu_live.effects(trace,[c["apex"] for c in road["corners"]],length)
        if d:
            d["export"]=True
        return d
    except (OSError,ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,RecursionError):
        return {}


def replay_edges(archive,sid,rows,length):
    """Match auxiliary LMU measurements by distance and at least two unique lap times."""
    path=os.path.join(archive.mappa,f"edges-{int(sid)}.json")
    try:
        if os.path.getsize(path)>16000000:
            return
        with open(path,encoding="utf8") as f:
            extra=json.load(f)
        times={round(r["ido"],3) for r in rows}
        if abs(float(extra["length"])-length)<=15 and len(times.intersection(extra["times"]))>=2:
            edges=atlasz.coverage(extra["traces"],length)
            if edges.get("observed"):
                return dict(edges,replayLaps=len(extra["traces"]))
    except (OSError,ValueError,TypeError,AttributeError,KeyError,OverflowError,RecursionError):
        return


def review(archive,sid,selected=""):
    """Read one session in isolation. Never publish archived events to live radio."""
    with archive.lock:
        session=archive.db.execute("SELECT palya,auto,datum,szakasz FROM szakaszok WHERE id=?",(sid,)).fetchone()
        laps=archive.db.execute("""SELECT kor,ido,palya_hom,nedves,eso,uzemanyag,setup_id,pulzus,gumi
                  FROM korok WHERE szakasz_id=? AND ervenyes=1 AND box=0 AND ido>0
                  ORDER BY kor DESC LIMIT 32""",(sid,)).fetchall()
    if not session:
        return {}
    track,car,date,kind=session
    rows=[]
    length=0
    game=None
    for lap in laps:
        m=archive.nyom_olvas(sid,lap["kor"])
        if not m or len(m)<30:
            continue
        r=dict(lap)
        info=json.loads(r.pop("gumi") or "{}") or {}
        if not isinstance(info,dict):
            info={}
        candidate=length or info.get("length") or round(m[-1]["d"])
        if not valid(m,candidate,r["ido"]):
            continue
        length=candidate
        game=info.get("game") or game
        r["compound"]=tuple(x for x in info.get("compound") or [] if x)
        r["wear"]=med([x for x in info.get("kopas") or [] if isinstance(x,(int,float))])
        rows.append(dict(r,trace=m,szakasz_id=sid,datum=date,szakasz=kind))
    if not rows:
        return {}
    rows.reverse()
    options = [dict(id=str(sid)+"-"+str(x["kor"]),date=date,lap=x["kor"],time=x["ido"]) for x in reversed(rows)]
    if selected:
        end=next((i+1 for i,r in enumerate(rows) if str(sid)+"-"+str(r["kor"])==selected),None)
        if end:
            rows=rows[:end]
    data,road=analyse(rows,length,{})
    road["options"]=options
    data["historical"]=True
    if game in (None,"lmu") and not data.get("effects"):
        data["effects"]=replay_systems(archive,sid,rows,length,road)
    if game in (None,"lmu") and not road["edges"].get("observed"):
        extra=replay_edges(archive,sid,rows,length)
        if extra:
            road["edges"]=extra
    venue=atlasz.identify(track) if game in (None,"lmu") else {}
    lmu_line.attach(road,venue)
    turns=[]
    if venue:
        key=atlasz.identity(game or "lmu",track,length)
        with archive.lock:
            row=archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",("turns3:"+key,)).fetchone()
        folder=os.path.dirname(archive.mappa)
        turns=json.loads(row[0]) if row else atlasz.local_pack(folder,track,length)
        names=palyak.KanyarNevek(folder)
        ref=next(x for x in rows if x["kor"]==data["refLap"])
        measured=coach.kanyar_lista(ref["trace"],length)
        for x in measured:
            x["poz"]=x["apex_m"]/length
        known=palyak.beepitett_nevek(track,measured) or {}
        for c in road["corners"]:
            local=[e for e in names.adat.get(track,[]) if abs(e["d"]-c["apex"])<=55]
            imported=[t for t in turns if atlasz.contains(t,c["apex"])]
            c["name"]=(local[0]["nev"] if len(local)==1 else known.get(c["n"])) or (
                imported[0]["name"] if len(imported)==1 else "")
    for key in ("focus","exercise"):
        obj=data.get(key)
        if obj:
            obj["name"]=next((c.get("name") for c in road["corners"] if c["n"]==obj["corner"]),None)
    training=muhely.archive_plan(rows,road["corners"],length)
    data["training"]=muhely.training_view(training)
    muhely.controlled_test(data,archive)
    muhely.crosscheck(data.get("trial"),rows)
    data["diagnosis"]=muhely.diagnosis(data)
    decision=boxfal.instructions("review",dict(data,historical=False),{}, {}, {}, {}, {})
    def title(n):
        name=next((x.get("name") for x in road["corners"] if x["n"]==n),None)
        return name or f"{n}. szakasz",name or f"Segment {n}"
    return dict(session=sid,turns=turns,mode="review",brief=muhely.objective(dict(data,historical=False),boxfal.brief(decision,data,title),title),track=track,car=car,venue=venue,revision=road["revision"],
                data=data,road=road,archived=True,state="ready")
