"""Vezetési coach: kanyaronkénti elemzés a kör telemetria-nyomából (d, t, spd, thr, brk, str, gear mintái).

Minden kanyarhoz: fékpont (ahol a fék lenyomódik), legnagyobb fékerő, apex (legkisebb sebesség helye és értéke),
gurulás (se fék, se gáz), gázadás (első gáz és teljes gáz helye), kijárati sebesség, és a kanyarban töltött idő.
Két kör összevetése megmondja, hol veszett a legtöbb idő és miért (korai / késői fékezés, kisebb kanyarsebesség,
késői gázadás, gurulás, rosszabb kijárat). Egy körsorozatból a vezetés egyenletességét is méri (fékpont szórása)."""
import math
from statistics import pstdev

FEK_BE = 12.0      # % felett fékezésnek számít
GAZ_TELJES = 90.0  # % felett teljes gáz
GAZ_BE = 15.0


def _sim(spd, r=2):
    n = len(spd)
    return [sum(spd[(i + j) % n] for j in range(-r, r + 1)) / (2 * r + 1) for i in range(n)]


def kanyarok(nyom, hossz, min_eses=18.0, min_visszagy=10.0, min_tav=120.0):
    """A kanyarok helye (apex-távolság méterben) a referenciakör sebességének lokális minimumaiból.
    Körkörösen keres a leggyorsabb ponttól indulva, hogy a célvonalon átnyúló kanyar se essen ketté."""
    if not nyom or len(nyom) < 30:
        return []
    sp = _sim([p["spd"] for p in nyom])
    n = len(sp)
    g0 = max(range(n), key=lambda i: sp[i])
    mins, utolso_max, jelolt = [], sp[g0], -1
    for k in range(1, n + 1):
        i = (g0 + k) % n
        if jelolt < 0:
            if sp[i] > utolso_max:
                utolso_max = sp[i]
            elif utolso_max - sp[i] >= min_eses:
                jelolt = i
        else:
            if sp[i] < sp[jelolt]:
                jelolt = i
            elif sp[i] - sp[jelolt] >= min_visszagy:
                d = nyom[jelolt]["d"]
                if all(min(abs(d - m) % hossz, hossz - abs(d - m) % hossz) >= min_tav for m in mins):
                    mins.append(d)
                utolso_max, jelolt = sp[i], -1
    return sorted(mins)


def _hatarok(apexek, hossz):
    """A kanyarszakaszok határai: két apex között félúton (a kör eleje/vége körkörösen)."""
    if len(apexek) < 2:
        return [(0.0, hossz)]
    ki = []
    for i, a in enumerate(apexek):
        elozo = apexek[i - 1] - (hossz if i == 0 else 0)
        kov = apexek[(i + 1) % len(apexek)] + (hossz if i == len(apexek) - 1 else 0)
        ki.append(((a + elozo) / 2, (a + kov) / 2))
    return ki


def _ido(nyom, d, hossz):
    """A kör idő a d távolságnál (lineáris interpoláció); a körön kívül eső d-t körbe tekeri."""
    d = d % hossz
    lo, hi = 0, len(nyom) - 1
    if d <= nyom[0]["d"]:
        return nyom[0]["t"]
    if d >= nyom[hi]["d"]:
        return nyom[hi]["t"]
    while hi - lo > 1:
        m = (lo + hi) // 2
        if nyom[m]["d"] <= d:
            lo = m
        else:
            hi = m
    a, b = nyom[lo], nyom[hi]
    f = (d - a["d"]) / max(1e-6, b["d"] - a["d"])
    return a["t"] + (b["t"] - a["t"]) * f


def _szakasz_pontok(nyom, a, b, hossz):
    """A [a, b) szakasz mintái sorrendben (a kör elején/végén átnyúló szakaszt is kezeli)."""
    if a < 0:
        return [p for p in nyom if p["d"] >= a + hossz] + [p for p in nyom if p["d"] < b]
    if b > hossz:
        return [p for p in nyom if p["d"] >= a] + [p for p in nyom if p["d"] < b - hossz]
    return [p for p in nyom if a <= p["d"] < b]


def pedal_transition(points):
    """Signed seconds from final brake release to sustained throttle. None on incomplete data."""
    if len(points)<4 or any(not 0 < q["t"]-p["t"] <= .25 for p,q in zip(points,points[1:])):
        return None
    # Ignore a downshift blip or an isolated noisy sample.
    def sustained(i, key, threshold):
        for p in points[i:]:
            if p[key]<threshold:
                return False
            if p["t"]-points[i]["t"]>=.08:
                return True
        return False
    brakes=[i for i in range(len(points)) if sustained(i,"brk",5)]
    if not brakes:
        return None
    release=next((i for i in range(brakes[-1],len(points)) if points[i]["brk"]<5),None)
    if release is None:
        return None
    low=next((i for i in range(release,-1,-1) if points[i]["thr"]<10),None)
    if low is None:
        return None
    gas=next((i for i in range(low+1,len(points)) if sustained(i,"thr",10)),None)
    if gas is not None:
        return round(points[gas]["t"]-points[release]["t"],3)


