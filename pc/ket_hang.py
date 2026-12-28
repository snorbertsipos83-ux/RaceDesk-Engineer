"""Két hang a rádión, előre elkészített felvételekből (mint a Crew Chief): a versenyigazgató a hivatalos üzeneteket mondja,
a versenymérnök a többit. A mondatok kész darabokból állnak össze, ehhez nem kell sem internet, sem ElevenLabs-kulcs.
Ha egy üzenethez nincs minden darab meg, None az eredmény, és a rádió a megszokott módon (ElevenLabs) szól."""
import json
import os
import re
import sys

import korhang
from kiejtes import szam

IGAZGATO, MERNOK = "igazgato", "mernok"
RS = 0            # szünet (ms) egybetartozó darabok között
KIS = 70
MONDAT = 230


def _norm(s):
    return " ".join(re.findall(r"\w+", str(s or "").casefold()))


def betolt():
    """(szerep, szöveg) -> mp3-bájtok; hang-azonosítók szerepenként.
    Minden felvétel egyetlen fájlban van (hangok.dat), hogy a frissítésnek ne több száz kis fájlt kelljen letöltenie."""
    for alap in (os.path.dirname(os.path.abspath(__file__)), getattr(sys, "_MEIPASS", "")):
        mappa = os.path.join(alap, "gyari", "ket_hang")
        try:
            with open(os.path.join(mappa, "hangtar.json"), encoding="utf-8") as f:
                lista = json.load(f)["hangok"]
            with open(os.path.join(mappa, "hangok.dat"), "rb") as f:
                adat = f.read()
            fajlok, hangok, sorok, kulcsok, alnevek = {}, {}, [], {}, {}
            for h in lista:
                kezdet, hossz = h["hely"]
                hangja = adat[kezdet:kezdet + hossz]
                if len(hangja) == hossz > 500:
                    fajlok[(h["szerep"], h["szoveg"])] = hangja
                    hangok[h["szerep"]] = h["hang"]
                    sorok.append((h["nyelv"], h["szoveg"], h["hang"], hangja))
                    for k in h.get("alnev") or []:
                        alnevek[(h["szerep"], _norm(k))] = h["szoveg"]
                    for k in [h.get("kulcs")] + list(h.get("alnev") or []):      # alnév: a játék több, azonos értelmű szövege egy felvételt kap
                        kulcsok.setdefault(_norm(k), (h["szerep"], h["szoveg"]))
            if fajlok:
                return Csomag(fajlok, hangok, sorok, kulcsok, alnevek)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


# rádiókód -> a versenyigazgató mondata(i). A „@” helyére az autód száma kerül.
KODOK = {
    "fcy": ["Teljes pályás sárga. Lassíts a megengedett tempóra!"],
    "game_yellow_0": None,
    "green": ["Zöld zászló!"],
    "red": ["Piros zászló! Lassan a boxutcába."],
    "chk": ["Kockás zászló, vége a futamnak."],
    "blue": ["@", "Kék zászlót kaptál. Maradj az ideális íven, és engedd el a másik autót."],
    "formacio1": ["Zöld zászló, indul a felvezető kör."],
    "formacio2": ["Kövesd az előtted haladó autót, ne kígyózz túlzottan, és ne fékezz kiszámíthatatlanul."],
    "formacio_box": ["Zárva a boxutca.", "Várj a boxkijáratnál."],
    "rossz_irany": ["@", "Rossz irányba mész! Azonnal fordulj meg!"],
    "lap_deleted": ["@", "Ez a kör nem számít."],
    "lights_required": ["@", "Kapcsold fel a fényszórót!"],
    "rejoin_rc": ["@", "Óvatosan térj vissza a pályára."],
    "utolso_kor_elso": ["Az első helyen álló autó megkezdte az utolsó kört."],
    "slippery": ["Vigyázat, csúszós a pálya."],
    "lmu_pit_open": ["Nyitva a boxutca."],
    "lmu_pit_closed": ["Zárva a boxutca."],
    "lmu_lead_only": ["A boxutca nyitva a vezető körben lévő autóknak."],
    "lmu_flag_end": ["Kockás zászló, vége a futamnak."],
    "lmu_finished": ["A futam véget ért. Gyere vissza biztonságosan a boxutcába."],
    "lmu_dq": ["@", "Kizárva a versenyből."],
}
SAJAT = re.compile(r"figyelmen kívül hagy|kaptál|vezetés\.$|szabálytalan előzés|^figyelmeztetés|vagy\.$|mész|voltál|köröd|töltötted|"
                   r"villogás|hajtottál|álltál|teljesítetted|megszegted|haladtál|túllépted|előzted|húzódj|engedd|állsz|nem számít|"
                   r"büntetést\.$|kapcsold|gyorshajtás|szabálytalanság", re.I)


