"""Kanyar- és egyenesnevek minden LMU-pályához, a játék saját (x, z) koordinátáihoz kötve.

Egy pálya változatai ugyanabban a koordinátarendszerben vannak, ezért pályánként egy lista elég: amelyik pont a futó
változat vonalán nincs rajta, az egyszerűen kimarad. A név nélküli kanyarok is benne vannak (null), hogy a szomszédjuk
nevét ne kapják meg. Adat: gyari/palyanevek.json"""
import json
import math
import os
import re
import sys

KOZEL = 40.0          # ennyire (m) lehet a pálya vonalától egy megjelölt pont
KANYAR_TAV = 110.0    # ennyire (m, a pálya mentén) lehet a mért kanyar a megjelölt ponttól
_adat = None
_tar = (None, None)


def adat():
    global _adat
    if _adat is None:
        ut = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gyari", "palyanevek.json")
        if not os.path.exists(ut):
            ut = os.path.join(getattr(sys, "_MEIPASS", ""), "gyari", "palyanevek.json")
        try:
            with open(ut, encoding="utf-8") as f:
                _adat = json.load(f)
        except (OSError, ValueError):
            _adat = {}
    return _adat


def _tav(a, b, hossz):
    d = abs(a - b) % hossz
    return min(d, hossz - d)


def _illeszt(p, rajz, hossz):
    def hol(x, z):
        t, d = min((math.hypot(q[0] - x, q[1] - z), q[2]) for q in rajz)
        return round(d) if t <= KOZEL else None
    # a hivatalos számok csak a nagy pályára igazak, a rövidebb-hosszabb változatokat másképp számozzák
    masik = abs(hossz - p["hossz"]) > .04 * p["hossz"]
    kanyarok = [[hol(x, z), None if masik and re.fullmatch(r"T?\d+[AB]?", nev or "") else nev] for x, z, nev in p["kanyarok"]]
    egyenesek = [[hol(x1, z1), hol(x2, z2), nev] for x1, z1, x2, z2, nev in p["egyenesek"]]
    return {"corners": sorted([k for k in kanyarok if k[0] is not None], key=lambda k: k[0]),
            # más változaton a két vége közt egész más út is lehet: ami a fél körnél hosszabb lenne, az nem ez az egyenes
            "straights": [e for e in egyenesek if e[0] is not None and e[1] is not None and 0 < (e[1] - e[0]) % hossz < .5 * hossz]}


def helyek(palya, rajz, hossz):
    """rajz: a futó pálya vonala [[x, z, d], …] → {"corners": [[d, név vagy None]…], "straights": [[tól, ig, név]…]} méterben."""
    global _tar
    if not palya or not rajz or not hossz or len(rajz[0]) < 3:
        return None
    kulcs = (palya, round(hossz), len(rajz), tuple(rajz[0]), tuple(rajz[-1]))
    if _tar[0] == kulcs:
        return _tar[1]
    ki = None
    # névre több pálya is illeszkedhet (Lone Star Le Mans = Austin): az a jó, amelyiknek a pontjai a vonalon vannak
    for p in (v for v in adat().values() if re.search(v["minta"], palya, re.I)):
        uj = _illeszt(p, rajz, hossz)
        if ki is None or len(uj["corners"]) > len(ki["corners"]):
            ki = uj
    _tar = (kulcs, ki)
    return ki


def kanyar_nev(h, d, hossz):
    """A d méternél mért kanyar neve; None, ha a legközelebbi megjelölt kanyarnak nincs neve, vagy túl messze van."""
    x = min((h or {}).get("corners") or [], key=lambda k: _tav(k[0], d, hossz), default=None)
    return x[1] if x and _tav(x[0], d, hossz) <= KANYAR_TAV else None


def egyenes_nev(h, d, hossz):
    return next((n for a, b, n in (h or {}).get("straights") or [] if (d - a) % hossz <= (b - a) % hossz), None)
