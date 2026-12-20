"""
Műholdkép a pálya alá (Időjárás fül).

1) A pálya valódi körvonalát az OpenStreetMap-ből kérjük le (Overpass API, highway=raceway).
2) A játék pályarajzát (méterben) merev transzformációval (forgatás + eltolás, szükség esetén tükrözés)
   ráillesztjük (ICP: iteratív legközelebbi pont), mert a játék koordinátái valódi méterek.
3) Az Esri World Imagery csempéket a PC tölti le és adja tovább (/muhold/z/x/y), így a tévének és a
   telefonnak nem kell külön internet, és a gyorsítótár miatt csak egyszer kell letölteni.
Az eredményt pályánként elmentjük (RaceDesk_adatok/muhold_<pálya>.json).
"""
import json
import math
import os
import re
import threading
import urllib.parse
import urllib.request

OVERPASS = os.environ.get("RACEDESK_OVERPASS", "https://overpass-api.de/api/interpreter")
CSEMPE = os.environ.get("RACEDESK_TILES", "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}")
TERKEP = os.environ.get("RACEDESK_MAP_TILES", "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}")
UA = {"User-Agent": "RaceDesk-Engineer/2 (sim racing pit wall)"}

# pályák közelítő középpontja (lat, lon, keresési sugár m)
PALYAK = [
    (r"daytona", 29.1852, -81.0705, 2500), (r"sebring", 27.4547, -81.3483, 2500), (r"sarthe|le ?mans", 47.9290, 0.2110, 7500),
    (r"spa", 50.4372, 5.9714, 3000), (r"monza", 45.6156, 9.2811, 2500), (r"portim", 37.2270, -8.6267, 2000),
    (r"fuji", 35.3717, 138.9271, 2500), (r"bahrain|sakhir", 26.0325, 50.5106, 2500), (r"imola|enzo e dino", 44.3439, 11.7167, 2500),
    (r"americas|cota", 30.1328, -97.6411, 2500), (r"interlagos|carlos pace", -23.7036, -46.6997, 2000),
    (r"lusail|losail|qatar", 25.4900, 51.4542, 2500), (r"ricard|castellet", 43.2506, 5.7917, 3000),
    (r"silverstone", 52.0786, -1.0169, 3000), (r"catalunya|barcelona", 41.5700, 2.2611, 2500),
    (r"indianapolis", 39.7950, -86.2347, 2500), (r"watkins", 42.3369, -76.9272, 2500),
]


def palya_kozep(nev):
    for minta, lat, lon, r in PALYAK:
        if re.search(minta, nev or "", re.I):
            return lat, lon, r
    return None


def enu(lat, lon, lat0, lon0):
    """Földrajzi koordináta → helyi méter (kelet, észak) a középpont körül."""
    k = 111320.0
    return (lon - lon0) * k * math.cos(math.radians(lat0)), (lat - lat0) * 110540.0


def osm_pontok(lat0, lon0, r):
    q = f'[out:json][timeout:25];way(around:{r},{lat0},{lon0})["highway"="raceway"];(._;>;);out body;'
    req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": q}).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=40) as v:
        d = json.loads(v.read().decode("utf-8"))
    csp = {e["id"]: (e["lat"], e["lon"]) for e in d.get("elements", []) if e["type"] == "node"}
    pts = []
    for e in d.get("elements", []):
        if e["type"] != "way":
            continue
        lanc = [enu(*csp[n], lat0, lon0) for n in e.get("nodes", []) if n in csp]
        for (x1, y1), (x2, y2) in zip(lanc, lanc[1:]):
            h = math.hypot(x2 - x1, y2 - y1)
            n = max(1, int(h / 6))
            for i in range(n):
                t = i / n
                pts.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    return pts


