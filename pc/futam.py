"""RaceDesk 4. Receding-horizon pit windows and class traffic with explicit assumptions."""
from statistics import median
import boxfal
from muhely import mad


class Grid:
    """Track only newly completed laps. Ignore the out-lap and transitions under caution."""
    def __init__(self):
        self.entries={}

    def update(self, cars, green):
        result=[]
        live=set()
        for c in cars:
            key=c.get("id")
            if c.get("me") or key is None:
                result.append(c)
                continue
            live.add(key)
            lap=c.get("laps")
            tag=(c.get("cls"),c.get("num"),c.get("name"),c.get("pits"))
            prev=self.entries.get(key,{})
            clean=green and not c.get("inPit") and lap is not None
            changed=prev.get("tag")!=tag or not clean or prev.get("lap") not in (lap,lap-1 if clean else None)
            hist=[] if changed else prev["hist"]
            disturbed=changed or prev.get("disturbed")
            if clean and not changed and lap!=prev["lap"]:
                value=c.get("last")
                if not disturbed and value and value>0:
                    sectors=tuple(c.get("ls"+str(i)) for i in range(1,4))
                    if not all(x and x>0 for x in sectors) or abs(sum(sectors)-value)>.15:
                        sectors=None
                    hist=(hist+[(value,sectors)])[-6:]
                disturbed=False
            self.entries[key]=dict(tag=tag,lap=lap,hist=hist,disturbed=disturbed)
            times=[x[0] for x in hist]
            pace=median(times) if times else None
            valid=[x for x in hist if abs(x[0]-pace)<=max(.025*pace,3*mad(times))]
            values=[x[0] for x in valid]
            timed=[x[1] for x in valid if x[1]]
            result.append(dict(c,last=median(values) if values else c.get("last"),paceSamples=len(values),
                scatter=mad(values) if values else None,
                splitPace=[median(x[i] for x in timed) for i in range(3)] if len(timed)>=3 else []))
        self.entries={k:v for k,v in self.entries.items() if k in live}
        return result


def threats(field,car,length,pace):
    """Time to catch under steady pace, using a local spread, not a probability."""
    speed=pace.get("pace")
    if (not length or not speed or not car.get("cls") or car.get("total") is None
            or car.get("inPit") or pace.get("recent",0)<3):
        return []
    out=[]
    for c in field:
        t=c.get("last")
        if (c.get("me") or c.get("inPit") or c.get("total") is None or c.get("cls")!=car["cls"]
                or (c.get("paceSamples") or 0)<3 or not t or not .8*speed<t<1.2*speed):
            continue
        lead=(c["total"]-car["total"])*speed/length
        if abs(lead)>speed*.8:
            continue
        gap=abs(lead)
        sign=1 if lead>=0 else -1
        closing=(t-speed)*sign
        spread=max(.08,(pace.get("scatter") or 0)+(c.get("scatter") or 0))
        eta=gap/closing if closing>spread else None
        splits=[]
        if pace.get("splits") and c.get("splitPace"):
            splits=[round(sign*(a-b),3) for a,b in zip(c["splitPace"],pace["splits"])]
        out.append(dict(num=c.get("num") or "?",side="ahead" if sign>0 else "behind",
            samples=c["paceSamples"],gap=round(gap,2),rate=round(closing,3),
            spread=round(spread,2),splits=splits,
            earliest=round(gap/(closing+spread),1) if eta is not None and eta<=12 else None,
            latest=round(gap/(closing-spread),1) if eta is not None and eta<=12 else None))
    return sorted(out,key=lambda x:x["gap"])[:6]


