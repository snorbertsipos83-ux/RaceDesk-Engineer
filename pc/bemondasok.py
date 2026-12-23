"""A játék versenyirányítójának azon bemondásai, amelyeket az LMU nem küld ki szövegként, de az adatokból biztosan látszanak.

A Bemondo minden adatfrissítésnél megnézi, átléptünk-e egy ilyen pillanatot. Egy szakaszon belül mindegyik ritka:
számláló szól egyszer, a figyelmeztetések pedig csak akkor ismétlődnek, ha közben megszűnt az okuk."""
from collections import namedtuple

Szoveg = namedtuple("Szoveg", "code hu en kind")

KEREK_HU = ("bal első", "jobb első", "bal hátsó", "jobb hátsó")
KEREK_EN = ("front left", "front right", "rear left", "rear right")
FORRO, HULT = 108, 100              # °C a futófelületen (ugyanaz a határ, mint a képernyő eseménylistáján)
KOPAS = (.40, .25)                  # ennyi maradt a gumiból
VIZES, CSUSZOS, SZARAZ = .30, .15, .02   # átlagos pályanedvesség


def szam(x):
    return type(x) in (int, float) and x == x


def ido_hu(mp):
    if mp >= 3600 and mp % 3600 == 0:
        return f"{int(mp // 3600)} óra"
    if mp >= 60:
        perc = round(mp / 60, 1)
        if perc % 1 == .5:
            return f"{int(perc)} és fél perc"
        return f"{int(perc)} perc" if perc == int(perc) else f"{perc:.1f} perc".replace(".", ",")
    return f"{int(mp)} másodperc"


