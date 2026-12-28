"""Shared decisions for the PC engineer. No network or disk I/O."""
from statistics import median

def compatible(r, base):
    if r.get("compound") and base.get("compound") and r["compound"]!=base["compound"]:
        return False
    if r.get("wear") is not None and base.get("wear") is not None and abs(r["wear"]-base["wear"])>.12:
        return False
    for k, tol in (("nedves", .08), ("eso", .12), ("palya_hom", 5), ("uzemanyag", 12)):
        if r.get(k) is not None and base.get(k) is not None and abs(r[k]-base[k]) > tol:
            return False
    return True



def new_session(previous, current):
    if not previous:
        return False
    game, number, elapsed, lap = current
    old_game, old_number, old_elapsed, old_lap = previous
    if game != old_game or (None not in (number, old_number) and number != old_number):
        return True
    rollback = None not in (elapsed, old_elapsed) and elapsed < old_elapsed - 3
    return rollback or (None not in (lap, old_lap) and lap < old_lap)


def lap_result(pending, me, now):
    """Wait for scoring. Never accept a stale time solely because a lap elapsed."""
    seconds = me.get("lastLap") or 0
    age = now - pending["t"]
    if seconds > 0 and not me.get("previousInvalid"):
        if seconds != pending["regi"]:
            return True
        start, previous = me.get("lapStartET"), pending.get("start")
        if age >= .75 and None not in (start, previous) and abs(start-previous-seconds) <= .002:
            return True
    return False if age >= 4 else None


def anonymise(value):
    """Omit structured names and biometric fields, preserve corner names."""
    if isinstance(value,dict):
        omit = {"nev", "name", "driver", "ki", "pilot", "pulzus", "pilota_pulzus_bpm",
                "pulseDelta", "hr", "bpm", "eddigi_radio", "korabbi_alkalmak_ezen_a_palyan"}
        return {k:anonymise(v) for k,v in value.items()
                if k not in omit or (k in ("name","nev") and "kanyar" in value)}
    if isinstance(value,(list,tuple)):
        return [anonymise(x) for x in value]
    return value


def setup_trial(rows):
    """Only compare consecutive setups within the same visit."""
    if not rows or not rows[-1].get("setup_id"):
        return None
    base = rows[-1]
    current = base["setup_id"]
    previous = None
    a,b = [],[]
    groups=[[],[]]
    rejected = {}
    for r in reversed(rows):
        if r.get("szakasz_id") != base.get("szakasz_id"):
            break
        key = r.get("setup_id")
        if not key:
            break
        if key != current and previous is None:
            previous = key
        if key != (previous or current):
            break
        trace = r.get("trace")
        if not trace or (r.get("ido") or 0)<=0 or r.get("box") or r.get("ervenyes")==0:
            reason = "invalid"
        elif trace[0].get("excluded") or r.get("excluded"):
            reason = "disturbed"
        elif not compatible(r,base):
            reason = "conditions"
        else:
            groups[int(key == current)].append(r["trace"])
            (b if key == current else a).append(r["ido"])
            continue
        rejected[reason] = rejected.get(reason,0)+1
    if previous is None:
        return None
    audit = dict(a=previous,b=current,n=len(a),m=len(b),rejected=rejected,choice="wait")
    if min(len(a),len(b)) < 3:
        return audit
    def mad(times):
        centre = median(times)
        return median(abs(t-centre) for t in times)
    delta = median(b)-median(a)
    noise = max(.1,mad(a)+mad(b))
    controls={}
    for field in ("absOn","tcOn"):
        values=[[],[]]
        for i,traces in enumerate(groups):
            for trace in traces:
                if len(trace)<30 or any(p.get(field) is None or p.get("t") is None for p in trace):
                    continue
                spans=[y["t"]-x["t"] for x,y in zip(trace,trace[1:])]
                if all(0<dt<=.3 for dt in spans):
                    values[i].append(sum(dt for dt,p in zip(spans,trace) if p[field]))
        if all(len(values[i])==len(groups[i]) for i in (0,1)):
            controls[field]=[round(median(v),2) for v in values]
    return dict(audit,controls=controls,medians=[round(median(x),3) for x in (a,b)],dispersion=[round(mad(x),3) for x in (a,b)],steadier=mad(a)-mad(b)>.05,delta=round(delta,3),
                noise=round(noise,3),choice=("repeat" if abs(delta)<=noise else "current" if delta<0 else "previous"))



