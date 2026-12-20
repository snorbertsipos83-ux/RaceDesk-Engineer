"""A program fájljainak összeállítása a telepítőhöz és a frissítési jegyzék (frissites.json) elkészítése.

  python app_csomag.py <pc mappa> <cél app mappa> <jegyzék kimenet> <commit> <indító verzió>

A jegyzék minden fájl SHA-256 lenyomatát tartalmazza; a telepített program ebből látja, mely fájljai változtak,
és csak azokat tölti le (a GitHubról, a commit pontos állapotából – ott a tartalom már nem változhat)."""
import hashlib
import json
import os
import re
import shutil
import sys

REPO = "snorbertsipos83-ux/RaceDesk-Engineer"
KIHAGY_MAPPA = {"__pycache__", "RaceDesk_adatok", "PitWall_adatok", "build", "dist"}
KIHAGY_VEG = (".pyc", ".bat", ".spec", ".log")


def app_fajlok(pc):
    """A pc mappából a programhoz tartozó fájlok (relatív utak, / elválasztóval)."""
    ki = []
    for gyoker, mappak, fajlok in os.walk(pc):
        mappak[:] = sorted(m for m in mappak if m not in KIHAGY_MAPPA and not m.startswith("."))
        for f in sorted(fajlok):
            if f.endswith(KIHAGY_VEG) or f.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(gyoker, f), pc).replace(os.sep, "/")
            if "/" not in rel and not rel.endswith(".py"):
                continue          # a gyökérben csak a .py fájlok (a web/ alatt minden)
            if "/" in rel and rel.split("/")[0] not in ("gyari","web"):
                continue
            if f.lower() in ("lovely-lmu.json","beallitasok.json","config.json","secrets.json","settings.json") or f.lower().endswith((".sqlite",".sqlite3",".db",".zip",".pem",".key",".env",".jsonl")):
                raise ValueError("Személyes adat gyanúja: "+rel)
            if os.path.islink(os.path.join(gyoker,f)):
                raise ValueError("Hivatkozás a csomagban: "+rel)
            ki.append(rel)
    return ki


def lenyomat(ut):
    h = hashlib.sha256()
    with open(ut, "rb") as f:
        for d in iter(lambda: f.read(65536), b""):
            h.update(d)
    return h.hexdigest()


def main():
    pc, cel, jegyzek, commit, indito = sys.argv[1:6]
    verzio = re.search(r'^VERZIO = "([^"]+)"', open(os.path.join(pc, "pitwall.py"), encoding="utf-8").read(), re.M).group(1)
    shutil.rmtree(cel, ignore_errors=True)
    fajlok = {}
    for rel in app_fajlok(pc):
        forras = os.path.join(pc, rel)
        hova = os.path.join(cel, rel)
        os.makedirs(os.path.dirname(hova), exist_ok=True)
        shutil.copy2(forras, hova)
        fajlok[rel] = {"sha256": lenyomat(forras), "meret": os.path.getsize(forras)}
    adat = {"verzio": verzio, "indito_min": int(indito), "commit": commit,
            "forras": f"https://raw.githubusercontent.com/{REPO}/{commit}/pc/",
            "telepito": f"https://github.com/{REPO}/releases/download/app/RaceDesk-Engineer-Setup.exe",
            "fajlok": fajlok}
    with open(jegyzek, "w", encoding="utf-8") as f:
        json.dump(adat, f, indent=1, ensure_ascii=False)
    print(f"verzió {verzio}, {len(fajlok)} fájl, {sum(v['meret'] for v in fajlok.values()) // 1024} KB")


if __name__ == "__main__":
    main()