def extra_coast(e):
    m,r=(e.get(k,{}).get("pedal_s") for k in ("most","ref"))
    return (m is not None and r is not None and m-max(0,r)>=.20
            and e.get("gurulas_kul_m",0)>10 and e["ido_kul"]>=.08)


def kanyar_elemzes(nyom, apex, a, b, hossz):
    """Egy kanyar jellemzői egy körön."""
    P = _szakasz_pontok(nyom, a, b, hossz)
    if len(P) < 6:
        return None
    # az apex: a legkisebb sebesség a referencia-apex ±80 m-es környezetében
    kozel = [p for p in P if min(abs(p["d"] - apex) % hossz, hossz - abs(p["d"] - apex) % hossz) <= 80] or P
    ap = min(kozel, key=lambda p: p["spd"])
    i_ap = P.index(ap)
    # fékpont: az apex előtti utolsó fékezés kezdete
    fek, fek_d = None, None
    for i in range(i_ap, -1, -1):
        if P[i]["brk"] >= FEK_BE and (i == 0 or P[i - 1]["brk"] < FEK_BE):
            fek = P[i]
            fek_d = _atlepes(P[i - 1], P[i], "brk", FEK_BE, hossz) if i > 0 else P[i]["d"]
            break
    elotte = P[:i_ap + 1]
    max_fek = max((p["brk"] for p in elotte), default=0.0)
    # gázelvétel (ha nincs fékezés: csak lassítás)
    elv = None
    for i in range(i_ap, -1, -1):
        if P[i]["thr"] >= GAZ_TELJES and i < i_ap:
            elv = P[i + 1] if i + 1 < len(P) else P[i]
            break
    utana = P[i_ap:]
    gaz_be = next((p for p in utana if p["thr"] >= GAZ_BE), None)
    gaz_teljes = next((p for p in utana if p["thr"] >= GAZ_TELJES), None)
    gt_d = None
    if gaz_teljes:
        j = utana.index(gaz_teljes)
        gt_d = _atlepes(utana[j - 1], gaz_teljes, "thr", GAZ_TELJES, hossz) if j > 0 else gaz_teljes["d"]
    # gurulás: se fék (<5%), se gáz (<10%) a fékpont/gázelvétel és a gázadás között
    kezd = fek or elv
    gurulas = 0.0
    if kezd:
        reszlet = [p for p in P[P.index(kezd):] if gaz_be is None or _elott(p, gaz_be)]
        for x, y in zip(reszlet, reszlet[1:]):
            if x["brk"] < 5 and x["thr"] < 10:
                gurulas += max(0.0, (y["d"] - x["d"]) % hossz)
    kij = next((p for p in utana if (p["d"] - ap["d"]) % hossz >= 120), utana[-1])
    t0, t1 = _ido(nyom, a, hossz), _ido(nyom, b, hossz)
    ido = (t1 - t0) if t1 >= t0 else (t1 + (nyom[-1]["t"] - t0))
    return {
        "fekpont": round(fek_d, 1) if fek is not None else None, "max_fek": round(max_fek, 1),
        "gazelvetel": elv["d"] if elv else None,
        "apex": ap["d"], "min_seb": round(ap["spd"], 1), "fokozat": ap.get("gear"),
        "gaz_be": gaz_be["d"] if gaz_be else None, "gaz_teljes": round(gt_d, 1) if gaz_teljes else None,
        "pedal_s": pedal_transition(P) if fek else None,
        "gurulas_m": round(gurulas, 1), "kijarati_seb": round(kij["spd"], 1), "ido": round(ido, 3),
    }


def _atlepes(a, b, mezo, kuszob, hossz):
    """A pedál a két minta között hol lépte át a küszöböt (lineáris becslés a mintatávolságon belül)."""
    va, vb = a[mezo], b[mezo]
    if vb == va:
        return b["d"]
    f = max(0.0, min(1.0, (kuszob - va) / (vb - va)))
    tav = (b["d"] - a["d"]) % hossz
    return (a["d"] + f * tav) % hossz


def _elott(p, q):
    return p is not q and p["d"] != q["d"]