def forecast(st,car,field,plan,weather,green):
    """Compare feasible multi-stop schedules. Constant service and fresh tyres at each stop.
    Enumerate legal first stops and minimise convex stint cost after the first stop.
    """
    box=plan.get("box") or {}
    pace=plan.get("pace") or {}
    length=st.get("trackLen")
    if not green or car.get("inPit") or st.get("paused"):
        return dict(reason="hold")
    watch=threats(field,car,length,pace)
    info=dict(watch=watch)
    if box.get("urgent") or box.get("rulesConflict") or box.get("vePending") or box.get("unknown"):
        return dict(info,reason="resource")
    if not box or box.get("mandatory") is None:
        return dict(info,reason="rules")
    if not box.get("stops"):
        return dict(info,reason="finish")
    if ((st["session"].get("rain") or 0)>.01 or weather.get("direction")!="steady"
            or (st["session"].get("wetAvg") or 0)>.03):
        return dict(info,reason="weather")
    speed=pace.get("pace")
    cost=st.get("pitLoss")
    service=box.get("service")
    drift=plan.get("drift")
    if (not speed or not length or not cost or cost<=0 or not service or service<=0 or drift is None or drift<0
            or pace.get("recent",0)<4 or box.get("tyreEarly") or car.get("lapDist") is None):
        return dict(info,reason="samples")
    now,finish=box["now"],box["finish"]
    stops=box["stops"]
    capacity=box.get("capacity")
    if stops>6 or not capacity or capacity<=0 or finish-now>300:
        return dict(info,reason="range")
    frac=max(0,min(1,car["lapDist"]/length))
    wear=(plan.get("tyres") or {}).get("laps")
    age=plan.get("age") or 0
    rivals=[c for c in field if not c.get("me") and not c.get("inPit") and c.get("total") is not None
            and c.get("paceSamples",0)>=3 and .5*speed<(c.get("last") or 0)<1.5*speed]
    coverage=len(rivals)==len([c for c in field if not c.get("me") and not c.get("inPit")]) and bool(rivals)
    info.update(stops=stops,cost=round(cost+service,2),cars=len(rivals),coverage=coverage)
    options=[]
    for first in range(max(now,box["start"]),min(box["end"],finish-stops)+1):
        left=finish-first
        if left>capacity*stops or left<stops:
            continue
        until=first-now+1-frac
        if wear is not None and until>wear:
            continue
        # Convex tyre cost -> distribute the remaining whole laps as evenly as possible.
        q,r=divmod(left,stops)
        lengths=[q+1]*r+[q]*(stops-r)
        sequence=[first]
        for n in lengths[:-1]:
            sequence.append(sequence[-1]+n)
        def penalty(n):
            return n*(n-1)/2
        factor=until*age+penalty(until)+sum(penalty(n) for n in lengths)
        elapsed=until*speed+cost+service+drift*penalty(until)
        spaces=[]
        for c in rivals:
            phase=(c["total"]/length+elapsed/c["last"])%1
            uncertainty=(c.get("scatter") or 0)*elapsed/c["last"]+(pace.get("scatter") or 0)*until
            spaces.append(max(0,min(phase,1-phase)*speed-uncertainty))
        gap=round(min(spaces),1) if spaces else None
        options.append(dict(laps=sequence,factor=factor,clearance=gap))
    if not options:
        return dict(info,reason="range")
    best=min(o["factor"] for o in options)
    for o in options:
        o["delta"]=round((o.pop("factor")-best)*drift,2)
    options.sort(key=lambda o:(o["delta"],abs(o["laps"][0]-box["target"])))
    clear=[o for o in options if coverage and o["clearance"]>=2]
    selected=clear[0] if clear else None
    shown=([selected] if selected else [])+[o for o in options if o is not selected]
    return dict(info,reason="plan" if selected else "traffic",options=shown[:5],
                pick=selected["laps"] if selected else [],tested=len(options))


def radio(info,default):
    if default["code"] not in ("race","defend") or info.get("reason")=="hold":
        return default
    for side in ("behind","ahead"):
        partner=next((x for x in info.get("watch",[]) if x["side"]==side),None)
        if partner and partner["latest"] is not None and partner["latest"]<=2 and partner["gap"]>1:
            if side=="behind":
                return dict(code="defend",hu="A mögötted lévő gyorsabb. Két körön belül utolérhet.",
                            en="Faster car behind. May catch you within two laps.")
            return dict(code="attack",hu="Két körön belül utolérheted az előtted lévőt. Készülj a kigyorsításra.",
                        en="You may catch the car ahead within two laps. Focus on the exit.")
    if default["code"]=="defend":
        hu,en=boxfal.TASKS["race"]
        return dict(code="race",hu=hu,en=en)
    return default