def ido_en(mp):
    if mp >= 3600 and mp % 3600 == 0:
        n, e = int(mp // 3600), "hour"
    elif mp >= 60:
        n, e = round(mp / 60, 1), "minute"
        n = int(n) if n == int(n) else n
    else:
        n, e = int(mp), "second"
    return f"{n} {e}{'' if n == 1 else 's'}"


class Bemondo:
    def __init__(self):
        self.fazis = None
        self.indul = None                # a rajtig hátralévő idő az előző lépésben
        self.maradt = None
        self.teljes = None               # az időre menő futam hossza
        self.kesz = set()                # ami ebben a szakaszban már elhangzott
        self.ota = {}                    # feltétel -> mióta áll fenn
        self.forro = set()
        self.keverek = None
        self.boxbol = None
        self.box = None
        self.fel_kor = False

    def _egyszer(self, kulcs):
        if kulcs in self.kesz:
            return False
        self.kesz.add(kulcs)
        return True

    def _tart(self, kulcs, igaz, most, mp):
        """Igaz, ha a feltétel már legalább ennyi ideje folyamatosan fennáll."""
        if not igaz:
            self.ota.pop(kulcs, None)
            return False
        return most - self.ota.setdefault(kulcs, most) >= mp

    def lep(self, st, extra, auto, most):
        """→ az ebben a pillanatban esedékes mondatok (általában üres lista)."""
        ses, en, fazis = st.get("session") or {}, st.get("me") or {}, extra.get("phase")
        if fazis is None or fazis == 9 or st.get("paused"):
            return []
        regi, self.fazis = self.fazis, fazis
        verseny, box = ses.get("name") == "VERSENY", bool(auto.get("inPit"))
        if self.box and not box:
            self.boxbol = most
        self.box = box
        ki = []
        ki += self._rajt(fazis, extra.get("startIn"), box) if verseny else self._nyitas(regi, fazis, ses, box)
        if fazis == 6 and extra.get("yellowState") == 5 and self._tart("utolso_sarga", True, most, 0) and self._egyszer("sarga_vege"):
            ki.append(Szoveg("fcy_vege", "Ez a teljes pályás sárga utolsó köre. Készülj a zöldre!",
                             "Last lap under full course yellow. Get ready for green!", "flag"))
        if fazis != 6:
            self.kesz.discard("sarga_vege")
        if fazis == 5:
            ki += self._orak(ses, auto, verseny)
            ki += self._gumi(en, ses, most, box)
            ki += self._korlatozo(extra, en, most, box)
        else:
            self.maradt = None
        return ki

    # ---- rajt előtt ----
    def _rajt(self, fazis, indul, box):
        elozo, self.indul = self.indul, indul if fazis == 0 else None
        if fazis != 0 or not szam(indul):
            return []
        for n in (10, 30, 60):
            # a mérés 1-2 másodperccel csúszhat; ha már elmúlt a pillanat, nem mondjuk utólag
            if n - 4 < indul <= n and (elozo is None or elozo > indul - 1) and self._egyszer(f"indul{n}"):
                hu, en = f"{ido_hu(n)} az indulásig.".replace("1 perc", "Egy perc"), f"{ido_en(n)} to go."
                if box:                  # az autó még a garázsban áll: így a boxutcából kellene rajtolni
                    hu += " Ülj be, különben a boxutcából rajtolsz!"
                    en += " Get in the car or you'll start from the pit lane!"
                return [Szoveg(f"lmu_count_{n}", hu, en, "rc")]
        return []

    # ---- edzés, időmérő ----
    def _nyitas(self, regi, fazis, ses, box):
        if regi != 0 or fazis != 5 or not self._egyszer("nyitva"):
            return []
        if ses.get("name") == "IDŐMÉRŐ":
            return [Szoveg("session_open", "Elindult az időmérő, nyitva a boxutca.", "Qualifying has started, pit lane is open.", "rc")]
        return [Szoveg("session_open", "Nyitva a boxutca, mehetsz.", "Pit lane is open, you can go.", "rc")]

    # ---- óra ----
    def _orak(self, ses, auto, verseny):
        ido, elozo = ses.get("timeLeft"), self.maradt
        self.maradt = ido if szam(ido) and ido >= 0 else None
        if verseny and ses.get("maxLaps"):
            n, k = ses["maxLaps"], auto.get("laps") or 0
            if n >= 8 and k == n // 2 and self._egyszer("felido"):
                return [self._felido(auto, f"Még {n - k} kör.", f"{n - k} laps to go.")]
            return []
        if self.maradt is None:
            return []
        if verseny and self.teljes is None and not auto.get("laps"):
            self.teljes = ido
        if elozo is None or not 0 < elozo - ido < 5:
            return []
        if not verseny:
            for n in (300, 120):
                if ido <= n < elozo and self._egyszer(f"ido{n}"):
                    mi = ("időmérőből", "qualifying") if ses.get("name") == "IDŐMÉRŐ" else ("edzésből", "the session")
                    return [Szoveg("time_left", f"Még {ido_hu(n)} van az {mi[0]}.", f"{ido_en(n)} left in {mi[1]}.", "rc")]
            return []
        T = self.teljes
        if T and T >= 600 and ido <= T / 2 < elozo and self._egyszer("felido"):
            return [self._felido(auto, f"Még {ido_hu(T / 2)}.", f"{ido_en(T / 2)} to go.")]
        for n in (300, 600, 1800) + tuple(range(3600, 24 * 3600, 3600)):
            if ido <= n < elozo and (not T or (n < T / 2 - 90 if n < 3600 else n < T * .95 and abs(n - T / 2) > 90)) and self._egyszer(f"ido{n}"):
                return [Szoveg("time_left", f"Még {ido_hu(n)} van a futamból.", f"{ido_en(n)} left in the race.", "rc")]
        return []

    @staticmethod
    def _felido(auto, hu, en):
        g = auto.get("gap")
        if (auto.get("pos") or 0) > 1 and szam(g) and .5 < g < 600 and not auto.get("lapsBehind"):
            hu += f" Az első {g:.0f} másodperccel van előtted."
            en += f" The leader is {g:.0f} seconds ahead."
        return Szoveg("half_time", "Féltáv! " + hu, "Half distance! " + en, "rc")

    # ---- gumik ----
    def _gumi(self, en, ses, most, box):
        t = en.get("tyres") or []
        if len(t) != 4 or box:
            self.ota.pop("eso", None)
            self.ota.pop("slick", None)
            return []
        kop = [x.get("wear") for x in t]
        if all(szam(k) for k in kop) and min(kop) > .9:
            self.kesz -= {f"kopas{h}" for h in KOPAS}      # új gumik
        elif all(szam(k) and 0 <= k <= 1 for k in kop):
            i = min(range(4), key=lambda k: kop[k])
            for h in reversed(KOPAS):
                if 0 < kop[i] <= h and self._egyszer(f"kopas{h}"):
                    self.kesz |= {f"kopas{x}" for x in KOPAS if x > h}
                    return [Szoveg("tyre_wear", f"A {KEREK_HU[i]} gumi már csak {round(kop[i] * 100)} százalékos.",
                                   f"The {KEREK_EN[i]} tyre is down to {round(kop[i] * 100)} percent.", "dmg")]
        ho = [max([v for v in (x.get("temps") or []) if szam(v)] or [0]) for x in t]
        self.forro = {i for i in self.forro if ho[i] > HULT}
        for i in range(4):
            if self._tart(f"forro{i}", ho[i] >= FORRO, most, 8) and not self.forro:
                self.forro.add(i)
                return [Szoveg("tyre_hot", f"Túlmelegszik a {KEREK_HU[i]} gumi, kíméld egy kicsit.",
                               f"The {KEREK_EN[i]} tyre is overheating, look after it.", "dmg")]
        viz = ses.get("wetAvg")
        kev = str(t[0].get("compound") or "").upper()
        if not szam(viz) or not kev:
            return []
        eso = "WET" in kev or "RAIN" in kev
        if self._tart("eso", eso and viz <= SZARAZ and not (ses.get("rain") or 0) > .02, most, 30) and self._egyszer("eso"):
            return [Szoveg("wrong_tyres", "Száraz a pálya, és esőgumi van rajtad.", "The track is dry and you are on wets.", "rc")]
        if self._tart("slick", not eso and viz >= VIZES, most, 20) and self._egyszer("slick"):
            return [Szoveg("wrong_tyres", "Vizes a pálya, és száraz gumi van rajtad. Óvatosan!", "The track is wet and you are on slicks. Careful!", "rc")]
        if viz <= SZARAZ:
            self.kesz -= {"csuszos", "slick"}
        elif viz >= CSUSZOS:
            self.kesz.discard("eso")
            if self._tart("csuszos", True, most, 5) and self._egyszer("csuszos"):
                return [Szoveg("slippery", "Csúszós a pálya, óvatosan!", "The track is slippery, careful!", "rc")]
        return []

    # ---- boxutcai sebességkorlátozó ----
    def _korlatozo(self, extra, en, most, box):
        kint = not box and self.boxbol is not None and most - self.boxbol < 25
        if self._tart("korlat", kint and bool(extra.get("limiter")) and (en.get("speed") or 0) > 30, most, 2):
            if self._egyszer("korlat"):
                return [Szoveg("limiter_off", "Kapcsold ki a sebességkorlátozót!", "Turn off the speed limiter!", "rc")]
        if box:
            self.kesz.discard("korlat")
        return []