def _tav(x, y, hossz):
    """y − x előjelesen, a kör hosszán körbetekerve (pozitív: y később van a pályán)."""
    if x is None or y is None:
        return None
    d = (y - x) % hossz
    return d - hossz if d > hossz / 2 else d


def teljes_kor(nyom, hossz):
    """Elég sűrű, a kör elejétől a végéig tartó nyom (a fékpontokhoz legfeljebb ~25 m-es mintatávolság kell)."""
    return (bool(nyom) and len(nyom) >= 30 and hossz > 0 and nyom[0]["d"] <= hossz * 0.05 and nyom[-1]["d"] >= hossz * 0.95
            and hossz / len(nyom) <= 25)


def zavart(nyom, a, b, hossz):
    # A 25 méteres szakaszok a célvonal mindkét oldalán számítanak.
    return bool(nyom and hossz and any(
        (int(i) * 25 - a + 25) % hossz <= b - a + 25
        for i in nyom[0].get("excluded", {})))


def kor_elemzes(nyom, ref, hossz, nevek=None):
    """A kör összevetése a referenciakörrel kanyaronként. nevek: kanyarszám → kanyarnév (a pálya-adatbázisból)."""
    if not teljes_kor(nyom, hossz) or not teljes_kor(ref, hossz):
        return []
    apexek = kanyarok(ref, hossz)
    ki = []
    for k, (apex, (a, b)) in enumerate(zip(apexek, _hatarok(apexek, hossz))):
        if zavart(nyom, a, b, hossz) or zavart(ref, a, b, hossz):
            continue
        r = kanyar_elemzes(ref, apex, a, b, hossz)
        m = kanyar_elemzes(nyom, apex, a, b, hossz)
        if not r or not m:
            continue
        if abs(m["ido"] - r["ido"]) > max(3.0, 0.4 * r["ido"]):
            continue                    # adathiba (pl. hiányos nyom): ilyen eltérés egy kanyarban nem lehet valódi
        e = {"kanyar": k + 1, "nev": (nevek or {}).get(k + 1), "apex_m": round(apex), "most": m, "ref": r,
             "ido_kul": round(m["ido"] - r["ido"], 3),
             "fekpont_kul_m": _kerek(_tav(r["fekpont"], m["fekpont"], hossz)),   # + : később fékeztél
             "min_seb_kul": round(m["min_seb"] - r["min_seb"], 1),
             "gaz_kul_m": _kerek(_tav(r["gaz_teljes"], m["gaz_teljes"], hossz)),  # + : később adtál teljes gázt
             "kijarat_kul": round(m["kijarati_seb"] - r["kijarati_seb"], 1),
             "gurulas_kul_m": round(m["gurulas_m"] - r["gurulas_m"], 1),
             "vonal_m": vonal_elteres(nyom, ref, r["apex"], hossz)}
        e["ok"] = _ok(e)
        ki.append(e)
    # A slower entry can pay off in the next corner. Keep raw deltas for display.
    by_number = {e["kanyar"]: e for e in ki}
    for e in ki:
        following = by_number.get(e["kanyar"]+1)
        if following and 0 < following["apex_m"]-e["apex_m"] <= 450:
            e["linkedDelta"] = round(e["ido_kul"]+following["ido_kul"], 3)
    return ki


def _pozicio(nyom, d, hossz):
    """A nyom (x, z) pozíciója a d távolságnál (lineáris interpoláció), ha a nyomban van pozíció."""
    if not nyom or "x" not in nyom[0]:
        return None
    d = d % hossz
    lo, hi = 0, len(nyom) - 1
    if d <= nyom[0]["d"] or d >= nyom[hi]["d"]:
        p = nyom[0] if d <= nyom[0]["d"] else nyom[hi]
        return (p["x"], p["z"])
    while hi - lo > 1:
        m = (lo + hi) // 2
        if nyom[m]["d"] <= d:
            lo = m
        else:
            hi = m
    a, b = nyom[lo], nyom[hi]
    f = (d - a["d"]) / max(1e-6, b["d"] - a["d"])
    return (a["x"] + (b["x"] - a["x"]) * f, a["z"] + (b["z"] - a["z"]) * f)


