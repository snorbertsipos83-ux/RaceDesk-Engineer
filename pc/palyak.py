"""Pálya-tudás: kanyarnevek és a kanyarok helye.

A kanyarok helyét (apex, fékpont, kanyarsebesség, fokozat) mindig a saját köreidből méri a program (coach.py),
így minden pályán működik. A kanyarneveket három forrásból kapja, ebben a sorrendben:
  1. amit te neveztél el a gépen (RaceDesk_adatok/kanyarnevek.json) – a pálya mentén a helyükhöz kötve;
  2. a beépített adatbázis (lent) – csak akkor, ha a sorrend, a darabszám és a kanyarok iránya/lassúsága
     egyértelműen egyezik a köreidből mért kanyarokkal (különben inkább számot mond, mint rossz nevet);
  3. egyébként sorszám (T1, T2…).
A beépített listák a jelentős lassítással vett kanyarokat tartalmazzák a célvonaltól sorban; az "opc" (opcionális)
kanyart az autótól függően lehet, hogy tövig nyomva veszed – ilyenkor kimarad."""
import json
import os
import re
import threading
from itertools import combinations

import palyanevek

# irany: "J" jobb / "B" bal (csak ahol egyértelmű, egy ívű kanyarnál); lassu: a pálya leglassabb kanyarai közé tartozik
PALYAK = {
    # LMU Daytona road course, validated against archived BMW GT3 distance minima.
    # https://www.daytonainternationalspeedway.com/wp-content/uploads/sites/1003/2024/01/17/DIS-23-772356-2024-Rolex-24-Festival-Style-Map.pdf
    "daytona": {"minta": r"daytona.*road course", "kanyarok": [
        {"nev":"T1", "poz":.080},
        {"nev":"International Horseshoe", "poz":.162},
        {"nev":"West Horseshoe", "poz":.307},
        {"nev":"T6", "poz":.374},
        {"nev":"Sikán", "poz":.690},
    ]},
    "spa": {"minta": r"spa|francorchamps", "kanyarok": [
        {"nev": "La Source", "irany": "J", "lassu": True},
        {"nev": "Les Combes"},
        {"nev": "Malmedy", "opc": True},
        {"nev": "Rivage", "irany": "J", "lassu": True},
        {"nev": "T9", "opc": True},
        {"nev": "Pouhon", "irany": "B", "opc": True},
        {"nev": "Fagnes"},
        {"nev": "Campus", "irany": "J"},
        {"nev": "Paul Frère", "opc": True},
        {"nev": "Bus Stop", "lassu": True},
    ]},
    "monza": {"minta": r"monza", "kanyarok": [
        {"nev": "Rettifilo", "lassu": True},
        {"nev": "Curva Grande", "opc": True},
        {"nev": "Roggia", "lassu": True},
        {"nev": "első Lesmo", "irany": "J"},
        {"nev": "második Lesmo", "irany": "J"},
        {"nev": "Ascari"},
        {"nev": "Parabolica", "irany": "J"},
    ]},
    "lemans": {"minta": r"sarthe|le ?mans|24 heures", "kanyarok": [
        {"nev": "Dunlop", "lassu": True},
        {"nev": "Esses", "opc": True},
        {"nev": "Tertre Rouge", "irany": "J"},
        {"nev": "első Hunaudières-sikán", "lassu": True},
        {"nev": "második Hunaudières-sikán", "lassu": True},
        {"nev": "Mulsanne", "irany": "J", "lassu": True},
        {"nev": "Indianapolis", "irany": "B"},
        {"nev": "Arnage", "irany": "J", "lassu": True},
        {"nev": "Porsche-ívek", "opc": True},
        {"nev": "Corvette", "opc": True},
        {"nev": "első Ford-sikán", "opc": True},
        {"nev": "Ford-sikán", "lassu": True},
    ]},
    # a helyek (poz: a kör hányad részénél van az apex) a pilóta saját LMU-s BMW GT3 köréből (2026-12-12) mérve
    "watkins": {"minta": r"watkins", "kanyarok": [
        {"nev": "Ninety", "irany": "J", "poz": 0.065},
        {"nev": "Esses", "opc": True, "poz": 0.16, "tol": 0.07},
        {"nev": "Inner Loop", "poz": 0.351},
        {"nev": "Outer Loop", "opc": True, "irany": "J", "poz": 0.427},
        {"nev": "Chute", "irany": "B", "poz": 0.510},
        {"nev": "Toe", "irany": "J", "lassu": True, "poz": 0.609},
        {"nev": "Heel", "irany": "J", "lassu": True, "poz": 0.738},
        {"nev": "T9", "opc": True, "irany": "B", "poz": 0.789},
        {"nev": "T10", "opc": True, "irany": "B", "poz": 0.866},
        {"nev": "T11", "irany": "J", "poz": 0.925},
    ]},
}


def palya_kulcs(nev):
    n = (nev or "").lower()
    for k, p in PALYAK.items():
        if re.search(p["minta"], n):
            return k
    return None


