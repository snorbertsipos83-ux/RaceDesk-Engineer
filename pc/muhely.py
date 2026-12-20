"""RaceDesk 4. Local training blocks, controlled setup tests and race forecasts.

Training measures the same stretch before and after the assignment. Results describe
measured differences only. Neither a radio playback nor causation is presumed.
"""
from bisect import bisect_left
from statistics import median
import boxfal
import coach
import setup_nevek

PHASES = ("entry", "mid", "exit")
PRACTICE = ("TESZTNAP", "SZABADEDZÉS")
TIPS = {
    "power": ("Kisebb a gáz a kijáraton. Figyeld, mikor nyithatod a kormányt.",
              "Less throttle on exit. Check when you can unwind the wheel."),
    "release": ("Többet fékezel a bejáraton. Vesd össze a felengedést a referenciával.",
                "More brake on entry. Compare your release with the reference."),
    "steer": ("Nagyobb a kormányszög. Figyeld a befordítás helyét.",
              "More steering at the apex. Check your turn-in point."),
    "entry": ("Ismételd meg a fék felengedését ugyanannál a jelölésnél.",
              "Repeat your brake release at the same marker."),
    "mid": ("Tarts egyenletes ívet a csúcspontig.", "Hold a consistent line to the apex."),
    "exit": ("A kormány nyitásával együtt építsd fel a gázt.",
             "Build throttle as you unwind the steering."),
    "entry2": ("Figyeld a befordítás helyét, a fékpont maradjon.",
               "Check turn-in without changing your braking point."),
    "mid2": ("A csúcspontnál hasonlítsd össze a sebességedet a referenciával.",
             "Compare minimum speed with your reference at the apex."),
    "exit2": ("Figyeld, mennyi pálya marad a külső kerék mellett a kijáraton.",
              "Check the room left outside your car on exit."),
}


def mad(xs):
    centre = median(xs)
    return median(abs(x-centre) for x in xs)


def window(corners, i, length):
    apex = corners[i]["apex"]
    lo = max(0, apex-120, (corners[i-1]["apex"]+apex)/2 if i else 0)
    hi = min(length-.01, apex+140, (corners[i+1]["apex"]+apex)/2 if i+1<len(corners) else length)
    if min(apex-lo,hi-apex)<40:
        return None
    # Carry the timing gate through the exit of a linked sequence.
    end = hi
    for other in corners[i+1:]:
        if other["apex"]-apex>450:
            break
        end = min(length-.01,other["apex"]+140)
    return [lo,apex-25,apex+25,hi,end]


def sample(row, gates, length):
    trace = row.get("trace")
    if not trace or row.get("box") or row.get("ervenyes")==0 or row.get("excluded"):
        return None
    lo, _, _, _, end = gates
    if trace[0]["d"]>lo or trace[-1]["d"]<end or coach.zavart(trace,lo,end,length):
        return None
    def ix(d):
        return bisect_left(trace,d,key=lambda p:p["d"])
    points = trace[max(0,ix(lo)-1):ix(end)+1]
    if len(points)<8 or any(p.get("invalid") for p in points) or any(
        not 0<b["t"]-a["t"]<=.30 or not 0<=b["d"]-a["d"]<22 for a,b in zip(points,points[1:])):
        return None
    times = [coach._ido(trace,d,length) for d in gates]
    parts = [round(b-a,4) for a,b in zip(times,times[1:4])]
    if min(parts)<=0:
        return None
    signals=[]
    for a,b in zip(gates,gates[1:4]):
        section=[p for p in points if a<=p["d"]<b]
        def centre(key):
            values=[abs(p[key]) for p in section if p.get(key) is not None]
            return round(median(values),3) if len(values)>=3 else None
        signals.append([centre(k) for k in ("spd","brk","thr","str")])
    return dict(lap=row["kor"],parts=parts,total=round(times[-1]-times[0],4),signals=signals)


def eligible(rows):
    if not rows:
        return []
    last=rows[-1]
    out=[]
    for r in reversed(rows):
        if any(last.get(k)!=r.get(k) for k in ("szakasz_id","setup_id","szakasz")):
            break
        if boxfal.compatible(r,last):
            out.append(r)
    return out[::-1]