def osm_utak(lat0, lon0, r):
    """A pálya OSM-vonalai külön vonalláncként (kelet, észak méterben) – a vezetővonalhoz."""
    q = f'[out:json][timeout:25];way(around:{r},{lat0},{lon0})["highway"="raceway"];(._;>;);out body;'
    req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": q}).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=40) as v:
        d = json.loads(v.read().decode("utf-8"))
    csp = {e["id"]: (e["lat"], e["lon"]) for e in d.get("elements", []) if e["type"] == "node"}
    utak = []
    for e in d.get("elements", []):
        if e["type"] == "way":
            lanc = [enu(*csp[n], lat0, lon0) for n in e.get("nodes", []) if n in csp]
            if len(lanc) >= 2:
                utak.append([[round(x, 1), round(y, 1)] for x, y in lanc])
    return utak


def utak_pontok(utak):
    """Vonalláncokból sűrű pontfelhő (6 m-enként) az illesztéshez."""
    pts = []
    for lanc in utak:
        for (x1, y1), (x2, y2) in zip(lanc, lanc[1:]):
            n = max(1, int(math.hypot(x2 - x1, y2 - y1) / 6))
            for i in range(n):
                t = i / n
                pts.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    return pts


def vissza(M, e, n):
    """(kelet, észak) → játék (x, z) az illesztés inverzével."""
    a, b, c, d, tx, ty = M
    det = a * d - b * c or 1.0
    u, v = e - tx, n - ty
    return (d * u - b * v) / det, (-c * u + a * v) / det