# a játék szövege, ha a csomagban rövidebb néven szerepel
ALNEV = {"penalty served": "letoltve", "entered closed pitlane (cannot make pitstop)": "entered closed pitlane", "formation lap": "begin formation lap",
         "wrong way": "You are driving the wrong way. Please turn around immediately.",
         "driving too slow": "warning: driving too slow"}


class Csomag:
    def __init__(self, fajlok, hangok, sorok, kulcsok=None, alnevek=None):
        self.fajlok, self.hangok, self.sorok = fajlok, hangok, sorok
        self.kulcsok = dict(kulcsok or {})        # a játék angol szövege -> (szerep, magyar mondat)
        if (IGAZGATO, "Kizárva a versenyből.") in fajlok:
            self.kulcsok["disqualified"] = (IGAZGATO, "Kizárva a versenyből.")
        for a, b in ALNEV.items():
            if _norm(b) in self.kulcsok:
                self.kulcsok.setdefault(_norm(a), self.kulcsok[_norm(b)])
        self.norm = {**(alnevek or {}), **{(sz, _norm(t)): t for sz, t in fajlok}}

    # ---- darabok ----
    def _van(self, szerep, szoveg):
        t = self.norm.get((szerep, _norm(szoveg)))
        return t

    def rajtszam(self, n):
        """8 -> „Nyolcas autó.”, 721 -> „Hétszáz” + „huszonegyes autó.”, 007 -> „Hetes autó.”; más számnál üres."""
        n = str(n or "").strip().lstrip("0")
        if not n.isdigit() or len(n) > 3:
            return []
        n = int(n)
        if n < 100:
            return [(f"{n}-es autó.", MONDAT)]
        if n % 100 == 0:
            return [(f"{n}-as autó.", MONDAT)]
        return [(str(n // 100 * 100), RS), (f"{n % 100}-es autó.", MONDAT)]

    def _igazgato(self, reszek, szamom):
        ki = []
        for r in reszek:
            if r == "@":
                ki += self.rajtszam(szamom)
            elif isinstance(r, tuple):
                ki.append(r)
            else:
                ki.append((r, MONDAT))
        return [(IGAZGATO, t, g) for t, g in ki]

    def _buntetes(self, tipus, mp, ok, szamom):
        """Büntetés darabokból: autó + büntetés + ok + teendő."""
        t = tipus.casefold().replace("-", " ")
        ok_hu = None
        if ok:
            from versenyiranyitas import OKOK
            o = OKOK.get(ok.strip().rstrip(".").casefold())
            if not o:
                return None                       # ismeretlen ok: inkább a teljes mondat szóljon élőben
            ok_hu = o.replace("nem töltöttünk le", "nem töltöttél le") + "."
        utasitas = []
        n = int(float(mp)) if mp and float(mp) > 0 else 0
        if "drive" in t:
            fo, utasitas = "Áthajtásos büntetés", ["Hajts át a boxutcán."]
        elif "stop" in t:
            fo = f"{n} másodperces stop-and-go büntetés" if n else "Stop-and-go büntetés"
            utasitas = ["Gyere vissza a boxutcába, és állj meg a boxhelyeden."]
        elif t.startswith("time"):
            fo = f"{n} másodperces időbüntetés" if n else "Időbüntetés"
        elif "longest" in t:
            fo = "Hosszú út büntetés"
        elif "disqual" in t or t in ("dq", "black flag"):
            fo = "Kizárás" if ok_hu else "Kizárva a versenyből."
        else:
            return None
        return ["@", (fo, KIS) if ok_hu else fo] + ([ok_hu] if ok_hu else []) + utasitas

    def _hivatalos(self, m, szamom):
        """A játék eredeti (angol) szövege alapján."""
        rc = " ".join(str(m.get("rc") or "").split())
        s = re.sub(r"^car\s+#?\d+\s*[:, -]*\s*", "", rc, flags=re.I)
        if m.get("code") == "track_limits":
            d = s.casefold().rstrip(". ")
            if d == "warning":
                return ["@", "Figyelmeztetés pályaelhagyásért."]
            if "invalid" in d or "deleted" in d:
                return ["@", "Pályaelhagyás, ezt a kört törölték."]
            if d.startswith("drive"):
                return self._buntetes("drive thru", 0, "exceeding track limits", szamom)
            return None
        x = re.search(r" received (.+?) penalty(?:,\s*([\d.]+)s)?.*? for (.+?)\.?$", s, re.I)
        if x and "served" not in s.casefold():
            mp = x[2] if "stop" in x[1].casefold() or "time" in x[1].casefold() else 0
            return self._buntetes(x[1], mp, x[3], szamom)
        if re.search(r"penalty.*(removed|cancel)", s, re.I) and " received " not in s:
            return ["A sportfelügyelő törölte a büntetést."]
        x = re.fullmatch(r"(\d+)s stop/go penalty for (.+?) - stop in your pitbox to serve\.?", s, re.I)
        if x:
            return self._buntetes("stop/go", x[1], x[2], szamom)
        x = re.fullmatch(r"(\d+) second time penalty for (.+?)\.?", s, re.I)
        if x:
            return self._buntetes("time", x[1], x[2], szamom)
        x = re.fullmatch(r"(drive-through penalty for|disqualified -) (.+?)\.?", s, re.I)
        if x:
            return self._buntetes("drive" if x[1][0] in "dD" and x[1][1] in "rR" else "disqualified", 0, x[2], szamom)
        x = re.fullmatch(r"(stop/go|drive-thru|time|longest line) penalty: ?(.+?)\.?", s, re.I)
        if x:
            return self._buntetes(x[1], 0, x[2], szamom)
        x = re.fullmatch(r"disqualified: ?(.+?)\.?", s, re.I)
        if x:
            return self._buntetes("disqualified", 0, x[1], szamom)
        return None

    # ---- mérnök: számok darabokból ----
    @staticmethod
    def _egesz(n):
        """0–999 az inventory darabjaival."""
        n = int(n)
        if n < 100:
            return [(szam(n, True), 12)]
        ki = [(szam(n // 100 * 100, True), 0)]
        return ki + ([(szam(n % 100, True), 12)] if n % 100 else [])

    def _tizedes(self, ertek, egyseg, veg=MONDAT):
        """„3,4” + „másodperc.” -> három · egész · négy · másodperc."""
        e, _, t = str(ertek).replace(".", ",").partition(",")
        t = (t or "0")[:1]
        if not e.isdigit() or not t.isdigit() or int(e) > 999:
            return None
        if int(e) == 0 and egyseg == "másodperc.":
            return self._egesz(int(t)) + [("tized.", veg)] if int(t) else [("Azonos tizeden belül.", veg)]
        ki = self._egesz(e)
        if int(t):
            ki += [("egész", 12)] + self._egesz(t)
        return ki + [(egyseg, veg)]

    def _hatrany(self, s):
        """„3,4 másodperc (…)” vagy „2 kör (…)”; a – azt jelenti, nincs ott senki."""
        s = s.strip()
        x = re.match(r"(\d+(?:[,.]\d+)?) másodperc", s)
        if x:
            mp = float(x[1].replace(",", "."))
            if mp >= 60:
                perc, marad = divmod(round(mp), 60)
                return self._egesz(perc) + ([("perc", 60)] + self._egesz(marad) + [("másodperc.", MONDAT)] if marad else [("perc.", MONDAT)])
            return self._tizedes(x[1], "másodperc.")
        x = re.match(r"(\d+) kör", s)
        return self._egesz(x[1]) + [("kör.", MONDAT)] if x else None

    def _mernok_szamos(self, m):
        t, kod = m.get("hu") or m.get("text") or "", m.get("code")
        if kod == "gaps":
            x = re.fullmatch(r"Előtted (.+), mögötted (.+)\.", t)
            if not x:
                return None
            ki = []
            for fej, ertek in (("Előtted", x[1]), ("Mögötted", x[2])):
                if ertek.strip() in ("–", "-"):
                    continue
                d = self._hatrany(ertek)
                if not d:
                    return None
                ki += [(fej, 40)] + d
            return ki or None
        if kod in ("fuel_low", "strat_veloss", "pitloss"):
            x = re.search(r"\d+(?:[,.]\d+)?", t)
            fej, veg = {"fuel_low": ("Az üzemanyag még", "körre elég."),
                        "strat_veloss": ("A virtuális energia fogy hamarabb, még", "körre elég."),
                        "pitloss": ("A mért boxveszteség ezen a pályán", "másodperc.")}[kod]
            d = self._tizedes(x[0], veg) if x else None
            return [(fej, 40)] + d if d else None
        if kod in ("time_left", "half_time"):
            x = re.fullmatch(r"(Féltáv! )?Még (\d+)( és fél)? (perc|óra|kör)( van (?:a futamból|az időmérőből|az edzésből))?\.( Az első (\d+) másodperccel van előtted\.)?", t)
            if not x or x[3] and (x[4] != "perc" or x[5]):
                return None
            ki = [("Féltáv!", MONDAT)] if x[1] else []
            ki += [("Még", 30)] + self._egesz(x[2]) + [("és fél perc." if x[3] else f"{x[4]}{x[5] or ''}.", MONDAT)]
            return ki + ([("Az első helyezett előnye", 40)] + self._egesz(x[7]) + [("másodperc.", MONDAT)] if x[6] else [])
        if kod == "dmg" and t.startswith("Kontakt! Sérülés:") and "," in t:
            return [("Kontakt! Több helyen is megsérült az autó.", MONDAT)]     # a pontos lista a képernyőn látszik
        if kod in ("slow_ahead", "stopped_ahead", "yellow_car") and t.startswith("Álló autó"):
            return [("Álló autó előtted, vigyázz!", MONDAT)]
        if m.get("kind") == "rival" and "kiállt a boxba" in t:
            x = re.match(r"(Az előtted|A mögötted) lévő ", t)
            return [(f"{x[1]} lévő autó kiállt a boxba.", MONDAT)] if x else None
        if m.get("kind") == "rival" and "kijött a boxból" in t:
            x = re.match(r"Az? (\d{1,3})-\w+ kijött a boxból, .*?(előtted|mögötted)\.$", t)
            return [("Rajtszám", 30)] + self._egesz(x[1]) + [(f"kijött a boxból, {x[2]}.", MONDAT)] if x else None
        if t.startswith("Vettem, de most nem érem el"):
            return [("Vettem, de most nem tudok rá válaszolni.", MONDAT)]
        if kod == "impact_ok":
            return [("Rendben vagyunk.", MONDAT)]
        if kod == "tyre_wear":
            x = re.fullmatch(r"(A .+ gumi már csak) (\d+) százalékos\.", t)
            return [(x[1], 40)] + self._egesz(x[2]) + [("százalékos.", MONDAT)] if x else None
        if kod in ("pos", "chk"):
            x = re.search(r"P(\d+)\.", t)
            return [(f"P{x[1]}.", MONDAT)] if x else None
        if kod == "lmu_result" or t.startswith("LMU végeredmény"):
            x = re.search(r"(\d+)\. hely", t)
            if x and t.startswith("LMU"):
                return [("Végeredmény,", KIS), (f"P{x[1]}.", MONDAT)]
        if kod in ("lap", "pb"):
            return korhang.compose(t, kod) or None
        if kod == "pb_best":
            d = korhang.compose(t.split("!")[0] + "!", "pb")
            return d or None
        return None

    # ---- a teljes üzenet ----
    def szerep(self, m):
        """Ki mondja az üzenetet, ha élőben kell elkészíteni?"""
        kod = m.get("code") or ""
        if kod in KODOK and kod != "game_yellow_0" or kod in ("sector_yellow", "sector_yellow_here", "sector_yellow_most", "game_yellow", "sector_clear", "multi_yellow"):
            return IGAZGATO
        if m.get("kind") == "rc" and m.get("rc"):
            return self.kulcsok.get(_norm(self._cel_nelkul(m["rc"])), (IGAZGATO,))[0]
        t = m.get("hu") or m.get("text") or ""
        return IGAZGATO if self._van(IGAZGATO, t) and not self._van(MERNOK, t) else MERNOK

    @staticmethod
    def _cel_nelkul(rc):
        return re.sub(r"^car\s+#?\d+\s*[:, -]*\s*", "", " ".join(str(rc or "").split()), flags=re.I)

    def reszek(self, m, szamom="", szoveg=None):
        """Rádióüzenet -> [(szerep, szöveg, szünet)], vagy [] ha a kész felvételekből nem rakható össze maradéktalanul."""
        d = self.darabok(m, szamom, szoveg)
        return [(s, t, g) for s, t, g, _ in d] if all(x[3] for x in d) else []

    def darabok(self, m, szamom="", szoveg=None):
        """[(szerep, szöveg, szünet, felvétel vagy None)] – a None darabot élőben kell elkészíteni a szerep hangján."""
        kod, t = m.get("code") or "", m.get("hu") or m.get("text") or ""
        ki = None
        szektor = m.get("sector")
        if kod == "sector_yellow_here" and szektor in (1, 2, 3):
            ki = self._igazgato([f"Sárga a te szektorodban, {'az' if szektor == 1 else 'a'} {szektor}. szektorban! Ne előzz!"], szamom)
        elif kod == "sector_yellow_most":
            ki = self._igazgato(["Sárga zászló!"], szamom)
        elif kod in ("sector_yellow", "game_yellow", "sector_clear") and szektor in (1, 2, 3):
            az = "az" if szektor == 1 else "a"
            ki = self._igazgato([f"{az.capitalize()} {szektor}. szektor tiszta." if kod == "sector_clear"
                                 else f"Sárga zászló {az} {szektor}. szektorban!"], szamom)
        elif kod == "multi_yellow":
            ki = self._igazgato([f"Sárga zászló {'az' if s == 1 else 'a'} {s}. szektorban!" for s in m.get("sectors") or []], szamom)
        elif kod.startswith("lmu_count_"):
            n = kod.rsplit("_", 1)[1]
            if "indulásig" in t and n in ("10", "30", "60"):
                ki = self._igazgato(["Egy perc múlva indul a felvezető kör." if n == "60" else f"{n} másodperc múlva indul a felvezető kör."], szamom)
        elif (kod == "lmu_flag_end" and "vége a" in t) or (m.get("rc") and "Kockás zászló" in t and "futam" not in t):
            ki = self._igazgato(["Kockás zászló."], szamom)      # edzés vagy időmérő vége, nem a futamé
        elif kod == "session_open":
            ki = self._igazgato((["Elkezdődött az időmérő."] if "időmérő" in t else []) + ["Nyitva a boxutca."], szamom)
        elif KODOK.get(kod):
            ki = self._igazgato(KODOK[kod], szamom)
            hely = re.search(r"Helyezés: P(\d+)\.$", t) if kod == "lmu_finished" else None
            if hely:
                ki += [(MERNOK, "Helyezés,", KIS), (MERNOK, f"P{hely[1]}.", MONDAT)]
            if kod == "chk":
                ki += [(MERNOK, a, g) for a, g in self._mernok_szamos(m) or []]
        elif m.get("rc"):
            cel = re.match(r"car\s+#?(\d+)\b", str(m["rc"]), re.I)
            szamom = cel[1] if cel else szamom      # ha a játék megnevezi az autót, azt mondjuk
            h = self._hivatalos(m, szamom)
            if h:
                ki = self._igazgato(h, szamom)
        if ki is None and m.get("rc") and m.get("kind") == "rc" and kod != "track_limits":
            s = self._cel_nelkul(m["rc"])
            szerep, kesz = self.kulcsok.get(_norm(s), (None, None))
            if szerep == IGAZGATO:
                ki = self._igazgato((["@"] if SAJAT.search(kesz) else []) + [kesz], szamom)
            elif szerep:
                ki = [(MERNOK, kesz, MONDAT)]
        if ki is None and m.get("kind") == "rc":
            for jelolt in (t, szoveg):
                kesz = self._van(IGAZGATO, jelolt)
                if kesz:
                    ki = self._igazgato((["@"] if m.get("rc") and SAJAT.search(kesz) else []) + [kesz], szamom)
                    break
        if ki is None:
            d = self._mernok_szamos(m)
            if d:
                ki = [(MERNOK, a, g) for a, g in d]
        if ki is None:
            for jelolt in (szoveg, t):
                kesz = jelolt and self._van(MERNOK, jelolt)
                if kesz:
                    ki = [(MERNOK, kesz, MONDAT)]
                    break
        if ki is None:
            for jelolt in (szoveg, t):
                kesz = jelolt and self._van(IGAZGATO, jelolt)      # hivatalos mondat (zászló, törölt kör): mindig az igazgató hangján
                if kesz:
                    ki = [(IGAZGATO, kesz, MONDAT)]
                    break
        if not ki:
            return []
        kesz = []
        for szerep, a, g in ki:
            b = a if (szerep, a) in self.fajlok else self._van(szerep, a)
            kesz.append((szerep, b or a, g, self.fajlok[(szerep, b)] if b else None))
        return kesz if any(x[3] for x in kesz) else []

    def hangok_uzenethez(self, m, szamom="", szoveg=None):
        r = self.reszek(m, szamom, szoveg)
        return [self.fajlok[(s, t)] for s, t, _ in r], [g for _, _, g in r]
