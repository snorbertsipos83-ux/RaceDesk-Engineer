"""Read local LMU layout data on demand. No game files are written or distributed."""
import math
import re
import zlib
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
from statistics import median

import lmu_telemetria


def parse(raw):
    names = re.findall(rb"(?im)^definepath=([^\r\n]+)", raw)
    idx = [n.strip().upper() for n in names].index(b"FASTEST")
    path = b"wp_pathinfo2=(" + str(idx).encode() + b","
    points = []
    for block in raw.split(b"wp_pos=(")[1:]:
        if b"wp_branchID=(0)" not in block:
            continue
        def values(marker):
            parts = block.split(marker, 1)[1] if marker else block
            return list(map(float, parts.split(b")", 1)[0].split(b",")))
        x, _, z = values(None)
        dx, _, dz = values(b"wp_perp=(")
        left, right = values(b"wp_width=(")[:2]
        d = values(b"wp_score=(")[1]
        offset = values(path)[0]
        pt = (d, x, z, dx, dz, left, right, offset)
        if not (all(map(math.isfinite, pt)) and .8 < math.hypot(dx,dz) < 1.1
                and 2 < left+right < 100 and max(abs(left),abs(right)) < 100 and abs(offset) < 100):
            raise ValueError("invalid layout point")
        points.append(pt)
    return sorted(points)


@lru_cache(maxsize=5)
def load(file, modified):
    if file.stat().st_size > 128*1024*1024:
        return []
    raw = file.read_bytes()
    for hit in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", raw):
        i = hit.start()
        try:
            stream = zlib.decompressobj()
            part = stream.decompress(memoryview(raw)[i:i+8000000], 24000000)
            if stream.eof and b"wp_pos=(" in part and b"definepath=FASTEST" in part:
                return parse(part)
        except zlib.error:
            continue
    return []


def interpolate(points, d):
    i = bisect_left(points, (d,))
    if i == 0 or i == len(points):
        return None
    a, b = points[i-1:i+1]
    gap = b[0]-a[0]
    if not 0 < gap < 18:
        return None
    return [x+(y-x)*(d-a[0])/gap for x,y in zip(a,b)]


def offset(point, sample):
    _, x,z,dx,dz,_,_,ai = point
    rx,rz = sample[1]-x,sample[2]-z
    if abs(rx*dz-rz*dx)>6:
        return None
    return (rx*dx+rz*dz)/(dx*dx+dz*dz)-ai


def matches(points, road):
    samples = road["current"]
    if len(points)<100 or len(samples)<40 or abs(points[-1][0]-road["length"])>18:
        return False
    if points[0][0]>15 or any(not 0<b[0]-a[0]<18 for a,b in zip(points,points[1:])):
        return False
    check = samples[::max(1,len(samples)//100)]
    good = 0
    for sample in check:
        pt = interpolate(points,sample[0])
        if pt and offset(pt,sample) is not None and math.hypot(sample[1]-pt[1],sample[2]-pt[2])<max(pt[5:7])+3:
            good += 1
    return good >= .92*len(check)


def compare(points,road):
    def measure(samples,lo,hi):
        vals=[]
        for sample in samples:
            if lo <= sample[0] <= hi:
                pt=interpolate(points,sample[0])
                diff=offset(pt,sample) if pt else None
                if diff is not None:
                    vals.append(abs(diff))
        return round(median(vals),2) if len(vals)>=3 else None
    same_lap = road["current"] == road["ref"]
    for sample in road["current"]:
        pt=interpolate(points,sample[0])
        value=offset(pt,sample) if pt else None
        if value is not None:
            sample[7:]=[round(value,2),round(pt[5]+pt[6],1)]
    for corner in road["corners"]:
        d=corner["apex"]
        pt=interpolate(points,d)
        if not pt:
            continue
        corner["roadWidth"]=round(pt[5]+pt[6],1)
        for phase,(a,b) in zip(corner.get("phases",[]),[(-100,-30),(-30,30),(30,130)]):
            if phase.get("lap") and phase.get("ref") and not same_lap:
                phase["toAI"]=[measure(road[key],d+a,d+b) for key in ("current","ref")]
    return geometry(points)


def geometry(points):
    return [[round(d,1),round(x+dx*k,2),round(z+dz*k,2),
             round(x-dx*l,2),round(z-dz*l,2),round(x+dx*r,2),round(z+dz*r,2)]
            for d,x,z,dx,dz,l,r,k in points]


def preview(venue, length):
    """Provide static geometry only; never use the AI path as a measured lap."""
    if not venue or not length or not math.isfinite(length) or length<=0:
        return {}
    try:
        root=lmu_telemetria.lmu_mappa()
        if not root:
            return {}
        layouts=[venue["layout"]] if venue.get("layout") else venue["variants"]
        candidates=[]
        for name in layouts:
            for file in (Path(root)/"Installed"/"Locations").glob("*/*/layout"+name+".mas"):
                pts=load(file,file.stat().st_mtime_ns)
                if (len(pts)>=100 and abs(pts[-1][0]-length)<=18 and abs(pts[0][0])<=15
                        and all(0<b[0]-a[0]<18 for a,b in zip(pts,pts[1:]))):
                    candidates.append((name,pts))
        if len(candidates)!=1:
            return {}
        name,pts=candidates[0]
        return dict(aiLine=geometry(pts),aiLayout=name,length=length,preview=True,
                    revision="layout:"+name+":"+str(round(length,1)),corners=[])
    except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError):
        return {}


def attach(road,venue):
    if not venue or not road or not road.get("current"):
        return
    try:
        root=lmu_telemetria.lmu_mappa()
        if not root:
            return
        layouts=[venue["layout"]] if venue.get("layout") else venue["variants"]
        candidates=[]
        for name in layouts:
            for file in (Path(root)/"Installed"/"Locations").glob("*/*/layout"+name+".mas"):
                pts=load(file,file.stat().st_mtime_ns)
                if matches(pts,road):
                    candidates.append((name,pts))
        if len(candidates)==1:
            name,pts=candidates[0]
            road["aiLine"]=compare(pts,road)
            road["aiLayout"]=name
    except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError):
        # A missing or unrecognised layout must not interrupt normal lap review.
        return