class Racs:
    """Egyszerű rácsos szomszédkeresés (numpy nélkül)."""
    def __init__(self, pts, cella=25.0):
        self.c = cella
        self.g = {}
        for p in pts:
            self.g.setdefault((int(p[0] // cella), int(p[1] // cella)), []).append(p)

    def legkozelebb(self, x, y, maxr=4):
        cx, cy = int(x // self.c), int(y // self.c)
        best, bd = None, 1e18
        for r in range(maxr + 1):
            for i in range(cx - r, cx + r + 1):
                for j in range(cy - r, cy + r + 1):
                    if r and abs(i - cx) != r and abs(j - cy) != r:
                        continue
                    for p in self.g.get((i, j), ()):
                        d = (p[0] - x) ** 2 + (p[1] - y) ** 2
                        if d < bd:
                            bd, best = d, p
            if best is not None and math.sqrt(bd) < r * self.c:
                break
        return best, math.sqrt(bd) if best else 1e9


def _illeszt(jat, racs, theta, tukor, t0, iter_=30):
    """Merev ICP: jat (játék x,z) → (kelet, észak). Visszaad: (hiba_medián, a,b,c,d,tx,ty)."""
    s = -1.0 if tukor else 1.0
    ct, st = math.cos(theta), math.sin(theta)
    tx, ty = t0
    for _ in range(iter_):
        # aktuális transzformáció: [e,n] = R * [x, s*z] + t
        par = []
        for x, z in jat:
            zx = s * z
            e, n = ct * x - st * zx + tx, st * x + ct * zx + ty
            p, d = racs.legkozelebb(e, n)
            if p is not None:
                par.append((x, zx, p[0], p[1], d))
        if len(par) < 10:
            return 1e9, None
        par.sort(key=lambda q: q[4])
        par = par[: int(len(par) * 0.8)]            # a 20% legrosszabbat (boxutca, más layout) kihagyjuk
        mx = sum(q[0] for q in par) / len(par); my = sum(q[1] for q in par) / len(par)
        qx = sum(q[2] for q in par) / len(par); qy = sum(q[3] for q in par) / len(par)
        sxx = sum((q[0] - mx) * (q[2] - qx) + (q[1] - my) * (q[3] - qy) for q in par)
        sxy = sum((q[0] - mx) * (q[3] - qy) - (q[1] - my) * (q[2] - qx) for q in par)
        th = math.atan2(sxy, sxx)
        ct, st = math.cos(th), math.sin(th)
        tx, ty = qx - (ct * mx - st * my), qy - (st * mx + ct * my)
    hibak = sorted(q[4] for q in par)
    return hibak[len(hibak) // 2], (ct, -st * s, st, ct * s, tx, ty)


def illesztes(jatek_pontok, osm):
    """A legjobb merev illesztés több kezdő szögből, tükrözéssel és anélkül."""
    if len(jatek_pontok) < 20 or len(osm) < 20:
        return None
    lepes = max(1, len(jatek_pontok) // 220)
    jat = [(p[0], p[1]) for p in jatek_pontok[::lepes]]
    racs = Racs(osm)
    jx = sum(p[0] for p in jat) / len(jat); jz = sum(p[1] for p in jat) / len(jat)
    ox = sum(p[0] for p in osm) / len(osm); oy = sum(p[1] for p in osm) / len(osm)
    legjobb = (1e9, None)
    for tukor in (False, True):
        s = -1.0 if tukor else 1.0
        for k in range(24):
            th = k * math.pi / 12
            ct, st = math.cos(th), math.sin(th)
            t0 = (ox - (ct * jx - st * s * jz), oy - (st * jx + ct * s * jz))
            h, m = _illeszt(jat, racs, th, tukor, t0, iter_=12)
            if h < legjobb[0]:
                legjobb = (h, m, th, tukor, t0)
    if legjobb[1] is None:
        return None
    # finomítás a legjobb kezdőpontból
    m = legjobb[1]
    th = math.atan2(m[2], m[0])
    h, m = _illeszt(jat, racs, th, legjobb[3], (m[4], m[5]), iter_=40)
    return h, m


def _mind_hiba(jat, racs, M):
    """Az összes (nem csak a legjobb 80%) játékpont távolságának mediánja az OSM-vonaltól."""
    a, b, c, d, tx, ty = M
    hib = []
    for x, z in jat:
        _, h = racs.legkozelebb(a * x + b * z + tx, c * x + d * z + ty)
        hib.append(h if h is not None else 1e4)
    hib.sort()
    return hib[len(hib) // 2] if hib else 1e9


def illesztes_reszleges(jatek_pontok, osm):
    """Illesztés, amikor a játék rajza még csak a pálya egy része: a részlet súlypontját sok
    lehetséges OSM-helyre is próbáljuk (nem csak a teljes pálya súlypontjára), durván, majd a
    legjobbakat finomítjuk. Az összes pont mediánja dönt, hogy egy részletes egyezés ne csaljon."""
    if len(jatek_pontok) < 20 or len(osm) < 20:
        return None
    jat = [(p[0], p[1]) for p in jatek_pontok[::max(1, len(jatek_pontok) // 80)]]
    racs = Racs(osm)
    jx = sum(p[0] for p in jat) / len(jat); jz = sum(p[1] for p in jat) / len(jat)
    jelolt = osm[::max(1, len(osm) // 24)]
    ox = sum(p[0] for p in osm) / len(osm); oy = sum(p[1] for p in osm) / len(osm)
    # a részlet súlypontja a pálya belseje felé esik: a jelöltek a vonal és a középpont között
    celok = [(q[0] * w + ox * (1 - w), q[1] * w + oy * (1 - w)) for q in jelolt for w in (1.0, 0.6)]
    durva = []
    for tukor in (False, True):
        sgn = -1.0 if tukor else 1.0
        for k in range(12):
            th = k * math.pi / 6
            ct, st = math.cos(th), math.sin(th)
            for cx, cy in celok:
                t0 = (cx - (ct * jx - st * sgn * jz), cy - (st * jx + ct * sgn * jz))
                h, m = _illeszt(jat, racs, th, tukor, t0, iter_=5)
                if m is not None and h < 60:
                    durva.append((_mind_hiba(jat, racs, m), th, tukor, (m[4], m[5]), m))
    durva.sort(key=lambda q: q[0])
    legjobb = None
    for h, th, tukor, t0, m in durva[:6]:
        th2 = math.atan2(m[2], m[0])
        h2, m2 = _illeszt(jat, racs, th2, tukor, t0, iter_=30)
        if m2 is None:
            continue
        mind = _mind_hiba(jat, racs, m2)
        if legjobb is None or mind < legjobb[0]:
            legjobb = (mind, m2)
    return legjobb


class Muhold:
    def __init__(self, adatmappa):
        self.mappa = adatmappa
        self.csempe_mappa = os.path.join(adatmappa, "muhold")
        os.makedirs(self.csempe_mappa, exist_ok=True)
        self.eredmeny = None        # {"lat0","lon0","M":[a,b,c,d,tx,ty],"hiba"}
        self.kulcs = None
        self.allapot = ""
        self.fut = False
        self.nev = None             # az aktuális pálya neve (pályaváltáskor a régi illesztés azonnal eltűnik)

    def _fajl(self, kulcs):
        return os.path.join(self.mappa, "muhold_" + re.sub(r"[^A-Za-z0-9]+", "_", kulcs)[:80] + ".json")

    def palya(self, palya_nev):
        """Pályaváltás: a régi pálya illesztését azonnal elengedjük, a mentett illesztést (ha van) betöltjük."""
        if palya_nev == self.nev:
            return
        self.nev, self.kulcs, self.eredmeny, self.allapot = palya_nev, None, None, ""
        try:
            with open(self._fajl(palya_nev), encoding="utf-8") as f:
                self.eredmeny, self.allapot = json.load(f), "kész"
        except (OSError, ValueError):
            pass

    def frissit(self, palya_nev, palya_pontok):
        """Ha ehhez a pályához még nincs illesztés, a háttérben elkészíti (egyszer).
        A játék koordinátái egy pályán mindig ugyanazok, ezért a mentett illesztés akkor is jó,
        ha a pályarajz pontjainak száma közben változott."""
        self.palya(palya_nev)
        if not palya_nev or not palya_pontok or self.fut or self.eredmeny is not None:
            return
        if self.kulcs == palya_nev:
            return                      # ezen a pályán már próbáltuk (és nem sikerült) – nem ismételjük
        self.kulcs = palya_nev
        threading.Thread(target=self._keszit, args=(palya_nev, palya_pontok, self._fajl(palya_nev)), daemon=True).start()

    def _keszit(self, nev, pontok, ut):
        self.fut = True
        try:
            k = palya_kozep(nev)
            if not k:
                if self.nev == nev:
                    self.allapot = "ismeretlen pálya"
                return
            lat0, lon0, r = k
            self.allapot = "pálya letöltése (OpenStreetMap)…"
            osm = osm_pontok(lat0, lon0, r)
            if len(osm) < 50:
                self.allapot = "az OpenStreetMap-ben nincs pályarajz"
                return
            self.allapot = "illesztés…"
            res = illesztes([(p[0], p[1]) for p in pontok], osm)
            if not res or res[0] > 25:
                self.allapot = f"nem sikerült pontosan ráilleszteni ({res[0]:.0f} m)" if res else "nem sikerült ráilleszteni"
                return
            ered = {"lat0": lat0, "lon0": lon0, "M": [round(v, 6) for v in res[1]], "hiba": round(res[0], 1), "n": len(pontok)}
            with open(ut, "w", encoding="utf-8") as f:
                json.dump(ered, f)
            if self.nev == nev:         # közben pályát váltottak: a régi eredmény ne kerüljön az új pályára
                self.eredmeny, self.allapot = ered, "kész"
        except Exception as e:
            self.allapot = f"nem érhető el: {e.__class__.__name__}"
        finally:
            self.fut = False

    # ---------- vezetővonal: a teljes pálya az OSM-ből, amíg a saját rajz el nem készül ----------
    def _osm_fajl(self, nev):
        return os.path.join(self.mappa, "osm_" + re.sub(r"[^A-Za-z0-9]+", "_", nev)[:80] + ".json")

    def _osm(self, nev):
        """A pálya OSM-vonalai (gyorsítótárból, vagy a háttérben letöltve – pályánként egyszer)."""
        if getattr(self, "_osm_nev", None) == nev:
            return self._osm_utak
        try:
            with open(self._osm_fajl(nev), encoding="utf-8") as f:
                self._osm_nev, self._osm_utak = nev, json.load(f)
                return self._osm_utak
        except (OSError, ValueError):
            pass
        if getattr(self, "_osm_tolt", None) != nev:
            self._osm_tolt = nev
            threading.Thread(target=self._osm_letolt, args=(nev,), daemon=True).start()
        return None

    def _osm_letolt(self, nev):
        try:
            k = palya_kozep(nev)
            if not k:
                return
            utak = osm_utak(*k)
            if len(utak_pontok(utak)) < 50:
                return
            with open(self._osm_fajl(nev), "w", encoding="utf-8") as f:
                json.dump(utak, f)
            self._osm_nev, self._osm_utak = nev, utak
        except Exception:
            self._osm_tolt = None            # később újra próbálja

    def vezeto(self, nev, pontok, lefedettseg):
        """A teljes pálya körvonala a játék koordinátáiban, a saját (részleges) rajz alá.
        Kell hozzá az OSM-vonal és egy illesztés: mentett, vagy a részleges rajzból most készülő
        (csak ha a pálya legalább 30%-a megvan, és pontos, legfeljebb 12 m hibájú)."""
        self.palya(nev)
        utak = self._osm(nev)
        if not utak:
            return None
        if self.eredmeny is None:
            elozo = getattr(self, "_vez_probalt", (None, 0.0))
            if (not self.fut and pontok and lefedettseg >= 0.3
                    and (elozo[0] != nev or lefedettseg >= elozo[1] + 0.2)):
                self._vez_probalt = (nev, lefedettseg)
                threading.Thread(target=self._vez_illeszt, args=(nev, list(pontok), utak), daemon=True).start()
            return None
        if getattr(self, "_vez_kulcs", None) != (nev, tuple(self.eredmeny["M"])):
            M = self.eredmeny["M"]
            self._vez_kulcs = (nev, tuple(M))
            self._vez = []
            for lanc in utak:          # 10 m-nél sűrűbb pontok nélkül (kisebb üzenet a kijelzőknek)
                ki = []
                for i, (e, n) in enumerate(lanc):
                    p = [round(c, 1) for c in vissza(M, e, n)]
                    if not ki or i == len(lanc) - 1 or math.hypot(p[0] - ki[-1][0], p[1] - ki[-1][1]) >= 10:
                        ki.append(p)
                self._vez.append(ki)
        return self._vez

    def _vez_illeszt(self, nev, pontok, utak):
        self.fut = True
        try:
            res = illesztes_reszleges([(p[0], p[1]) for p in pontok], utak_pontok(utak))
            if not res or res[0] > 10:
                return
            k = palya_kozep(nev) or (None, None, None)
            ered = {"lat0": k[0], "lon0": k[1], "M": [round(v, 6) for v in res[1]], "hiba": round(res[0], 1), "n": len(pontok)}
            with open(self._fajl(nev), "w", encoding="utf-8") as f:
                json.dump(ered, f)
            if self.nev == nev:
                self.eredmeny, self.allapot = ered, "kész"
        except Exception:
            pass
        finally:
            self.fut = False

    def csempe(self, z, x, y, fajta="muhold"):
        """Esri csempe: műholdkép vagy domborzati térkép (gyorsítótárból vagy letöltve)."""
        if not (6 <= z <= 19):
            return None
        ut = os.path.join(self.csempe_mappa, f"{'t' if fajta == 'terkep' else ''}{z}_{x}_{y}.jpg")
        if os.path.exists(ut):
            with open(ut, "rb") as f:
                return f.read()
        req = urllib.request.Request((TERKEP if fajta == "terkep" else CSEMPE).format(z=z, x=x, y=y), headers=UA)
        with urllib.request.urlopen(req, timeout=15) as v:
            adat = v.read()
        if len(adat) > 200:
            with open(ut, "wb") as f:
                f.write(adat)
        return adat
