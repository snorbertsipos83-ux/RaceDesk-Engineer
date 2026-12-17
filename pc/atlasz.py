"""LMU installed layout catalogue and measured track-edge coverage (metres)."""
from pathlib import Path
import math
import json
import re
import unicodedata
from collections import defaultdict
from statistics import median

# Package identifiers, not guessed circuit dimensions. Some branches share a name.
VENUES = (
    ("Bahrain", "bahrain|sakhir", "Bahrain Endurance Outer Paddock"),
    ("Barcelona", "barcelona|catalunya", "ELMS"),
    ("COTA", "cota|circuit of the americas", "Cota National"),
    ("Daytona", "daytona", "Daytona"),
    ("Fuji", "fuji", "Fuji FujiCl"),
    ("Imola", "imola|enzo e dino", "Imola ImolaELMS"),
    ("Indianapolis", "indianapolis", "Indianapolis_RC"),
    ("Interlagos", "interlagos|carlos pace", "Interlagos"),
    ("Laguna Seca", "laguna seca", "Laguna"),
    ("Le Mans", "le mans|sarthe", "LeMans Mulsanne"),
    ("Long Beach", "long beach", "LongBeach"),
    ("Monza", "monza", "Grande Monza"),
    ("Paul Ricard", "paul ricard|castellet", "1A 1AV2 1AV2Short 3A ELMS"),
    ("Portimão", "portimao|algarve", "Portimao PortimaoELMS"),
    ("Lusail", "lusail|losail|qatar", "Qatar QatarShort"),
    ("Road Atlanta", "road atlanta", "RoadAtlanta"),
    ("Sebring", "sebring", "School Sebring"),
    ("Silverstone", "silverstone", "ELMS International National WEC"),
    ("Spa", "spa|francorchamps", "ELMS Spa SpaEnd"),
    ("Watkins Glen", "watkins", "WatkinsGlen WatkinsGlenShort"),
)