def exercises(comparisons, history, reason, tips):
    """Rank repeatable, measured losses. Do not double-count linked sequences."""
    selected = []
    for e in comparisons[-1] if comparisons else []:
        code = reason(e)
        if not code:
            continue
        topic, field, unit = {"brake": ("entry","fekpont_kul_m","m"),
            "line": ("mid","vonal_m","m"), "exit": ("exit","gaz_kul_m","m"),
            "speed": ("mid","min_seb_kul","km/h"), "coast": ("mid","gurulas_kul_m","m")}[code]
        evidence = [x for lap in comparisons[-5:] for x in lap
                    if x["kanyar"] == e["kanyar"] and reason(x)==code
                    and x.get(field) is not None and x[field]*(e.get(field) or 0)>0]
        if len(evidence)<2:
            continue
        loss=round(median(x["ido_kul"] for x in evidence),3)
        key=str(round(e["apex_m"]/50))+"-"+code
        past=history.get(key,{})
        n=past.get("trials",0)
        improved=past.get("better",0)
        score=loss*len(evidence)*(1+improved)/(1+n)
        hu,en=tips[code]
        selected.append(dict(corner=e["kanyar"],key=key,phase=topic,code=code,loss=loss,
            apex=e["apex_m"],sample=len(evidence),metric=round(median(x[field] for x in evidence),2),
            unit=unit,trials=n,better=improved,score=round(score,4),hu=hu,en=en))
    result=[]
    for item in sorted(selected,key=lambda x:-x["score"]):
        if all(abs(item["apex"]-other["apex"])>450 for other in result):
            result.append(item)
    return result[:3]


def progress(rows):
    """Comparable sessions for this car/track/setup. Avoid interpreting fuel effects as improvement."""
    current=rows[-1]
    sessions={}
    for r in rows:
        if (r.get("setup_id")!=current.get("setup_id") or not compatible(r,current)
                or r["trace"][0].get("excluded") or r["szakasz"]!=current["szakasz"]):
            continue
        sessions.setdefault(r["szakasz_id"],[]).append(r["ido"])
    today=sessions.pop(current["szakasz_id"],[])
    past=next((x for x in reversed(list(sessions.values())) if len(x)>=3),[])
    return dict(count=len(today),previous=len(past),
        pace=round(median(today),3) if today else None,
        trend=round(median(today)-median(past),3) if min(len(today),len(past))>=3 else None)


def weather(samples):
    """Recent track wetness, no cloud or precipitation prediction."""
    if len(samples)<4 or samples[-1][0]-samples[0][0]<30:
        return {}
    if any(b[0]-a[0]>8 or b[0]<=a[0] for a,b in zip(samples,samples[1:])):
        return {}
    span=samples[-1][0]-samples[0][0]
    half=len(samples)//2
    rates=[6000*(b[1]-a[1])/(b[0]-a[0]) for a in samples[:half] for b in samples[half:] if b[0]-a[0]>=15]
    slope=median(rates)
    strong=sum(1 for x in rates if x*slope>0)>=.8*len(rates)
    direction="steady" if abs(slope)<.5 else ("uncertain" if not strong else "wetter" if slope>0 else "drying")
    return dict(rate=round(slope,2),direction=direction,seconds=round(span),
                nextMinute=round(max(0,min(100,samples[-1][1]*100+slope)),1)
                if strong and abs(slope)>=.5 else None)


def strategy(st,car,pace,box,field,traffic,options,weather_now):
    """Conditional rejoin if all other same-class cars stay out, one stop only."""
    if (not pace or pace<=0 or not box or not car.get("cls") or car.get("inPit")
            or box.get("urgent") or box.get("unknown") or box.get("rulesConflict")):
        return {}
    loss=st.get("pitLoss")
    service=box.get("service")
    length=st.get("trackLen")
    if (not length or length<=0 or car.get("total") is None or not loss or loss<=0
            or service is None or service<0 or box.get("vePending")
            or (st.get("session") or {}).get("flag") in ("FCY","SC","RED")
            or ((st.get("session") or {}).get("rain") or 0)>.01
            or weather_now.get("direction") in ("wetter","drying","uncertain")):
        return {}
    rivals=[c for c in field if not c.get("me") and c.get("cls")==car["cls"]]
    if not rivals or any(c.get("inPit") or c.get("total") is None or (c.get("paceSamples") or 0)<3
                         or not .8*pace<(c.get("last") or 0)<1.2*pace for c in rivals):
        return {}
    after=[c for c in rivals if c["total"]+(loss+service)*length/c["last"]>car["total"]]
    result=dict(position=len(after)+1,cost=round(loss+service,1),rivals=len(rivals))
    # Compare one-lap offset with the same service cost for either car. No invented fresh tyre pace.
    drift=options.get("drift")
    if drift is not None and not options.get("limits") and box.get("stops")==1:
        for side in ("ahead","behind"):
            other=traffic.get(side) or {}
            if other.get("gap") is not None and (other.get("samples") or 0)>=3:
                result[side+"BreakEven"]=round(other["gap"],2)
    return result