def _illik(db_k, mert, elojel, lassu_hatar):
    if db_k.get("poz") is not None and mert.get("poz") is not None:
        d = abs(db_k["poz"] - mert["poz"]) % 1.0
        if min(d, 1 - d) > db_k.get("tol", 0.035):
            return False
    if db_k.get("irany") and mert.get("irany"):
        if (mert["irany"] * elojel > 0) != (db_k["irany"] == "J"):
            return False
    if db_k.get("lassu") and mert["min_seb"] > lassu_hatar:
        return False
    return True


def beepitett_nevek(palya_nev, mert):
    """mert: a köreidből mért kanyarok sorban [{"min_seb", "irany" (+/− kormány az apexnél)}].
    → {kanyarszám (1-től): név} – csak ha pontosan egy illesztés van (különben None)."""
    k = palya_kulcs(palya_nev)
    if not k or not mert:
        return None
    lista = PALYAK[k]["kanyarok"]
    opc = [i for i, x in enumerate(lista) if x.get("opc")]
    kotelezo_db = len(lista) - len(opc)
    kell_kihagy = len(lista) - len(mert)
    if kell_kihagy < 0 or kell_kihagy > len(opc):
        return None
    sebessegek = sorted(m["min_seb"] for m in mert)
    lassu_hatar = sebessegek[max(0, int(len(sebessegek) * 0.5) - 1)] + 5      # a lassabbik fele (+5 km/h tűrés)
    jo = []
    for kihagy in combinations(opc, kell_kihagy):
        marad = [x for i, x in enumerate(lista) if i not in kihagy]
        # rFactor 2 / LMU: a kormány −1 = teljes bal, +1 = teljes jobb
        if all(_illik(d, m, 1, lassu_hatar) for d, m in zip(marad, mert)):
            jo.append(tuple(x["nev"] for x in marad))
    jo = set(jo)
    if len(jo) != 1 or kotelezo_db == 0:
        return None
    return {i + 1: n for i, n in enumerate(next(iter(jo)))}


class KanyarNevek:
    """A pályánként megjegyzett kanyarnevek a pálya mentén (méterben), hogy körről körre és alkalomról alkalomra
    ugyanaz a kanyar ugyanazt a nevet kapja – a kézzel adott név mindig elsőbbséget élvez."""
    def __init__(self, adatmappa):
        self.fajl = os.path.join(adatmappa, "kanyarnevek.json")
        self.lock = threading.Lock()
        try:
            with open(self.fajl, encoding="utf-8") as f:
                self.adat = json.load(f)
        except (OSError, ValueError):
            self.adat = {}
        self.rajz_forras = None      # () → (pályanév, [[x, z, d], …]): a futó pálya rajza a beépített nevekhez

    def helyek(self, palya, hossz):
        try:
            nev, rajz = self.rajz_forras() if self.rajz_forras else (None, None)
            return palyanevek.helyek(palya, rajz, hossz) if nev and nev == palya else None
        except Exception:
            return None

    def _ment(self):
        try:
            tmp = self.fajl + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.adat, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.fajl)
        except OSError:
            pass

    def kezi(self, palya, d, nev, hossz):
        """A pilóta nevezte el (a gépen): a legközelebbi (±80 m) bejegyzést felülírja; üres név törli."""
        with self.lock:
            L = self.adat.setdefault(palya, [])
            L[:] = [x for x in L if _kortav(x["d"], d, hossz) > 80]
            if nev.strip():
                L.append({"d": round(float(d), 1), "nev": nev.strip()[:40], "forras": "kezi"})
            L.sort(key=lambda x: x["d"])
            self._ment()

    def nevek(self, palya, apexek, mert, hossz):
        """apexek: a referenciakör kanyarjainak helye (m) sorban → {kanyarszám: név}."""
        with self.lock:
            L = list(self.adat.get(palya, []))
        ki = {}
        h = self.helyek(palya, hossz)
        if h:                        # a pályarajzhoz kötött nevek pontosabbak a korábban megjegyzett beépítetteknél
            L = [x for x in L if x.get("forras") == "kezi"]
        for i, a in enumerate(apexek):
            x = min(L, key=lambda e: _kortav(e["d"], a, hossz), default=None)
            if x and _kortav(x["d"], a, hossz) <= 80:
                ki[i + 1] = x["nev"]
            elif h and palyanevek.kanyar_nev(h, a, hossz):
                ki[i + 1] = palyanevek.kanyar_nev(h, a, hossz)
        if not h and len(ki) < len(apexek):
            b = beepitett_nevek(palya, mert)
            if b:
                for i, n in b.items():
                    ki.setdefault(i, n)
                # a beépített nevek helyét megjegyezzük (a kézi nevek maradnak)
                with self.lock:
                    meglevo = self.adat.setdefault(palya, [])
                    for i, n in b.items():
                        a = apexek[i - 1]
                        if not any(_kortav(e["d"], a, hossz) <= 80 for e in meglevo):
                            meglevo.append({"d": round(a, 1), "nev": n, "forras": "beepitett"})
                    meglevo.sort(key=lambda e: e["d"])
                    self._ment()
        return ki


def _kortav(a, b, hossz):
    d = abs(a - b) % hossz if hossz else abs(a - b)
    return min(d, hossz - d) if hossz else d