def identify(track):
    text = unicodedata.normalize("NFKD", (track or "").casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub("[^a-z0-9]+", " ", text)
    text = text.strip()
    for name, pattern, layouts in VENUES:
        if not re.search(r"\b(" + pattern + r")\b", text):
            continue
        variants = layouts.split()
        match = variants[0] if len(variants) == 1 else None
        for token, suffix in (("short", "short"), ("classic", "cl"), ("curva grande", "grande"),
                              ("mulsanne", "mulsanne"), ("endurance", "end" if name=="Spa" else "endurance"),
                              ("elms", "elms"), ("wec", "wec"), ("school", "school"),
                              ("national", "national"), ("outer", "outer"), ("paddock", "paddock"),
                              ("international", "international"), ("1av2 short", "1av2short"),
                              ("1av2", "1av2"), ("1a", "1a"), ("3a", "3a")):
            if re.search(r"\b" + token + r"\b", text):
                found = [v for v in variants if v.lower().endswith(suffix)]
                if found:
                    match = found[0]
                    break
        defaults = {
            "bahrain international circuit":"Bahrain", "circuit of the americas":"Cota",
            "fuji international speedway":"Fuji", "fuji speedway":"Fuji",
            "autodromo internazionale enzo e dino ferrari":"Imola", "autodromo enzo e dino ferrari":"Imola",
            "circuit de la sarthe":"LeMans", "autodromo nazionale monza":"Monza",
            "algarve international circuit":"Portimao", "lusail international circuit":"Qatar",
            "sebring international raceway":"Sebring", "circuit de spa francorchamps":"Spa",
            "watkins glen international short":"WatkinsGlenShort",
        }
        match = defaults.get(text,match)
        return dict(name=name, layout=match, variants=variants)
    return {}


def measurement(distance, edge, lateral, length):
    """Use raw scoring distance, never a later extrapolated telemetry position."""
    if not all(isinstance(v, (int, float)) and math.isfinite(v)
               for v in (distance, edge, lateral, length)):
        return {}
    if not (0 <= distance < length and 1 <= abs(edge) <= 35 and abs(lateral) <= 50):
        return {}
    if lateral * edge < 0:
        return {}
    return dict(edgeD=round(distance, 2), edge=round(edge, 3), lateral=round(lateral, 3))


def coverage(rows, length):
    """One vote per lap per side per bin. Neither mirror nor fill unmeasured sides."""
    if not length or not math.isfinite(length) or not 0 < length < 100000:
        return {}
    size = 10
    bins = math.ceil(length/size)
    by_side = defaultdict(list)
    for record in rows:
        lap = defaultdict(list)
        for p in record["trace"]:
            m = measurement(p.get("edgeD"), p.get("edge"), p.get("lateral"), length)
            if m:
                i = int(m["edgeD"]//size)
                if i < bins:
                    lap[i, m["edge"] > 0].append(abs(m["edge"]))
        for key, values in lap.items():
            by_side[key].append(median(values))
    widths = []
    observed = 0
    for i in range(bins):
        a, b = by_side.get((i, False)), by_side.get((i, True))
        observed += bool(a or b)
        if a and b:
            widths.append([size*i, round(median(a)+median(b), 2), min(len(a),len(b))])
    return dict(bins=bins, step=size, observed=observed, paired=len(widths),
                repeat=sum(w[2]>=2 for w in widths), widths=widths)


def bends(trace, length):
    """Estimate direction changes in a driven line, independently of speed minima."""
    points = []
    for p in trace:
        if p.get("x") is None or p.get("z") is None:
            continue
        if not points or p["d"]-points[-1]["d"] >= 5:
            points.append(p)
    found, group = [], []

    def finish():
        if len(group) < 3:
            return
        angle = sum(v*step for _, v, step in group)
        if abs(angle) < math.radians(16):
            return
        peak, curvature, _ = max(group, key=lambda x: abs(x[1]))
        found.append(dict(start=round(group[0][0]["d"]), end=round(group[-1][0]["d"]),
                          marker=round(peak["d"]), radius=round(1/abs(curvature)),
                          flat=all(p.get("thr", 0)>=90 for p, _, _ in group)))

    # Do not wrap a discontinuity at the timing line or bridge dropouts.
    for i in range(3, len(points)-3):
        a, b, c = points[i-3], points[i], points[i+3]
        u, v = b["x"]-a["x"], b["z"]-a["z"]
        x, y = c["x"]-b["x"], c["z"]-b["z"]
        span = (c["d"]-a["d"])/2
        k = math.atan2(u*y-v*x, u*x+v*y)/span
        if not (0 <= a["d"] < c["d"] <= length and span <= 32 and
                0.6*span < math.hypot(u,v) < 1.4*span and 0.6*span < math.hypot(x,y) < 1.4*span):
            k = 0
        if group and (abs(k)<0.0025 or group[-1][1]*k<0):
            finish()
            group = []
        if abs(k)>=0.0025:
            group.append((b,k,b["d"]-points[i-1]["d"]))
    finish()
    return found


def identity(game, track, length):
    venue = identify(track)
    return json.dumps([game, track, venue.get("layout"), round(length,1)],ensure_ascii=False)


def store_edges(archive, key, rows, length):
    """Incremental, per-side lap medians. Keep the latest 21 observations per bin."""
    if not archive or not rows or not 0 < length < 100000:
        return {}
    name = "edges3:"+key
    with archive.lock:
        row=archive.db.execute("SELECT ertek FROM meta WHERE kulcs=?", (name,)).fetchone()
    model=json.loads(row[0]) if row else dict(grid={},last=[-1,-1])
    grid=model["grid"]
    dirty=False
    for lap in sorted(rows,key=lambda x:(x["szakasz_id"],x["kor"])):
        stamp=[lap["szakasz_id"],lap["kor"]]
        if stamp<=model["last"]:
            continue
        buckets=defaultdict(list)
        for p in lap["trace"]:
            if "edge" not in p:
                continue
            m=measurement(p.get("edgeD"),p["edge"],p.get("lateral"),length)
            if m:
                i=int(m["edgeD"]//10)
                if i<math.ceil(length/10):
                    buckets[i,int(m["edge"]>0)].append(abs(m["edge"]))
        if buckets:
            for (i,side),seq in buckets.items():
                samples=grid.setdefault(str(i),[[],[]])[side]
                samples.append(round(median(seq),3))
                del samples[:-21]
            model["last"]=stamp
            dirty=True
    if dirty:
        payload=json.dumps(model,separators=(",",":"),allow_nan=False)
        with archive.lock:
            archive.db.execute("INSERT OR REPLACE INTO meta(kulcs,ertek) VALUES (?,?)",(name,payload))
            archive.db.commit()
    widths=[[int(i)*10,round(median(a)+median(b),2),min(len(a),len(b))]
            for i,(a,b) in grid.items() if a and b]
    return dict(bins=math.ceil(length/10),step=10,observed=len(grid),paired=len(widths),
                repeat=sum(w[2]>=2 for w in widths),widths=sorted(widths))


def match_turns(data, track, length):
    """Match only the same named LMU layout. Fractional markers are approximate."""
    if not isinstance(data,dict) or not isinstance(data.get("turn"),list) or not 1<=len(data["turn"])<=150:
        return []
    raw=data.get("length")
    if not 100<=length<=100000 or not isinstance(raw,(int,float)) or not math.isfinite(raw) or abs(length-raw)>length*.025:
        return []
    source=identify(data.get("name")) if isinstance(data.get("name"),str) else {}
    target=identify(track)
    exact = data.get("name")==track and bool(track)
    if not exact and (not source.get("layout") or source.get("layout")!=target.get("layout") or source.get("name")!=target.get("name")):
        return []
    result=[]
    for turn in data["turn"]:
        if not isinstance(turn,dict):
            return []
        values=[turn.get(k) for k in ("start","marker","end")]
        if not all(type(v) in (float,int) and 0<=v<=1 for v in values):
            return []
        start,marker,end=[round(v*length) for v in values]
        wraps = start>.9*length and end<.2*length and (marker>=start or marker<=end)
        if not (wraps or start<=marker<=end) or (result and marker<result[-1]["marker"]):
            return []
        name=turn.get("name")
        if isinstance(name,str) and not re.fullmatch(r"[\w .–,/()'’&+-]{0,60}",name):
            return []
        result.append(dict(number=str(turn.get("number",len(result)+1))[:6],
                           name=name[:60] if isinstance(name,str) else "",
                           start=start,marker=marker,end=end))
    return result


def contains(turn,d):
    if turn["start"]>turn["end"]:
        return d>=turn["start"] or d<=turn["end"]
    return turn["start"]<=d<=turn["end"]


def local_pack(folder,track,length):
    """Optional personal LMU data, outside the application and update manifest."""
    path=Path(folder)/"lovely-lmu.json"
    try:
        if not path.is_file() or path.stat().st_size>1000000:
            return []
        rows=json.loads(path.read_text(encoding="utf-8-sig"))["data"]
        matches=[]
        for name,metres,source,items in rows:
            valid=[]
            for n,label,start,mid,end in items:
                item=dict(number=n,name=label,start=start,marker=mid,end=end)
                if match_turns(dict(name=name,length=metres,turn=[item]),track,length):
                    valid.append(item)
            if valid:
                turns=match_turns(dict(name=name,length=metres,turn=valid),track,length)
                if turns:
                    matches.append(turns)
        return matches[0] if len(matches)==1 else []
    except (OSError,ValueError,TypeError,KeyError):
        return []