def rank(rows, corners, length, scores):
    """Require two independent losses in the same phase against one measured run."""
    choices=[]
    for i,c in enumerate(corners):
        gates=window(corners,i,length)
        if not gates:
            continue
        samples=[m for r in rows[-6:] if (m:=sample(r,gates,length))]
        if len(samples)<3:
            continue
        best=min(samples,key=lambda x:x["total"])
        for j,phase in enumerate(PHASES):
            matches=[m for m in samples if .08<=m["total"]-best["total"]<=1.5
                     and m["parts"][j]-best["parts"][j]>=.055
                     and sum(m["parts"])-sum(best["parts"])>=.04]
            if len(matches)<2:
                continue
            key=f'{round(c["apex"]/50)}-{phase}'
            hist=scores.get(key,{})
            loss=median(m["parts"][j] for m in matches)-best["parts"][j]
            expected=(1+hist.get("wins",0))/(2+hist.get("tries",0))
            score=loss*len(matches)*expected
            deviations={}
            for k,signal in enumerate(("speed","brake","gas","steering")):
                ref=best["signals"][j][k]
                readings=[m["signals"][j][k] for m in matches if m["signals"][j][k] is not None]
                if ref is not None and len(readings)>=2:
                    deviations[signal]=round(median(readings)-ref,3)
            choices.append(dict(key=key,corner=c["n"],apex=c["apex"],phase=phase,deviations=deviations,
                gates=gates,loss=round(loss,3),matches=len(matches),reference=best["lap"],
                score=round(score,4),samples=samples[-3:]))
    return sorted(choices,key=lambda x:-x["score"])


def new_block(rows, choices, scores):
    if not choices:
        return None
    block=dict(choices[0])
    base=block.pop("samples")
    values=[x["total"] for x in base]
    old=scores.get(block["key"],{})
    tip=block["phase"]+("2" if old.get("switch") else "")
    change=block["deviations"]
    if tip=="exit" and change.get("gas",0)<-8:
        tip="power"
    if tip=="entry" and change.get("brake",0)>8:
        tip="release"
    if tip=="mid" and change.get("steering",0)>.08:
        tip="steer"
    target=max(.04,min(.3,block["loss"]*.5))
    return dict(block,start=rows[-1]["kor"],baseLaps=[x["lap"] for x in base],
        before=round(median(values),4),noise=round(mad(values),4),
        goal=round(target,3),attempts=old.get("tries",0),wins=old.get("wins",0),
        hu=TIPS[tip][0],en=TIPS[tip][1],variant=tip,after=[],status="training")


def advance(rows, corners, length, saved=None):
    """Return a fresh state. Do not double-count refreshes, restarts or replays."""
    saved=saved or {}
    scores=dict(saved.get("scores",{}))
    r=rows[-1]
    stamp=[r["szakasz_id"],r["kor"]]
    if saved.get("stamp")==stamp:
        return saved
    last=saved.get("last")
    state=dict(stamp=stamp,scores=scores,last=last if last and last.get("session")==stamp[0] else None,block=None)
    if r["szakasz"] not in PRACTICE:
        return state
    cols=("szakasz_id","setup_id","szakasz","palya_hom","nedves","eso","uzemanyag","wear","compound")
    ref={k:r.get(k) for k in cols}
    ref["compound"]=list(ref.get("compound") or [])
    prev=saved.get("conditions",{})
    same=(prev.get("szakasz_id")==r["szakasz_id"] and prev.get("setup_id")==r.get("setup_id")
          and boxfal.compatible(ref,prev))
    block=saved.get("block") if same else None
    usable=eligible(rows)
    state["conditions"]=ref
    trial=boxfal.setup_trial(rows)
    if trial and trial["choice"] in ("repeat","wait"):
        return state
    if not block or block["status"]!="training":
        state["block"]=new_block(usable,rank(usable,corners,length,scores),scores) if len(usable)>=3 else None
        return state
    state["conditions"]=prev
    after=list(block["after"])
    seen={x["lap"] for x in after}
    for item in usable:
        if item["kor"]<=block["start"] or item["kor"] in seen or len(after)>=3:
            continue
        if not boxfal.compatible(dict(item,compound=list(item.get("compound") or [])),prev):
            continue
        measured=sample(item,block["gates"],length)
        if measured:
            measured.pop("signals",None)
            after.append(measured)
            seen.add(item["kor"])
    block=state["block"]=dict(block,after=after)
    if len(after)<3:
        return state
    times=[x["total"] for x in after]
    gain=round(block["before"]-median(times),3)
    margin=max(block["goal"],round(mad(times)+block["noise"],3))
    status="better" if gain>margin else "worse" if gain < -margin else "unclear"
    block.update(gain=gain,threshold=margin,status=status)
    past=scores.get(block["key"],{})
    scores[block["key"]]=dict(tries=past.get("tries",0)+1,wins=past.get("wins",0)+int(status=="better"),
                              switch=bool(past.get("switch")) ^ (status!="better"))
    state["last"]=dict(block,session=r["szakasz_id"],lap=r["kor"])
    return state