def instructions(mode,data,identity,race,weather_now,traffic,box):
    """A single current task, consistently prioritised in garage, overlay and AI."""
    if mode=="race":
        if box.get("urgent") or box.get("rulesConflict"):
            return "pit"
        if weather_now.get("direction") in ("wetter","drying"):
            return weather_now["direction"]
        if (traffic.get("behind") or {}).get("catch") and traffic["behind"]["catch"]<=2 and traffic["behind"].get("samples",0)>=3:
            return "defend"
        return "race"
    if mode=="warmup":
        return "warmup"
    if mode=="qualifying":
        return "qualifying"
    if mode not in ("practice","review"):
        return "monitor"
    if data.get("historical"):
        return "monitor"
    if data.get("profile",{}).get("reviewBreak"):
        return "reset"
    if not identity.get("fixed") and (data.get("trial") or {}).get("choice")=="wait":
        return "repeat"
    if data.get("drills"):
        return "drive"
    if identity.get("fixed"):
        return "fixed"
    if (data.get("trial") or {}).get("choice") in ("wait","repeat"):
        return "repeat"
    if any(x.get("count",0)>=3 for x in data.get("patterns",[])):
        return "balance"
    if data.get("observations"):
        return "check"
    if (data.get("form") or {}).get("count",0)>=3:
        return "pace"
    return "baseline"

TASKS = {
    "check": ("Ellenőrizd a legnagyobb veszteség helyét a következő körön.","Recheck the largest loss next lap."),
    "pace": ("Tartsd a mért tempót három körön át.","Match your measured pace for three laps."),
    "monitor": ("Várunk az első mért körre.","Waiting for a timed lap."),
    "baseline": ("Gyűjts három tiszta kört azonos beállítással.","Log three clean laps without changing setup."),
    "pit": ("Ellenőrizd a boxablakot és a hatótávot.","Check the pit window and range."),
    "wetter": ("Nedvesedik a pálya. Ellenőrizd a tapadást.","Track getting wetter. Check grip."),
    "drying": ("Szárad a pálya. Figyeld a gumik hőmérsékletét.","Track drying. Watch tyre temperatures."),
    "defend": ("A mögötted lévő autó várhatóan két körön belül utolér.","Car behind may catch you within two laps."),
    "race": ("Tarts egyenletes tempót. Figyeld a fogyasztást.","Keep a consistent pace. Monitor consumption."),
    "warmup": ("Építsd fel a tempót a gumik melegedésével.","Build pace as tyres warm up."),
    "qualifying": ("Hagyj helyet a gyors körhöz. Figyelj a pályahatárokra.","Find a clear gap. Watch track limits."),
    "reset": ("Romlott a tempó, több a korrekció. Ellenőrizd a gumikat és a terhelést.","Pace dropped with more corrections. Review tyres and workload."),
    "fixed": ("Fix beállítás. Ismételd meg a referencia fékpontjait.","Fixed setup. Repeat reference braking points."),
    "repeat": ("Bizonytalan a különbség. Ismételd meg a próbát azonos körülmények között.","Inconclusive. Repeat under matching conditions."),
    "balance": ("Ismétlődő eltérés. Ellenőrizd az ívet és a pedálkezelést egy újabb körön.","Recurring pattern. Check your line and pedals on another lap."),
}