def vonal_elteres(nyom, ref, apex, hossz):
    """Az apexnél mennyivel mentél beljebb (+) vagy kijjebb (−) a referenciakör vonalához képest, méterben.
    A „belső” oldalt a referenciakör íve adja meg (merre fordul a pálya), így a koordináta-rendszertől független."""
    p0, p1, p2 = _pozicio(ref, apex - 25, hossz), _pozicio(ref, apex, hossz), _pozicio(ref, apex + 25, hossz)
    m = _pozicio(nyom, apex, hossz)
    if not (p0 and p1 and p2 and m):
        return None
    t1 = (p1[0] - p0[0], p1[1] - p0[1])
    t2 = (p2[0] - p1[0], p2[1] - p1[1])
    hossz_t = math.hypot(p2[0] - p0[0], p2[1] - p0[1])
    if hossz_t < 1:
        return None
    tx, tz = (p2[0] - p0[0]) / hossz_t, (p2[1] - p0[1]) / hossz_t
    kereszt = t1[0] * t2[1] - t1[1] * t2[0]
    if abs(kereszt) < 1e-6:
        return None                                  # egyenes: nincs belső oldal
    nx, nz = -tz, tx                                 # +90°-kal elforgatott irány
    if kereszt < 0:
        nx, nz = -nx, -nz                            # a belső oldal felé mutasson
    return round((m[0] - p1[0]) * nx + (m[1] - p1[1]) * nz, 2)


def _kerek(x):
    return None if x is None else round(x)


def _ok(e):
    """A legvalószínűbb ok(ok), ha a kanyarban időt vesztettél (kódok; a szöveget a mérnök rakja össze)."""
    okok = []
    fk, ms, gz, kj, gu = e["fekpont_kul_m"], e["min_seb_kul"], e["gaz_kul_m"], e["kijarat_kul"], e["gurulas_kul_m"]
    if fk is not None and fk <= -10:      # 10 Hz-es mintavételnél a fékpont ±5 m-re pontos
        okok.append("korai_fek")
    if fk is not None and fk >= 10 and ms <= -3:
        okok.append("tulfekezes")              # később fékezett, de a kanyarban elvesztette
    if ms <= -3:
        okok.append("kanyarseb")
    if gz is not None and gz >= 10:
        okok.append("keso_gaz")
    if kj <= -4:
        okok.append("kijarat")
    if gu >= 12 and extra_coast(e):
        okok.append("gurulas")
    if e["most"]["max_fek"] < e["ref"]["max_fek"] - 15 and e["ido_kul"] > 0.05:
        okok.append("gyenge_fek")
    v = e.get("vonal_m")
    if v is not None and e["ido_kul"] > 0.05:
        if v <= -1.2:
            okok.append("szeles_vonal")
        elif v >= 1.5:
            okok.append("belso_vonal")
    return okok


OK_HU = {
    "korai_fek": "{fk} méterrel korábban fékeztél",
    "tulfekezes": "később fékeztél, de túlfékezted, a kanyarban {ms} kilométer per órával lassabb voltál",
    "kanyarseb": "az apexnél {ms} kilométer per órával lassabb voltál",
    "keso_gaz": "{gz} méterrel később adtál teljes gázt",
    "kijarat": "a kijáraton {kj} kilométer per órával lassabb voltál",
    "gurulas": "{gu} méterrel többet gurultál fék és gáz nélkül",
    "gyenge_fek": "a fékezés eleje gyengébb volt, nyomd erősebben az elején",
    "szeles_vonal": "az apexnél {v} méterrel kijjebb voltál, ellenőrizd a kijárati sebességet is",
    "belso_vonal": "az apexnél {v} méterrel beljebb voltál, mint a legjobb körödön",
}
OK_EN = {
    "korai_fek": "you braked {fk} metres earlier",
    "tulfekezes": "you braked later but overdid it, {ms} km/h slower in the corner",
    "kanyarseb": "you were {ms} km/h slower at the apex",
    "keso_gaz": "you went to full throttle {gz} metres later",
    "kijarat": "you were {kj} km/h slower on the exit",
    "gurulas": "you coasted for {gu} more metres without brake or throttle",
    "gyenge_fek": "the initial brake pressure was lower, hit the brake harder at the start",
    "szeles_vonal": "you were {v} metres wide at the apex, check the exit speed as well",
    "belso_vonal": "you were {v} metres further inside at the apex than on your best lap",
}


def ok_szoveg(e, nyelv="hu", db=2):
    t = OK_HU if nyelv == "hu" else OK_EN
    kw = {"fk": abs(e["fekpont_kul_m"] or 0), "ms": abs(round(e["min_seb_kul"])), "gz": abs(e["gaz_kul_m"] or 0),
          "kj": abs(round(e["kijarat_kul"])), "gu": round(e["gurulas_kul_m"]),
          "v": f"{abs(e.get('vonal_m') or 0):.1f}".replace(".", ",") if nyelv == "hu" else f"{abs(e.get('vonal_m') or 0):.1f}"}
    okok = [o for o in e["ok"] if not (o == "kanyarseb" and "tulfekezes" in e["ok"])]
    return (" és " if nyelv == "hu" else " and ").join(t[o].format(**kw) for o in okok[:db])