def archive_plan(rows, corners, length):
    # Reconstruct a retrospective exercise. Never update radio or the driver's memory.
    state={}
    for i in range(len(rows)):
        state=advance(rows[:i+1],corners,length,state)
    return state


def training_view(state):
    return dict(block=state.get("block"),last=state.get("last"),
                completed=sum(x["tries"] for x in state["scores"].values()),
                improved=sum(x["wins"] for x in state["scores"].values()))


def diagnosis(data, fixed=False, feedback=None):
    """A cross-corner hypothesis requires a repeated measured signal plus a driver report."""
    trial=data.get("trial") or {}
    block=(data.get("training") or {}).get("block")
    evidence=[p for p in data.get("patterns",[]) if p["count"]>=2]
    candidates=[]
    for pattern in evidence:
        group={p["corner"] for p in evidence if p["hint"]==pattern["hint"] and p["phase"]==pattern["phase"]}
        if len(group)>=2:
            candidates.append((pattern,sorted(group)))
    kind="practice" if block or data.get("drills") else "observe"
    result=dict(kind=kind,fixed=bool(fixed))
    if trial.get("choice") in ("wait","repeat") and not fixed:
        result["kind"]="test"
    elif candidates and not fixed and not block and not data.get("drills"):
        pattern,numbers=candidates[0]
        phase={"bejarat":"entry","kozep":"mid","kijarat":"exit"}
        symptom={"alulkormanyzott":"front","tulkormanyzott":"rotation"}
        confirms=bool(feedback and phase.get(feedback.get("fazis"))==pattern["phase"]
                      and symptom.get(feedback.get("jelleg"))==pattern["hint"])
        result.update(kind="balance" if confirms else "confirm",phase=pattern["phase"],
                      hint=pattern["hint"],corners=numbers)
    if result["kind"]=="balance":
        result.update(hu=balance_tip(result,"hu"),en=balance_tip(result,"en"))
    return result


def controlled_test(data, archive, fixed=False):
    trial=data.get("trial")
    if not trial or fixed or not hasattr(archive,"setupok"):
        return
    sets=archive.setupok([trial["a"],trial["b"]])
    a,b=sets.get(trial["a"]),sets.get(trial["b"])
    changes=setup_nevek.kulonbseg(a,b) if a and b else []
    single=len(changes)==1 and all(changes[0].get(k) is not None for k in ("regi","uj"))
    trial.update(changes=changes[:6],single=single)
    if trial["choice"] not in ("wait","repeat") and not single:
        trial["choice"]="repeat"
    if single and trial["choice"] in ("previous","current"):
        trial["recommended"]=changes[0]["regi" if trial["choice"]=="previous" else "uj"]


def objective(data, base, title):
    b=(data.get("training") or {}).get("block")
    if not b or base["code"] in ("repeat","reset","monitor","pit") or data.get("historical"):
        return base
    hu,en=title(b["corner"])
    if b["status"]=="training":
        return dict(code="training",hu=hu+". "+b["hu"],en=en+". "+b["en"])
    ms=round(abs(b["gain"])*1000)
    if b["status"]=="better":
        return dict(code="gain",hu=f"{hu}. A szakaszon {ms} ezredet javultál.",
                    en=f"{en}. You gained {ms} milliseconds in this section.")
    if b["status"]=="worse":
        return dict(code="loss",hu=f"{hu}. A szakasz {ms} ezreddel lassabb lett. Váltsunk gyakorlatot.",
                    en=f"{en}. Section slower by {ms} milliseconds. Change exercise.")
    return dict(code="retry",hu=f"{hu}. A változás a szóráson belül van.",
                en=f"{en}. The change is within the comparison margin.")

