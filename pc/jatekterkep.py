"""A pálya teljes rajza és boxutcája magából a játékból (LMU REST, csak olvasás), vezetés nélkül.

A játék kb. 5 méterenként ad pontokat: a 0-s típus a pálya, az 1-es a boxutca, a többi a boxállások (ezek nem kellenek).
A pontok koordinátái ugyanazok, mint az autóké, de a sor nem a célvonalnál kezdődik – ezért a körön belüli távolságot
az autók ismert helyéből és távolságából igazítjuk hozzá."""
import math
import re

LEPES = 10.0          # a kijelzőkre küldött pontok távolsága (m)


def _hossz(p):
    s = [0.0]
    for a, b in zip(p, p[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return s


def _ritkit(p):
    ki = []
    for i, q in enumerate(p):
        if not ki or i == len(p) - 1 or math.hypot(q[0] - ki[-1][0], q[1] - ki[-1][1]) >= LEPES - .5:
            ki.append([round(q[0], 1), round(q[1], 1)])
    return ki


def elemez(nyers, hossz):
    """A játék válasza → {"vonal", "s", "kor", "box"}; None, ha nem értelmes, vagy nem ennek a pályának a hossza."""
    if not isinstance(nyers, list) or not 50 <= len(nyers) <= 20000:
        return None
    sor = {0: [], 1: []}
    for e in nyers:
        if not isinstance(e, dict) or e.get("type") not in sor:
            continue
        x, z = e.get("x"), e.get("z")
        if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 50000 for v in (x, z)):
            return None
        sor[e["type"]].append((x, z))
    v = sor[0]
    if len(v) < 50:
        return None
    s = _hossz(v)
    zaras = math.hypot(v[0][0] - v[-1][0], v[0][1] - v[-1][1])
    kor = s[-1] + zaras
    if zaras > 60 or max(b - a for a, b in zip(s, s[1:])) > 60 or abs(kor - hossz) > max(60.0, .08 * hossz):
        return None
    # az első összefüggő darab a boxutca; ugrás után (több amerikai pályán) már mellékutak, kiállók jönnek
    b = sor[1]
    vege = next((i + 1 for i, (p, q) in enumerate(zip(b, b[1:])) if math.dist(p, q) > 25), len(b))
    box = _ritkit(b[:vege]) if vege > 20 else []
    return {"vonal": v, "s": s, "kor": kor, "box": box}


def valaszt(palyak, nev, hossz):
    """A pályalistából a mostani pálya azonosítója (név és hossz alapján); None, ha nem egyértelmű, hogy melyik."""
    def tiszta(x):
        return re.sub(r"\s+\d+(\.\d+)+$", "", str(x or "")).strip().lower()
    jo = []
    for p in palyak if isinstance(palyak, list) else []:
        if not isinstance(p, dict) or not re.fullmatch(r"[0-9a-fA-F]{8,64}", str(p.get("id") or "")):
            continue
        try:
            elter = abs(float(p.get("length")) * 1000 - hossz)
        except (TypeError, ValueError):
            continue
        nevek = [tiszta(p.get("name")), tiszta(p.get("shortName"))]
        if nev and tiszta(nev) in nevek and elter <= max(100.0, .04 * hossz):
            jo.append((nevek.index(tiszta(nev)), elter, len(jo), p["id"]))
    return min(jo)[3] if jo else None


class Terkep:
    def __init__(self, adat, hossz):
        self.adat, self.hossz = adat, hossz
        self.eltolas = None      # a játék pontsorának eleje ennyi méterre van a célvonal után
        self.hiba = None         # az autók és a vonal medián távolsága (m)
        self.palya = None        # a kész rajz: [[x, z, körön belüli távolság], …]
        self.rossz = False       # tiszta köradatok szerint nem ez a pálya: többet nem használjuk
        self.biztos = False      # elég tiszta pontból igazítva: több igazítás nem kell
        self.korvonal = _ritkit(adat["vonal"] + adat["vonal"][:1])

    def igazit(self, pontok, tiszta=False):
        """pontok: [[x, z, körön belüli távolság], …] az autókról (tiszta: pályán, rendes tempóban mért pontok).
        True, ha a rajz illeszkedik rájuk."""
        if not pontok:
            return self.palya is not None
        v, s, kor = self.adat["vonal"], self.adat["s"], self.adat["kor"]
        pontok = pontok[::max(1, len(pontok) // 60)]
        tav, sz, cz = [], 0.0, 0.0
        for x, z, d in pontok:
            t, i = min((math.hypot(q[0] - x, q[1] - z), i) for i, q in enumerate(v))
            tav.append(t)
            if t <= 60:
                a = (d / self.hossz - s[i] / kor) * 2 * math.pi
                sz, cz = sz + math.sin(a), cz + math.cos(a)
        self.hiba = sorted(tav)[len(tav) // 2]
        n = sum(t <= 60 for t in tav)
        # rossz pálya (a pontok messze vannak) vagy fordított irány (az eltolások szétszórtak): nem használjuk
        if self.hiba > (25 if tiszta else 60) or math.hypot(sz, cz) < .9 * n:
            self.eltolas = self.palya = None
            self.rossz = tiszta and len(pontok) >= 10
            return False
        self.biztos = tiszta and len(pontok) >= 40
        self.eltolas = math.atan2(sz, cz) / 2 / math.pi % 1 * self.hossz
        sor = sorted([round((self.eltolas + t / kor * self.hossz) % self.hossz, 1), x, z] for (x, z), t in zip(v, s))
        ki = []
        for d, x, z in sor:
            if not ki or d - ki[-1][2] >= LEPES - .5:
                ki.append([round(x, 1), round(z, 1), d])
        self.palya = ki
        return True
