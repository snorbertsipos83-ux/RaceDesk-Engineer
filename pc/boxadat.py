"""A játék saját boxidő-becslése és gumikészlete (LMU REST, csak olvasás) a kijelzőknek és a mérnöknek."""
import math

TETELEK = ("fuel", "ve", "tires", "brakes", "brakeDucts", "damage", "driverSwap", "penalties")


def _szam(x, also=0, felso=3600):
    return type(x) in (int, float) and math.isfinite(x) and also <= x <= felso


def becsles(nyers):
    """/rest/strategy/pitstop-estimate → {"total": mp, "items": {tétel: mp}}; a tételek a boxmenü mostani beállítása szerintiek.
    A játék a párhuzamosan végzett munkákat maga vonja össze, ezért az összeg nem a tételek összege."""
    if not isinstance(nyers, dict) or not _szam(nyers.get("total")):
        return None
    return {"total": round(nyers["total"], 1),
            "items": {k: round(nyers[k], 1) for k in TETELEK if _szam(nyers.get(k), .05)}}


def gumik(nyers):
    """/rest/garage/UIScreen/TireManagement → a készlet: hány új abroncs van még, mi van fent, és milyen használtak vannak.
    {"new", "max", "compounds": [felrakható új keverékek], "fitted": keverék, "used": [[keverék, állapot %] kerekenként]}"""
    if not isinstance(nyers, dict):
        return None
    keszlet, valaszt = nyers.get("tireInventory"), nyers.get("tireInvGarageOptions")
    if not isinstance(keszlet, dict) or not _szam(keszlet.get("newTires"), 0, 1000):
        return None
    k = (nyers.get("optimalCompoundConditions") or {}).get("compounds")
    nevek = [str(e.get("type") or "")[:20] for e in k if isinstance(e, dict)] if isinstance(k, list) else []

    def nev(e):
        i = e.get("compoundIndex")
        return nevek[i] if type(i) is int and 0 <= i < len(nevek) else ""
    lista = valaszt.get("tireOptions") if isinstance(valaszt, dict) else None
    kerekek = [[e for e in l if isinstance(e, dict)] if isinstance(l, list) else [] for l in lista] if isinstance(lista, list) else []
    ki = {"new": int(keszlet["newTires"]), "compounds": [], "fitted": "", "used": []}
    m = keszlet.get("maxAvailableTires")
    ki["max"] = int(m) if _szam(m, 1, 1000) else None
    for l in kerekek[:4]:
        hasznalt = []
        for e in l:
            if e.get("type") == 2:                       # ami most az autón van
                ki["fitted"] = ki["fitted"] or nev(e)
            elif e.get("isUsed"):
                if _szam(e.get("wearValue"), 0, 100):
                    hasznalt.append([nev(e), round(e["wearValue"])])
            elif nev(e) and nev(e) not in ki["compounds"]:
                ki["compounds"].append(nev(e))
        ki["used"].append(sorted(hasznalt, key=lambda x: -x[1])[:12])
    return ki