def brief(code, data, names):
    if code=="check":
        obs=data["observations"][0]
        names_hu,names_en=names(obs["corner"])
        hu,en={"entry":("bejárat","entry"),"mid":("kanyarközép","mid-corner"),"exit":("kijárat","exit")}[obs["phase"]]
        text=[f"{names_hu[:1].upper()}{names_hu[1:]}, {hu}. Ellenőrizd az ívet a következő körön.",f"{names_en}, {en}. Check the line next lap."]
    elif code=="drive":
        x=data["drills"][0]
        title=names(x["corner"])
        text=[title[0]+". "+x["hu"],title[1]+". "+x["en"]]
    else:
        text=TASKS[code]
    count=(data.get("form") or {}).get("count",0)
    if code=="baseline" and count in (1,2):
        text=[f"Még {3-count} tiszta kör kell az összevetéshez.",f"Log {3-count} more clean laps for comparison."]
    trial=data.get("trial") or {}
    if code=="repeat" and trial.get("choice")=="wait" and trial["n"]>=3:
        n=3-trial["m"]
        text=[f"Még {n} tiszta kör kell az új beállítással.",f"Log {n} more clean laps on the new setup."]
    return dict(code=code,hu=text[0],en=text[1])


def select_knowledge(text, query, limit=5200):
    """Select whole relevant paragraphs locally. Never cut the rule prompt."""
    import re
    if len(text)<=limit:
        return text
    terms=set(re.findall(r"\w{4,}",query.casefold()))
    parts=re.split(r"\n\s*\n|(?=^#{1,3} )",text,flags=re.M)
    blocks=[]
    for part in parts:
        if len(part)>limit:
            blocks.extend(part.splitlines())
        else:
            blocks.append(part)
    scores=[len(terms.intersection(re.findall(r"\w{4,}",p.casefold()))) for p in blocks]
    picked=[]
    for i in sorted(range(len(blocks)),key=lambda i:-scores[i]):
        if scores[i] and len(blocks[i])+2<=limit:
            picked.append(i)
            limit-=len(blocks[i])+2
    return "\n\n".join(blocks[i] for i in sorted(picked)) or text[:limit]

def pit_duel(rival, drift, age, window, now):
    """One lap earlier vs staying out, assuming equal pit costs and linear degradation.
    Show the out-lap warm-up break-even rather than guessing tyre temperature.
    """
    if not rival or rival.get("samples",0)<3 or not drift or drift<=0 or age<3:
        return None
    if not window.get("start",now)<=now<=window.get("end",now) or window.get("stops")!=1:
        return None
    if rival.get("gain") is None or rival.get("gap") is None:
        return None
    gain=rival["gain"]
    gap=rival["gap"]
    if gap<=0 or gap>10:
        return None
    # Positive gain means our car is closing ahead. Assume rival pits on the alternate lap.
    tyre=drift*age
    return dict(gap=gap,tyreGain=round(tyre,2),earlyMargin=round(gain+tyre-gap,2),
                lateMargin=round(gain-tyre-gap,2))


def loss_review(corners):
    """Within a single corner, use one benchmark for all three phases."""
    observations=[]
    for c in corners:
        parts=c.get("lossParts")
        if not parts or c.get("lossTotal",0)<.08 or (c.get("linkedDelta") is not None and c["linkedDelta"]<=0):
            continue
        i=max(range(3),key=parts.__getitem__)
        if parts[i]<.06:
            continue
        evidence=(c.get("evidence") or {}).get("changes")
        observations.append(dict(corner=c["n"],phase=["entry","mid","exit"][i],apex=c["apex"],
                            benchmark=c["benchmark"],loss=c["lossTotal"],parts=parts,changes=evidence))
    return sorted(observations,key=lambda x:-x["loss"])[:3]


def driving_record(rows, current, previous):
    """Per-layout driver history. Count each lap once even when the report refreshes."""
    if not rows or rows[-1]["szakasz_id"]!=current:
        return previous
    record=dict(previous)
    for r in rows:
        if r["szakasz_id"]!=current or r["trace"][0].get("excluded"):
            continue
        key=str(current)+'/'+str(r["kor"])
        if key in record:
            continue
        trace=r["trace"]
        if len(trace)<30:
            continue
        seconds=lambda field: round(sum(b["t"]-a["t"] for a,b in zip(trace,trace[1:])
                                       if a.get(field) and 0<b["t"]-a["t"]<=.3),2) if all(p.get(field) is not None for p in trace) else None
        record[key]=dict(sid=current,lap=r["kor"],time=r["ido"],setup=r.get("setup_id"),
                         abs=seconds("absOn"),tc=seconds("tcOn"),fuel=r.get("uzemanyag"),
                         compound=r.get("compound"),wet=r.get("nedves"),rain=r.get("eso"),
                         temp=r.get("palya_hom"),wear=r.get("wear"),kind=r["szakasz"])
    return dict(list(record.items())[-600:])


