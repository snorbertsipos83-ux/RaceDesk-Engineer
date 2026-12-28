"""Versenystratégia: hány kör van hátra, meddig elég az üzemanyag / a virtuális energia, hány kiállás kell,
mikor nyílik és zárul a kiállási ablak, hol jönnél vissza a pályára, mennyit kell spórolni egy kiállás
megspórolásához, és mennyi a boxveszteség (a saját kiállásaidból mérve).

Tiszta függvények: a mérnök (mernok.py) hívja őket az élő állapotból, a teszt pedig közvetlenül."""
import math
from statistics import median


def hatralevo_korok(st, me_car, kor_ido):
    """Időre menő futamnál a hátralévő idő alapján (a félbe lévő kört is beleszámolva), körre menőnél a körszámból."""
    ses = st.get("session") or {}
    L = st.get("trackLen") or 0
    if not kor_ido or kor_ido <= 0:
        return None
    maradek_kor = 1 - (me_car.get("lapDist", 0) / L) if L else 0
    if (ses.get("timeLeft") or -1) > 0:
        # a vezető fejezi be a futamot: a hátralévő időben megtett körök + a mostani kör maradéka
        return math.ceil(ses["timeLeft"] / kor_ido + maradek_kor)
    if ses.get("maxLaps"):
        return max(0, ses["maxLaps"] - (me_car.get("laps") or 0))
    return None


def eroforras(me, ve_per_kor):
    """Hány kört bír még az autó: az üzemanyag és (ha van) a virtuális energia közül a szűkebb."""
    uz = me.get("fuel") or 0
    fpk = me.get("fuelPerLap") or 0
    ki = {"uzemanyag_kor": uz / fpk if fpk > 0 else None, "ve_kor": None, "korlat": "üzemanyag"}
    ve = me.get("ve")
    if ve is not None and ve >= 0 and ve_per_kor and ve_per_kor > 0:
        ki["ve_kor"] = ve / ve_per_kor
    jelolt = [x for x in (ki["uzemanyag_kor"], ki["ve_kor"]) if x is not None]
    ki["kor"] = min(jelolt) if jelolt else None
    if ki["ve_kor"] is not None and (ki["uzemanyag_kor"] is None or ki["ve_kor"] < ki["uzemanyag_kor"]):
        ki["korlat"] = "virtuális energia"
    # egy teljes tank / teljes energia hány kör
    tank = (me.get("fuelCap") or 0) / fpk if fpk > 0 else None
    ve_tank = 1.0 / ve_per_kor if ve_per_kor and ve_per_kor > 0 and ve is not None and ve >= 0 else None
    ki["tank_kor"] = min(x for x in (tank, ve_tank) if x) if (tank or ve_tank) else None
    return ki


def ablak(hatra, eroforras_kor, tank_kor, akt_kor):
    """Kiállások száma és a (következő) kiállási ablak körszámai. akt_kor: a most futott kör sorszáma."""
    if hatra is None or eroforras_kor is None:
        return None
    hiany = hatra - eroforras_kor
    if hiany <= 0:
        return {"kiallas": 0, "ablak": None, "hiany_kor": hiany}
    tk = max(1.0, (tank_kor or eroforras_kor) - 0.5)
    kiallas = math.ceil(hiany / tk)
    # a kiállás a kör végén van. Legkésőbb: amíg az erőforrás kitart (0,3 kör tartalékkal), a most futott kört is
    # beleszámolva; legkorábban: hogy a kiállás(ok) után a teljes tank(ok) még célig elég(ek).
    leg_keso = akt_kor - 1 + max(1, math.floor(eroforras_kor - 0.3))
    leg_kor = akt_kor - 1 + max(1, math.ceil(hatra - kiallas * tk))
    leg_kor = min(leg_kor, leg_keso)
    return {"kiallas": kiallas, "ablak": [leg_kor, leg_keso], "hiany_kor": hiany}


def sporolas(hatra, eroforras_kor, kiallas):
    """Ha az utolsó kiállás kis spórolással elhagyható: körönként hány százalékkal kell kevesebbet fogyasztani."""
    if not hatra or eroforras_kor is None or kiallas != 1:
        return None
    kell = 1 - eroforras_kor / hatra        # ennyivel kevesebb kell körönként
    if 0 < kell <= 0.08:                    # 8 % fölött már nem reális (vagy nagyon lassú lenne)
        return round(kell * 100, 1)
    return None


def visszaallas(st, me_car, box_veszt, kor_ido):
    """Ha most kiállnál: hányadik helyre (és osztályban hányadikra) jönnél vissza, ki elé és ki mögé, mekkora réssel."""
    L = st.get("trackLen") or 0
    if not L or not kor_ido:
        return None
    virt = me_car["total"] - box_veszt / kor_ido * L
    hely, ohely, elotte, mogotte = 1, 1, None, None
    for c in sorted(st["cars"], key=lambda c: -c.get("total", 0)):
        if c.get("me"):
            continue
        if c.get("total", 0) > virt:
            hely += 1
            if c.get("cls") == me_car.get("cls"):
                ohely += 1
                elotte = c
        elif mogotte is None and c.get("cls") == me_car.get("cls"):
            mogotte = c
    res = lambda c, elol: round(((c["total"] - virt) if elol else (virt - c["total"])) / L * kor_ido, 1) if c else None
    return {"hely": hely, "osztaly_hely": ohely,
            "elotte": {"num": elotte.get("num"), "nev": elotte.get("name"), "res_s": res(elotte, True)} if elotte else None,
            "mogotte": {"num": mogotte.get("num"), "nev": mogotte.get("name"), "res_s": res(mogotte, False)} if mogotte else None}


def boxveszteseg(korok):
    """A saját kiállásokból: (bemenő kör + kijövő kör) − 2 × a tiszta körök mediánja − a boxban állva töltött idő
    (a tankolás / kerékcsere hossza kiállásonként más, ezt a stratégia külön számolja). korok: [{"ido", "box", "allas"}]."""
    tiszta = [k["ido"] for k in korok if k.get("ido") and not k.get("box")]
    if len(tiszta) < 3:
        return None
    ref = median(tiszta[-8:])
    ki = []
    for a, b in zip(korok, korok[1:]):
        if a.get("box") and b.get("box") and a.get("ido") and b.get("ido"):
            if a.get("zavart") or b.get("zavart"):       # sárga alatt lassú a mezőny: abból nem tanulunk
                continue
            v = a["ido"] + b["ido"] - 2 * ref - (a.get("allas") or 0) - (b.get("allas") or 0)
            if 8 < v < 60:
                ki.append(v)
    return round(median(ki), 1) if ki else None
