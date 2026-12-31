"""Read-only LMU vehicle lookup. Python 3.12. Run directly for a JSON report."""
import json, re, http.client, os, time, zipfile, functools
from pathlib import Path, PureWindowsPath

ROOT = Path(os.environ.get("RACEDESK_LMU", r"C:\Program Files (x86)\Steam\steamapps\common\Le Mans Ultimate"))
_catalog = {}
_next = 0

@functools.lru_cache(maxsize=1)
def thumbnails():
    images = {}
    with zipfile.ZipFile(ROOT/"Bin/UI.zip") as archive:
        for item in archive.infolist():
            path = item.filename.replace(chr(92), "/")
            hit = re.fullmatch(r"start/images/cars/FrontThumbnail/([^/]+)_frontAngle\.webp", path, re.I)
            if hit and item.file_size <= 150000:
                data = archive.read(item)
                if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
                    images[hit[1].upper()] = data
    return images

def preview(cid, veh):
    if not re.fullmatch("[0-9a-f]{40}", cid):
        return None
    try:
        image = thumbnails().get(veh.upper())
        if image:
            return b"RDL1"+cid.encode("ascii")+image
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return None

def fetch(path):
    conn = http.client.HTTPConnection("127.0.0.1", 6397, timeout=3)
    try:
        conn.request("GET", "/rest/" + path)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"LMU {path}: HTTP {response.status}")
        data = json.loads(response.read(8_000_000))
        if not isinstance(data, list):
            raise ValueError(path)
        return data
    finally:
        conn.close()

def paints(root):
    # Only use the latest trace and an explicit assignment paired with a vehicle load.
    result, pending = {}, {}
    try:
        trace = max((root/"UserData/Log").glob("trace*.txt"), key=lambda p:p.stat().st_mtime)
        with trace.open("rb") as f:
            f.seek(max(0, trace.stat().st_size-8_000_000))
            for line in f:
                if b"Setting paintblob" in line:
                    m = re.search(rb"Setting paintblob ([a-fA-F0-9]{24}) for slot (\d+)", line)
                    if m:
                        pending[int(m[2])] = m[1].decode()
                elif b"Loading driver" in line:
                    m = re.search(rb'in slot (\d+),.*vehicle "([^"]+)\.veh"', line, re.I)
                    if m:
                        slot = int(m[1])
                        result[slot] = (m[2].decode(errors="replace").upper(), pending.pop(slot, ""))
    except (OSError, ValueError):
        return {}
    return result

def resolve(grid, catalog, root=ROOT):
    paint = paints(root)
    rows = {}
    for entry in grid:
        if not isinstance(entry,dict) or not str(entry.get("slotID")).isdigit():
            continue
        slot = int(entry["slotID"])
        cid = str(entry.get("carId") or "")
        veh = str(entry.get("vehicleFilename") or "").upper().removesuffix(".VEH")
        car = catalog.get(cid,{})
        if car and PureWindowsPath(car["vehFile"]).stem.upper() != veh:
            car = {}
        ref, blob = paint.get(slot, ("",""))
        if not veh or ref != veh:
            blob = ""
        num = str(entry.get("carNumber","")).strip().lstrip("#")
        if not re.fullmatch("[0-9]{1,4}",num):
            num = ""
        rows[slot] = dict(slotID=slot, num=num, carId=cid, vehicleFilename=veh,
            model=car.get("fullPathTree","").split(",")[-1].strip(),
            manufacturer=car.get("manufacturer",""), variant=car.get("displayName") or
            car.get("displayProperties",{}).get("displayName",""),
            paintBlobId=blob, cachePresent=bool(blob and (root/"UserData/CustomLiveryCache"/(blob+".mas")).is_file()),
            paintKey=("paint:"+blob if blob else "catalog:"+cid if car and not veh.startswith("397_") else ""),
            matched=bool(car))
    return rows

def live():
    global _catalog, _next
    if time.monotonic() >= _next:
        try:
            _catalog = {x["id"]:x for x in fetch("race/car")}
            _next = time.monotonic()+300
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            _next = time.monotonic()+30
    grid = fetch("watch/standings")
    return grid, resolve(grid, _catalog)

if __name__ == "__main__":
    print(json.dumps(list(live()[1].values()), indent=2))