def baseline(record,session):
    """Compare like for like. Do not mix wet sessions and dry ones, or different tyres."""
    if not record:
        return {}
    ref=list(record.values())[-1]
    if ref["sid"]!=session:
        return {}
    def row(x):
        return dict(compound=tuple(x["compound"] or []),nedves=x["wet"],eso=x["rain"],wear=x["wear"],
                    palya_hom=x["temp"],uzemanyag=x["fuel"])
    groups={}
    for x in record.values():
        if x["setup"]==ref["setup"] and x["kind"]==ref["kind"] and compatible(row(x),row(ref)):
            groups.setdefault(x["sid"],[]).append(x)
    result=[]
    for sid,items in groups.items():
        if len(items)<3:
            continue
        def centre(k):
            values=[x[k] for x in items if x.get(k) is not None]
            return round(median(values),3) if len(values)>=3 else None
        result.append(dict(session=sid,count=len(items),median=centre("time"),abs=centre("abs"),tc=centre("tc")))
    return dict(sessions=result[-12:],samples=sum(s["count"] for s in result))

def coach_answer(question,data,title,lang):
    """Reply with a measured comparison even offline. Avoid diagnosing the cause from a single lap."""
    import re
    import unicodedata
    text="".join(c for c in unicodedata.normalize("NFD",question.casefold()) if not unicodedata.combining(c))
    hu=lang=="hu"
    if re.search(r"mit gyakoroljak|kovetkezo feladat|what should i practi[cs]e",text):
        return (data.get("brief") or {}).get(lang)
    if not re.search(r"hol (veszit|veszt|buk)|melyik kanyar|melyik iv|hol lass|where (did i lose|am i losing)|which corner",text):
        return None
    d=data.get("data") or {}
    if d.get("historical") or not d.get("observations"):
        return "Még nincs összevethető kanyarszakasz." if hu else "No comparable corner yet."
    o=d["observations"][0]
    phase={"entry":"a bejáraton","mid":"a közepén","exit":"a kijáraton"}[o["phase"]] if hu else o["phase"]
    place=title(o["corner"])[0 if hu else 1]
    if hu:
        return f'{place}. A szakaszon {round(1000*o["loss"])} ezredet veszítettél. A legnagyobb eltérés {phase} volt.'
    return f'{place}. You lost {round(1000*o["loss"])} milliseconds, mostly on {phase}.'


def feeling(e,data,identity,mode,lang):
    """A driver report is a hypothesis; first isolate driving from setup."""
    hu=lang=="hu"
    if mode=="race":
        return "Vettem. A kiállásnál nézzük meg." if hu else "Copy. We will review at the stop."
    if not e.get("fazis"):
        return "A bejáraton, a közepén vagy a kijáraton érzed?" if hu else "Entry, mid-corner or exit?"
    phase={"bejarat":"entry","kozep":"mid","kijarat":"exit"}.get(e["fazis"])
    if not data.get("historical"):
        for x in data.get("drills",[]):
            if x["phase"]==phase:
                return x[lang]
    if e["jelleg"]=="blokkolas":
        return "Figyeld a fék felengedését a befordítás előtt." if hu else "Check your brake release before turn-in."
    if phase=="exit":
        if e["jelleg"]=="alulkormanyzott":
            return "A kijáraton figyeld, mikor nyitod a kormányt. A következő körön csak ezen változtass." if hu else "Check steering unwind on exit. Change only that next lap."
        return "A kijáraton finomabban építsd fel a gázt." if hu else "Apply throttle more progressively on exit."
    if phase=="entry":
        return "Hasonlítsd össze a fék felengedését a referenciával." if hu else "Compare brake release with your reference."
    if identity.get("fixed"):
        return "Fix beállítás. Figyeld a kanyarközepi sebességet." if hu else "Fixed setup. Check mid-corner speed."
    return "Ismételd meg a referenciaívet. Figyeld meg, marad-e a tünet." if hu else "Repeat the reference line and check if it persists."