def balance_tip(diag,lang):
    """Offer one reversible test, never a command to modify the car."""
    if diag["kind"]!="balance" or diag.get("fixed"):
        return None
    if diag["hint"]=="front":
        return ("Több kanyarban is látszik a tünet. Ha állítható, próbálj egy fokkal puhább első stabilizátort. Három tiszta kör után ellenőrizzük."
                if lang=="hu" else "The pattern recurs. If adjustable, try one step softer front anti-roll bar. Check after three clean laps.")
    return ("Több kanyarban is látszik a tünet. Ha állítható, próbálj egy fokkal puhább hátsó stabilizátort. Három tiszta kör után ellenőrizzük."
            if lang=="hu" else "The pattern recurs. If adjustable, try one step softer rear anti-roll bar. Check after three clean laps.")


def local_answer(text,state,lang):
    import unicodedata
    query="".join(c for c in unicodedata.normalize("NFD",text.casefold()) if not unicodedata.combining(c))
    data=state.get("data") or {}
    hu=lang=="hu"
    if any(w in query for w in ("javultam","hogy haladok","how am i doing","gyakorlat eredmeny")):
        training=data.get("training") or {}
        b=training.get("block") or training.get("last")
        if not b or data.get("historical"):
            return "Még nincs visszamért feladat ebben a menetben." if hu else "No exercise measured in this session yet."
        if b["status"]=="training":
            n=3-len(b["after"])
            return f"Még {n} összevethető szakasz kell." if hu else f"We need {n} more comparable sections."
        if b["status"]=="unclear":
            return "Az eltérés a szóráson belül van." if hu else "The difference is within variability."
        ms=round(abs(b["gain"])*1000)
        if b["gain"]>0:
            return f"A szakaszon {ms} ezredet javultál." if hu else f"You gained {ms} milliseconds in the section."
        return f"A szakaszon {ms} ezredet veszítettél." if hu else f"You lost {ms} milliseconds in the section."
    if any(w in query for w in ("mikor alljak ki","boxterv","when should i pit","pit plan")):
        o=state.get("outlook") or {}
        if o.get("reason")=="resource":
            return "Ellenőrizd a hatótávot és a kiállási szabályt." if hu else "Check range and pit rules."
        if o.get("reason")=="plan" and o.get("pick"):
            lap=o["pick"][0]
            return f"A jelenlegi becslés szerint a {lap}. kör végén." if hu else f"Current estimate is the end of lap {lap}."
        if o.get("reason")=="finish":
            return "A mért fogyasztással elérheted a célt." if hu else "Current consumption suggests you can finish."
        return "Még nincs biztos kiállási terv." if hu else "No reliable pit schedule yet."
    if any(w in query for w in ("melyik beallitas","jobb lett a setup","which setup","visszaalljak")):
        if (state.get("identity") or {}).get("fixed"):
            return "Fix beállítás van érvényben." if hu else "Setup is fixed."
        trial=data.get("trial") or {}
        if trial.get("recommended") and not data.get("historical"):
            if trial["choice"]=="current":
                return "A mostani beállítás volt gyorsabb. Ismételd meg az ellenpróbát." if hu else "The current setup was quicker. Cross-check it."
            return "A korábbi beállítás volt gyorsabb. Próbáld újra." if hu else "The old setup was quicker. Retest it."
        return "Még nincs egyértelmű eredmény." if hu else "The comparison is inconclusive."


def crosscheck(trial,rows):
    """Confirm an A-B-A sequence using three independent, consecutive clean stints."""
    if not trial or not trial.get("single") or trial.get("choice") not in ("previous","current"):
        return
    a,b=trial["a"],trial["b"]
    base=rows[-1]
    chunks=[[],[],[]]
    index=0
    for r in reversed(rows):
        if r["szakasz_id"]!=base["szakasz_id"]:
            break
        if r.get("setup_id")!=(b,a,b)[index]:
            index+=1
            if index>2 or r.get("setup_id")!=(b,a,b)[index]:
                break
        if (not r.get("trace") or r["trace"][0].get("excluded") or r.get("excluded")
            or r.get("box") or r.get("ervenyes")==0 or not boxfal.compatible(r,base)):
            continue
        chunks[index].append(r["ido"])
    if min(map(len,chunks))<3:
        return
    latest,other,first=map(median,chunks)
    threshold=max(.10,mad(chunks[1])+max(mad(chunks[0]),mad(chunks[2])))
    effects=[latest-other,first-other]
    valid=min(effects)>threshold or max(effects)<-threshold
    trial.update(confirmed=valid,verification=[round(x,3) for x in (first,other,latest)])
    if not valid:
        trial.pop("recommended",None)
        trial["choice"]="repeat"