def legfobb_tanacs(elemzes, min_veszteseg=0.12):
    """A legtöbb időt hozó kanyar, ha van rá konkrét ok."""
    jelolt = [e for e in elemzes if e["ido_kul"] >= min_veszteseg and e.get("linkedDelta", min_veszteseg) >= min_veszteseg and e["ok"]]
    return max(jelolt, key=lambda e: e["ido_kul"]) if jelolt else None


def egyenletesseg(korok_nyoma, hossz, ref=None):
    """Több kör nyomából kanyaronként a fékpont és az apex-sebesség szórása (a vezetés egyenletessége)."""
    korok_nyoma = [n for n in korok_nyoma if n and len(n) >= 30]
    if len(korok_nyoma) < 3:
        return []
    ref = ref or korok_nyoma[0]
    apexek = kanyarok(ref, hossz)
    ki = []
    for k, (apex, (a, b)) in enumerate(zip(apexek, _hatarok(apexek, hossz))):
        E = [kanyar_elemzes(n, apex, a, b, hossz) for n in korok_nyoma if not zavart(n, a, b, hossz)]
        E = [x for x in E if x]
        fp = [x["fekpont"] for x in E if x["fekpont"] is not None]
        if len(E) < 3:
            continue
        # a fékpontok körkörös eltolódását a referencia-apexhez mérve kezeljük
        fp_rel = [_tav(apex, f, hossz) for f in fp]
        ki.append({"kanyar": k + 1, "apex_m": round(apex), "korok": len(E),
                   "fekpont_szoras_m": round(pstdev(fp_rel), 1) if len(fp_rel) >= 3 else None,
                   "min_seb_szoras": round(pstdev([x["min_seb"] for x in E]), 1),
                   "ido_szoras": round(pstdev([x["ido"] for x in E]), 3)})
    return ki


def kanyar_lista(ref, hossz):
    """A referenciakör kanyarjai sorban: helyük, sebességük, irányuk (a kormány előjele az apexnél) és a vezetési
    pontok – ez a pálya „térképe” a pilótának és a mérnöknek (hol fékez, hol az apex, hol a teljes gáz)."""
    if not teljes_kor(ref, hossz):
        return []
    apexek = kanyarok(ref, hossz)
    ki = []
    for k, (apex, (a, b)) in enumerate(zip(apexek, _hatarok(apexek, hossz))):
        e = kanyar_elemzes(ref, apex, a, b, hossz)
        if not e:
            continue
        kozel = [p for p in ref if min(abs(p["d"] - e["apex"]) % hossz, hossz - abs(p["d"] - e["apex"]) % hossz) <= 40]
        kormany = sum(p.get("str", 0) or 0 for p in kozel) / max(1, len(kozel))
        ki.append({"kanyar": k + 1, "apex_m": round(e["apex"]), "min_seb": e["min_seb"], "fokozat": e["fokozat"],
                   "irany": kormany if abs(kormany) > 0.03 else 0,
                   "fekpont_m": round(e["fekpont"]) if e["fekpont"] is not None else None,
                   "fek_tav_m": round(_tav(e["fekpont"], e["apex"], hossz)) if e["fekpont"] is not None else None,
                   "max_fek": e["max_fek"],
                   "teljes_gaz_m": round(e["gaz_teljes"]) if e["gaz_teljes"] is not None else None,
                   "gaz_tav_m": round(_tav(e["apex"], e["gaz_teljes"], hossz)) if e["gaz_teljes"] is not None else None,
                   "kijarati_seb": e["kijarati_seb"]})
    return ki


def gyorsabb_osszevetes(sajat, profil, hossz):
    """A saját (legjobb) köröd kanyarjainak apex-sebessége a leggyorsabb autó legjobb körének sebességprofiljához
    képest. profil: [(d, km/h), …] a játék pozíció-adataiból (pedál nélkül)."""
    if not teljes_kor(sajat, hossz) or not profil or len(profil) < 40:
        return []
    ki = []
    for k in kanyar_lista(sajat, hossz):
        a = k["apex_m"]
        if zavart(sajat, a - 250, a + 150, hossz):
            continue
        kozel = [v for d, v in profil if min(abs(d - a) % hossz, hossz - abs(d - a) % hossz) <= 60]
        if not kozel:
            continue
        ove = min(kozel)
        ki.append({"kanyar": k["kanyar"], "apex_m": a, "sajat_min_seb": k["min_seb"], "ove_min_seb": round(ove, 1),
                   "kul": round(k["min_seb"] - ove, 1)})
    return ki
