"""RaceDesk 2.0 – local, evidence-based coaching. No API calls or setup changes."""
import json
import math
import threading
import time
from statistics import median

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


def compatible(r, base):
    for k, tol in (("nedves", .08), ("eso", .12), ("palya_hom", 10), ("uzemanyag", 32)):
        if r.get(k) is not None and base.get(k) is not None and abs(r[k]-base[k]) > tol:
            return False
    return True


def valid(m, L, lap):
    return (coach.teljes_kor(m, L) and m[0]["t"] <= 2 and abs(m[-1]["t"]-lap)<1.5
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
    if e["ido_kul"]<.08:
        return None
    if (e.get("gaz_kul_m") or 0)>8 and e["kijarat_kul"]<-3:
        return "exit"
    if abs(e.get("vonal_m") or 0)>1 and e["kijarat_kul"]<-2:
        return "line"
    if -55 < (e.get("fekpont_kul_m") or 0)<-6:
        return "brake"
    if e.get("gurulas_kul_m",0)>10:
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
        key=str(round(e["apex_m"]/50))+"-"+code
        past=history.get(key, {})
        loss=med([x["ido_kul"] for x in matched],3)
        score=loss*len(matched)*(1+past.get("better",0))/(1+past.get("trials",0))
        scores.append((score,dict(key=key,corner=n,code=code,loss=loss,count=len(matched),
                                  hu=TIPS[code][0],en=TIPS[code][1],trials=past.get("trials",0),
                                  better=past.get("better",0),time=e["most"]["ido"],apex=e["apex_m"])))
    return max(scores,key=lambda x:x[0])[1] if scores else None


def profile(rows):
    clean=[r for r in rows if not r["trace"][0].get("excluded")]
    times=[r["ido"] for r in clean]
    values=[style(r["trace"]) for r in rows[-5:]]
    p={k:med([v.get(k) for v in values],1) for k in ("trail","peak","full","coast","steering")}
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
    groups={}
    for r in rows:
        if r.get("setup_id") and not r["trace"][0].get("excluded"):
            groups.setdefault(r["setup_id"],[]).append(r["ido"])
    keys=[k for k in groups if len(groups[k])>=3]
    if len(keys)>=2 and rows[-1].get("setup_id") in keys:
        b=rows[-1]["setup_id"]
        a=next(k for k in reversed(keys) if k!=b)
        return dict(a=a,b=b,delta=round(median(groups[b])-median(groups[a]),3),
                    n=len(groups[a]),m=len(groups[b]))


def analyse(rows,L,memory):
    if not rows:
        return {"n":0},{}
    current=rows[-1]
    pool=[r for r in rows if compatible(r,current)]
    clean=[r for r in pool if not r["trace"][0].get("excluded")]
    ref=min([r for r in clean if r is not current] or [r for r in pool if r is not current] or pool,key=lambda r:r["ido"])
    m=ref["trace"]
    apex=coach.kanyarok(m,L)
    groups,theory=segments(pool,apex,L)
    data=dict(n=len(pool),profile=profile(pool),setup=setup_test(pool),theory=theory,
              ref=ref["ido"],lap=current["kor"],time=current["ido"],refLap=ref["kor"],
              sid=current["szakasz_id"],refSid=ref["szakasz_id"],date=current["datum"],
              excluded=sorted({v for vs in current["trace"][0].get("excluded",{}).values() for v in vs}))
    if theory is not None and (not clean or theory>data["profile"]["best"]+.002):
        data["theory"]=None
    comparisons=[coach.kor_elemzes(r["trace"],m,L) if r is not ref else [] for r in pool[-5:]]
    last=comparisons[-1]
    data["focus"]=focus_for(comparisons,memory,1 if current["szakasz"]=="IDŐMÉRŐ" else 2)
    corners=[]
    for i,ap in enumerate(apex,1):
        e=next((x for x in last if x["kanyar"]==i),None)
        item=dict(n=i,apex=round(ap),valid=bool(e))
        if e:
            item.update(delta=e["ido_kul"],line=e["vonal_m"],exit=e["kijarat_kul"],
                        brake=e["fekpont_kul_m"],gas=e["gaz_kul_m"],speed=e["min_seb_kul"],
                        start=e["ref"]["fekpont"],power=e["ref"]["gaz_teljes"])
        corners.append(item)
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
    return data,dict(length=L,ideal=ideal,options=options,refTime=ref["ido"],current=sample(current["trace"],L),ref=sample(m,L),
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
        result[side]=dict(num=x.get("num") or "?",gap=round(gap,2),gain=round(delta,2) if delta is not None else None,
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
            dt=(lap-box["now"]+1-(car.get("lapDist") or 0)/L)*pace+st["pitLoss"]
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
            if status in ("playing","requested"):
                x.setdefault("start",ms)

    def report(self):
        with self.lock:
            events=[x.copy() for x in self.events.values()]
        flags=[x for x in events if x["kind"] in ("flag","critical","blue")]
        failed=("expired","unavailable","error","timeout","interrupted")
        return dict(total=len(events),played=sum("start" in x for x in events),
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


class Trainer:
    def __init__(self,archive,sid,st):
        self.archive,self.sid=archive,sid
        self.track,self.car=st["session"].get("track"),st["me"].get("carName")
        self.key="coach2:"+json.dumps([self.track,self.car],ensure_ascii=False)
        self.L=st.get("trackLen") or 0
        self.diag=Diagnostics()
        self.details,self.map={"n":0},{}
        self.cache=[]
        self.summary={}
        self.mode="monitor"
        self.last=0
        self.weather=[]
        self.memory={}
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
                     k.setup_id,k.pulzus,s.szakasz,s.datum FROM korok k JOIN szakaszok s ON s.id=k.szakasz_id
                     WHERE s.palya=? AND s.auto=? AND k.ervenyes=1 AND k.box=0 AND k.ido>0
                     ORDER BY s.kezd DESC,k.kor DESC LIMIT 32""",(self.track,self.car)).fetchall()
        rows=[]
        for row in records:
            r=dict(row)
            m=a.nyom_olvas(r["szakasz_id"],r["kor"])
            if m and valid(m,self.L,r["ido"]):
                rows.append(dict(r,trace=m))
                if len(rows)>=16:
                    break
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
        if cur["kor"]!=task["lap"]+1 or not last or not compatible(last,cur) or last.get("setup_id")!=cur.get("setup_id"):
            return None
        check=coach.kor_elemzes(cur["trace"],last["trace"],self.L)
        corner=min(check,key=lambda x:abs(x["apex_m"]-task["apex"]),default=None)
        if not corner or abs(corner["apex_m"]-task["apex"])>60:
            return None
        gain=round(-corner["ido_kul"],3)
        score=self.memory.setdefault(task["key"],dict(trials=0,better=0))
        score["trials"]+=1
        score["better"]+=int(gain>.05)
        score["lastGain"]=gain
        return dict(gain=gain,corner=task["corner"],code=task["code"])

    def refresh(self,lap=None):
        with self.work:
            if self.stopped:
                return
            try:
                if self.status=="loading":
                    with self.archive.lock:
                        row=self.archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?",(self.key,)).fetchone()
                    if row:
                        saved=json.loads(row[0])
                        self.memory=saved.get("scores",{})
                        self.previous=saved.get("report",{})
                rows=self.rows()
                result=self.outcome(rows) if lap and rows else None
                data,track=analyse(rows,self.L,self.memory)
                data["result"]=result
                data["trials"]=sum(x["trials"] for x in self.memory.values())
                data["better"]=sum(x["better"] for x in self.memory.values())
                data["historical"]=data.get("sid")!=self.sid
                if self.stopped:
                    return
                self.cache=rows
                self.details,self.map=data,track
                self.status="ready"
                self.error=""
                if lap and rows and rows[-1]["szakasz_id"]==self.sid:
                    self.save()
            except Exception as exc:
                self.error=type(exc).__name__
                self.status="error"

    def select(self,key):
        if not key or key==self.map.get("revision"):
            return self.map
        rows=self.cache
        r=next((x for x in rows if str(x["szakasz_id"])+"-"+str(x["kor"])==key),None)
        if not r:
            return self.map
        _,track=analyse([x for x in rows if x is not r]+[r],self.L,{})
        track["options"]=self.map.get("options",[])
        return track

    def save(self):
        d=self.details
        report=dict(track=self.track,car=self.car,session=self.sid,date=time.strftime("%Y-%m-%d %H:%M"),
                    diagnostics=self.diag.report(),mode=self.mode)
        if d.get("sid")==self.sid:
            report.update({k:d.get(k) for k in ("time","profile","losses","gains","focus","theory","result")})
        with self.archive.lock:
            if self.stopped or self.status!="ready":
                return
            self.archive.db.execute("INSERT OR REPLACE INTO meta(kulcs,ertek) VALUES (?,?)",
                (self.key,json.dumps(dict(scores=self.memory,report=report),allow_nan=False)))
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
        self.mode=mode(st["session"].get("name"),phase)
        d=car.get("lapDist")
        self.position=(st["me"].get("lap"),d)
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
            self.request()
        wet=st["session"].get("wetAvg")
        if wet is not None:
            self.weather=[p for p in self.weather if now-p[0]<60]+[(now,wet)]
        trend=None
        if len(self.weather)>=2 and now-self.weather[0][0]>30 and wet is not None:
            trend=round(100*(wet-self.weather[0][1]),1)
        pace=(plan.get("pace") or {}).get("pace") or me.get("lastLap") or me.get("best")
        tactical=traffic(st,car,pace,plan.get("box")) if self.mode=="race" else {}
        temps=[x.get("carcass") for x in me.get("tyres",[]) if (x.get("carcass") or 0)>0]
        self.summary=dict(plan={k:plan.get(k) for k in ("setup","box","tyres","issues")},mode=self.mode,state=self.status,error=self.error,track=self.track,car=self.car,
            session=self.sid,trail=self.trail,diagnostics=self.diag.report(),tactical=tactical,wetTrend=trend,
            cold=min(temps) if temps else None,fuel=me.get("fuel"),data=self.details,
            previous=self.previous,revision=self.map.get("revision"))
        if self.mode=="review" and self.status=="ready" and not getattr(self,"reviewSaved",False):
            self.save()
            self.reviewSaved=True

    def advice(self,lap):
        d=self.details
        if self.mode not in ("practice","qualifying") or d.get("sid")!=self.sid or d.get("lap")!=lap-1:
            return None
        if self.notified==lap or time.monotonic()<self.battle:
            return None
        f=d.get("focus")
        result=d.get("result")
        if result and result["gain"]>.05:
            n=result["corner"]
            gain=f'{result["gain"]:.2f}'
            return (f'A {n}. kanyarban {gain.replace(".",",")} másodpercet javultál. Tartsd ezt a ritmust!',
                    f'Turn {n}, you gained {gain} seconds. Keep that rhythm.',None)
        if not f or (self.position and (self.position[1] or 0)>=f["apex"]):
            return None
        n=f["corner"]
        return (f'{n}. kanyar. '+f["hu"],f'Turn {n}. '+f["en"],dict(f,lap=d["lap"],sid=self.sid))
