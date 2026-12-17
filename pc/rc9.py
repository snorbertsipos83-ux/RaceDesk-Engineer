"""PC-only telemetry decisions and opt-in preview release discovery."""
import json
import re
import urllib.request
from statistics import median
import coach


class StopWatch:
    """One warning per stop after observed motion, never from a stationary start."""
    def __init__(self):
        self.sid = self.last = self.since = None
        self.armed = False

    def update(self, sid, now, speed, active):
        if (not active or sid != self.sid or self.last is None or
                not 0 <= now-self.last <= 3 or speed is None):
            self.armed = False
            self.since = None
        elif now-self.last>1 and self.since is not None and speed>2:
            self.since=None
        self.sid, self.last = sid, now
        if not active or speed is None:
            return False
        if speed >= 35:
            self.armed = True
        if speed > 2 or not self.armed:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        if now-self.since < 3:
            return False
        self.armed = False
        return True


def history(records):
    groups = {}
    for r in records:
        if r["ido"] and r["ido"] > 0:
            groups.setdefault((r["szakasz_id"],r["datum"]),[]).append(r["ido"])
    return [dict(sid=sid,date=date,laps=len(times),best=min(times),pace=round(median(times),3))
            for (sid,date),times in list(groups.items())[:12]][::-1]


def setup(rows):
    groups = {}
    for r in rows:
        key = r.get("setup_id")
        if key and not r["trace"][0].get("excluded"):
            groups.setdefault(key,[]).append(r["ido"])
    current = rows[-1].get("setup_id")
    other = next((r.get("setup_id") for r in reversed(rows)
                  if r.get("setup_id") != current and len(groups.get(r.get("setup_id"),[])) >= 3),None)
    if other is None or len(groups.get(current,[])) < 3:
        return None
    a,b = groups[other],groups[current]
    def mad(times):
        centre = median(times)
        return median(abs(t-centre) for t in times)
    delta = median(b)-median(a)
    noise = max(.1,mad(a)+mad(b))
    return dict(a=other,b=current,n=len(a),m=len(b),delta=round(delta,3),
                noise=round(noise,3),choice=("repeat" if abs(delta)<=noise else "current" if delta<0 else "previous"))


def line_and_loss(rows, corners, length):
    """Use one real clean lap across linked turns. Never splice racing lines mid-turn."""
    clean = [r for r in rows if not r["trace"][0].get("excluded")]
    cur = rows[-1]["trace"]
    result = None
    if clean:
        best = min(clean,key=lambda r:r["ido"])
        trace = best["trace"]
        result = dict(lap=best["kor"],sid=best["szakasz_id"],time=best["ido"],
                      points=[[round(p["d"],1),round(p["x"],2),round(p["z"],2)]
                              for p in trace[::max(1,len(trace)//900)] if "x" in p and "z" in p])
    for i,c in enumerate(corners):
        d=c["apex"]
        start=max(0,d-120,(corners[i-1]["apex"]+d)/2 if i else 0)
        end=min(length-.001,d+140,(corners[i+1]["apex"]+d)/2 if i+1<len(corners) else length)
        if min(d-start,end-d)<35:
            continue
        def clean_range(m):
            if m[0]["d"]>start or m[-1]["d"]<end or coach.zavart(m,start,end,length):
                return False
            pts=[p for p in m if start-15<=p["d"]<=end+15]
            return len(pts)>6 and all(0<b["t"]-a["t"]<=.3 and 0<=b["d"]-a["d"]<22 for a,b in zip(pts,pts[1:]))
        if not clean_range(cur):
            continue
        candidates=[r for r in rows[:-1] if clean_range(r["trace"])]
        if not candidates:
            continue
        fastest=min(candidates,key=lambda r:coach._ido(r["trace"],end,length)-coach._ido(r["trace"],start,length))
        trace=fastest["trace"]
        c["benchmark"]={"lap":fastest["kor"],"sid":fastest["szakasz_id"]}
        limits=[start,d-25,d+25,end]
        diff=[coach._ido(cur,x,length)-coach._ido(trace,x,length) for x in limits]
        parts=[round(y-x,3) for x,y in zip(diff,diff[1:])]
        c["lossParts"]=parts
        c["lossTotal"]=round(sum(parts),3)
        idx=max(range(3),key=parts.__getitem__)
        if c["lossTotal"]>=.08 and parts[idx]>=.08:
            lo,hi=limits[idx:idx+2]
            def values(m):
                pts=[p for p in m if lo<=p["d"]<hi]
                if len(pts)<3:
                    return None
                return [median(p[k] for p in pts) for k in ("spd","brk","thr")]
            a,b=values(cur),values(trace)
            if a and b:
                c["evidence"]=dict(part=idx,changes=[round(x-y,1) for x,y in zip(a,b)])
    return result


REPO="snorbertsipos83-ux/RaceDesk-Engineer"


def next_release(items, version):
    match=re.fullmatch(r"3\.0\.0-rc\.(\d+)",version)
    if not match:
        return {}
    latest=int(match[1])
    out={}
    for item in items:
        tag=item.get("tag_name","")
        m=re.fullmatch(r"v3\.0\.0-rc\.(\d{1,5})",tag)
        if not m or not item.get("prerelease") or item.get("draft") or int(m[1])<=latest:
            continue
        name="RaceDesk-3.0-RC"+m[1]+".zip"
        url=f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        if any(a.get("browser_download_url")==url and a.get("size",0)>0 for a in item.get("assets",[])):
            latest=int(m[1])
            out=dict(uj=tag[1:],telepitett=True,teljes_kell=True,preview=True,telepito=url)
    return out


def check_release(version):
    with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/releases?per_page=30",timeout=6) as response:
        return next_release(json.loads(response.read(2000000)),version)
