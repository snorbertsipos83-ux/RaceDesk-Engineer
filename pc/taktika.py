"""Local scenario comparison. Every modelled cost is exposed to the UI."""
import math
from statistics import median


def pace_drift(laps):
    """Estimate seconds lost per additional lap on the current stint."""
    clean = []
    for lap in reversed(laps):
        if lap.get("box") or lap.get("excluded") or not lap.get("ido_s"):
            break
        clean.append(lap["ido_s"])
        if len(clean) == 6:
            break
    if len(clean) < 4:
        return None
    diff = median((a-b)/(j-i) for i,a in enumerate(clean) for j,b in enumerate(clean) if j>i)
    return round(diff, 3) if abs(diff) <= 1.0 else None


def scenarios(st, plan, traffic, trend):
    box = plan.get("box") or {}
    pace = (plan.get("pace") or {}).get("pace")
    if not box or not pace or pace<=0 or box.get("urgent") or box.get("unknown"):
        return {}
    weather = st.get("session") or {}
    neutral = weather.get("flag") in ("SC","FCY")
    rain = (weather.get("rain") or 0) > .01 or (trend is not None and trend>1)
    wear = (plan.get("tyres") or {}).get("laps")
    drift = plan.get("drift")
    loss = st.get("pitLoss")
    costs = {x["lap"]:x for x in traffic.get("windows", [])}
    service = box.get("service")
    rows = []
    limits = []
    for code,condition in (("rain",rain),("neutral",neutral),("service",service is None),
                           ("drift",drift is None),("energy",box.get("vePending")),
                           ("rules",box.get("mandatory") is None),("pit",not loss)):
        if condition:
            limits.append(code)
    result = dict(options=rows, limits=limits, drift=drift, service=service, loss=loss)
    if not box.get("target"):
        return result
    laps = box["left"]
    target = box["target"]
    # One pit cycle. Do not extrapolate tyre behaviour over many stints.
    for code,lap in (("base",target),("early",target-1),("late",target+1)):
        if not box["start"] <= lap <= box["end"]:
            continue
        until = laps - (box["finish"]-lap)
        gap = costs.get(lap,{}).get("space")
        risks = []
        if gap is not None and gap<2:
            risks.append("traffic")
        if wear is not None and until>wear:
            risks.append("tyres")
        if neutral and lap==box["now"]:
            risks.append("neutral")
        # A first-order comparison for one stop with a fresh tyre reset.
        offset = None
        if box["stops"]==1 and drift is not None and not rain and not neutral and not box.get("vePending"):
            remaining = laps-until
            age = plan.get("age",0)
            offset = round(max(0,drift)*(age*until + (until**2+remaining**2-laps**2)/2),2)
        rows.append(dict(code=code,lap=lap,space=gap,risks=risks,tyreCost=offset))
    if not rows:
        return result
    base = rows[0]["tyreCost"]
    for row in rows:
        row["delta"] = round(row["tyreCost"]-base,2) if base is not None else None
    # Maximum pace sacrifice at which saving one stop still breaks even.
    if box.get("savePct") and loss and service is not None and not neutral and not rain and not box.get("vePending") and (wear is None or wear>=laps):
        result["save"]=dict(percent=box["savePct"],breakEven=round((loss+(service or 0))/laps,2))
    if not limits and all(r["space"] is not None for r in rows):
        valid = [r for r in rows if not r["risks"] and r["delta"] is not None]
        if valid:
            result["preferred"]=min(valid,key=lambda r:r["delta"])["lap"]
    return result
