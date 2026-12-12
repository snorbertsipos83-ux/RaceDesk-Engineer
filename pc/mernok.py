# -*- coding: utf-8 -*-
"""
RaceDesk Engineer – versenymérnök
================================
Két réteg:
  1) Szabály alapú rádió (mindig működik, API-kulcs nélkül is): zászlók szektoronként, FCY/SC,
     piros, leintés, kék zászló / közeledő gyorsabb autó, üzemanyag, új legjobb kör, helyezés, hátrányok.
  2) Claude-alapú mérnök (Anthropic API-kulccsal): körönként egy rövid, átgondolt rádióüzenet,
     valamint részletes kiértékelés kérésre / kiálláskor / a szakasz végén.
A tudásbázis (a pilóta szakirodalmi listájából készült kivonat) a RaceDesk_adatok/tudasbazis.md fájlban van.
"""
import json
import re
import math
import os
import queue
import threading
import time
import urllib.error
import urllib.request

from naplo import Naplo
from archivum import Archivum
import setup_nevek
import coach
import palyak
from versenyiranyitas import esemeny_kulcs, esemeny_mondat, mernok_mondat

API_URL = "https://api.anthropic.com/v1/messages"
OSZTALY_RANG = {"HY": 0, "P2": 1, "P3": 2, "GTE": 3, "GT3": 4}

SZOVEG = {
    "hu": {
        "sector_yellow": "Sárga zászló {nevelo} {s}. szektorban!",
        "sector_clear": "{Nevelo} {s}. szektor tiszta.",
        "fcy": "Full course yellow! Lassíts, tartsd a tempót a delta szerint.",
        "green": "Zöld, zöld, zöld! Mehet!",
        "red": "Piros zászló, a futamot megállították. Lassan a boxba.",
        "chk": "Kockás zászló, leintés! Helyezés: P{pos}.",
        "blue_car": "Kék zászló: közeledik mögötted {cnev} {cls}, rajtszám {num}, {gap} másodperc.",
        "blue_car_nev": "Kék zászló: közeledik mögötted {cnev} {cls}, {nev}, {gap} másodperc.",
        "dmg": "Kontakt! Sérülés: {hol}.",
        "sp_left": "Autó balról!", "sp_right": "Autó jobbról!", "sp_three": "Három széles, középen vagy!",
        "sp_clear_left": "Tiszta balra.", "sp_clear_right": "Tiszta jobbra.", "sp_clear": "Tiszta.",
        "sector_yellow_here": "Sárga zászló a te szektorodban, {nevelo} {s}. szektorban! Lassíts, ne előzz!",
        "sector_yellow_ahead": "Sárga zászló előtted, {nevelo} {s}. szektorban.",
        "slow_ahead": "Lassú autó előtted, kb. {m} méterre! ({nev})",
        "stopped_ahead": "Álló autó előtted, kb. {m} méterre! ({nev})",
        "game_msg": "A játék üzenete: {t}",
        "pilot_nokey": "Vettem az üzenetet, de AI-kulcs nélkül nem tudok rá válaszolni. A kulcsot a gépen, a Mérnök fülön add meg.",
        "pilot_err": "Vettem, de most nem érem el az AI-t, próbáld újra.",
        "sp_behind": "Autó szorosan mögötted.", "sp_off": "Lecsúsztál! Óvatosan vissza a pályára.",
        "sp_spin": "Megpördültél! Nézz körül, mielőtt visszaállsz.", "sp_slow": "Lassú autó előtted, vigyázz!",
        "flat": "Defekt: {hol} kerék. Gyere be a boxba!",
        "detached": "Levált egy alkatrész. Figyelj az autóra, nézzük a tempót.",
        "blue": "Kék zászló, engedd el a gyorsabb autót.",
        "pb": "Új legjobb kör: {lap}!",
        "setup_valt": "Látom, állítottunk: {valt}. Figyelem, hogyan hat.",
        "coach": "{hol} {d} másodpercet vesztettél: {ok}.",
        "coach_pb_hol": "Szép kör! A legtöbbet {hol} nyerted, {d} másodpercet.",
        "setup_jobb": "Az új beállítással ({valt}) átlagosan {d} másodperccel gyorsabb vagy. Ez bevált.",
        "setup_rosszabb": "Az új beállítással ({valt}) átlagosan {d} másodperccel lassabb vagy. Érdemes lehet visszaállni.",
        "setup_ugyanaz": "Az új beállítással ({valt}) a köridő gyakorlatilag ugyanannyi.",
        "lap": "Köridő {lap}, {d} a legjobbhoz.",
        "pos": "Helyezés: P{pos}.",
        "gaps": "Előtted {a}, mögötted {b}.",
        "gap_ahead": "{g} másodperc (rajtszám {num})",
        "gap_ahead_nev": "{g} másodperc ({nev})",
        "fuel_box": "Üzemanyag! Ebben a körben gyere be a boxba!",
        "fuel_low": "Az üzemanyag még {l} körre elég.",
        "kb_missing": "",
        "radio_sys": "Te egy tapasztalt endurance-versenymérnök vagy a Le Mans Ultimate szimulátorban. Magyarul beszélsz, tegezed a pilótát, rövid rádióüzeneteket mondasz.",
        "lang_name": "magyar",
    },
    "en": {
        "sector_yellow": "Yellow flag in sector {s}!",
        "sector_clear": "Sector {s} is clear.",
        "fcy": "Full course yellow! Slow down, follow the delta.",
        "green": "Green, green, green! Go!",
        "red": "Red flag, session stopped. Bring it slowly to the pits.",
        "chk": "Chequered flag! Position P{pos}.",
        "blue_car": "Blue flag: car {num}, {cls}, closing behind, {gap} seconds.",
        "blue_car_nev": "Blue flag: {nev}, {cls}, closing behind, {gap} seconds.",
        "dmg": "Contact! Damage: {hol}.",
        "sp_left": "Car left!", "sp_right": "Car right!", "sp_three": "Three wide, you're in the middle!",
        "sp_clear_left": "Clear left.", "sp_clear_right": "Clear right.", "sp_clear": "Clear.",
        "sector_yellow_here": "Yellow flag in your sector, sector {s}! Slow down, no overtaking!",
        "sector_yellow_ahead": "Yellow flag ahead, in sector {s}.",
        "slow_ahead": "Slow car ahead, about {m} metres! ({nev})",
        "stopped_ahead": "Stopped car ahead, about {m} metres! ({nev})",
        "game_msg": "Game message: {t}",
        "pilot_nokey": "Copy, but I can't answer without an AI key. Enter it on the PC, on the Engineer tab.",
        "pilot_err": "Copy, but I can't reach the AI right now, try again.",
        "sp_behind": "Car close behind.", "sp_off": "You're off! Rejoin carefully.",
        "sp_spin": "You spun! Look before you rejoin.", "sp_slow": "Slow car ahead, careful!",
        "flat": "Puncture: {hol} tyre. Box, box!",
        "detached": "A part came off. Watch the car, we'll check the pace.",
        "blue": "Blue flag, let the faster car through.",
        "pb": "New personal best: {lap}!",
        "setup_valt": "I see we changed the setup: {valt}. I'll watch how it works.",
        "coach": "{hol} you lost {d} seconds: {ok}.",
        "coach_pb_hol": "Nice lap! You gained the most {hol}, {d} seconds.",
        "setup_jobb": "With the new setup ({valt}) you are {d} seconds a lap faster on average. That worked.",
        "setup_rosszabb": "With the new setup ({valt}) you are {d} seconds a lap slower on average. Consider going back.",
        "setup_ugyanaz": "With the new setup ({valt}) the lap time is practically the same.",
        "lap": "Lap time {lap}, {d} to your best.",
        "pos": "Position P{pos}.",
        "gaps": "Ahead {a}, behind {b}.",
        "gap_ahead": "#{num} {g} seconds",
        "gap_ahead_nev": "{nev} {g} seconds",
        "fuel_box": "Fuel! Box this lap, box this lap!",
        "fuel_low": "Fuel for {l} more laps.",
        "kb_missing": "",
        "radio_sys": "You are an experienced endurance race engineer in the Le Mans Ultimate simulator. You speak English and give short radio messages to your driver.",
        "lang_name": "English",
    },
}
CLS_NEV = {"HY": "Hypercar", "P2": "LMP2", "P3": "LMP3", "GTE": "GTE", "GT3": "GT3"}


def fmt_kor(t):
    if not t or t <= 0:
        return "–"
    m = int(t // 60)
    return f"{m}:{t - m * 60:06.3f}" if m else f"{t:.3f}"


def setup_kivonat(gr):
    """A garázsbeállítás állítható értékei a mérnöknek (nem állítható / N/A nélkül)."""
    try:
        gv = gr["/rest/garage/UIScreen/CarSetupOverview"]["carSetup"]["garageValues"]
    except (TypeError, KeyError):
        return "nincs adat (a játék REST felülete nem válaszolt)"
    ki = {}
    for k, v in gv.items():
        if not isinstance(v, dict) or v.get("available") is False:
            continue
        sz = str(v.get("stringValue", "")).strip()
        if sz and sz not in ("N/A", "Non-adjustable", "Detached", "Fixed"):
            ki[k.replace("VM_", "").replace("WM_", "")] = sz
    return ki


class Ketnyelvu(str):
    """Rádióüzenet a szerver nyelvén, mellette magyarul és angolul is."""
    def __new__(cls, alap, hu, en):
        o = str.__new__(cls, alap)
        o.hu, o.en = hu, en
        return o


# a T() paramétereinek angol megfelelője (sérülés helye, kerék, kategória)
EN_SZO = {"elöl": "front", "bal elöl": "front left", "bal oldalt": "left side", "bal hátul": "rear left", "hátul": "rear",
          "jobb hátul": "rear right", "jobb oldalt": "right side", "jobb elöl": "front right",
          "bal első": "front left", "jobb első": "front right", "bal hátsó": "rear left", "jobb hátsó": "rear right"}


def vezeteknev(c):
    """Ha nincs valódi rajtszám (egyedi csapat), a pilótát a vezetéknevével nevezzük meg."""
    n = (c.get("name") or "").strip()
    return n.split()[-1] if n else "?"


class Mernok:
    def __init__(self, beall, adatmappa):
        self.beall = beall
        self.mappa = adatmappa
        self.uzenetek = []          # rádió-napló: {id, t, text, kind}
        self.kov_id = 1
        self.utoljara = {}          # kulcs -> idő (ismétlés-gátlás)
        self.elozo = None
        self.fuggo_kor = None       # kör vége, aminek az ideje még nem érkezett meg (a játék késve írja be)
        self.spot = {"bal": False, "jobb": False, "valt": 0.0, "off": False, "mogott": False}
        self.korok = []             # saját körök összefoglalója (kiértékeléshez)
        self.kiertekeles = {"text": "", "t": 0, "busy": False, "err": ""}
        self.llm_allapot = ""
        self.mogotte_tav = {}       # autó id -> előző távolság mögöttem (közeledés)
        self.q = queue.Queue()
        self.kb = self._kb_betolt()
        self.naplo = Naplo(adatmappa)   # dátum szerinti edzés- és futamnapló (RaceDesk_adatok/naplo)
        self.archiv = Archivum(adatmappa)   # kereshető archívum: minden kör, időjárás, beállítás (RaceDesk_adatok/archivum)
        threading.Thread(target=lambda: self.archiv.import_naplo(self.naplo.mappa), daemon=True).start()
        self.knev = palyak.KanyarNevek(adatmappa)     # kanyarnevek pályánként (kézi + beépített)
        self.palya_info = None                        # a pálya kanyarjai a legjobb körödből (Telemetria fül, mérnök)
        threading.Thread(target=self._llm_szal, daemon=True).start()

    # ---------------- beállítások ----------------
    @property
    def nyelv(self):
        return "en" if str(self.beall.get("nyelv", "hu")).lower().startswith("en") else "hu"

    def api_kulcs(self):
        return (self.beall.get("anthropic_api_kulcs") or os.environ.get("ANTHROPIC_API_KEY") or "").strip()

    def _kb_betolt(self):
        ut = os.path.join(self.mappa, "tudasbazis.md")
        try:
            with open(ut, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    def T(self, kulcs, **kw):
        if "cls" in kw:  # magyar névelő kiejtés szerint: az LMP2 (el-em-pé), a Hypercar, a GTE (gé)
            kw.setdefault("cnev", "az" if str(kw["cls"])[:1] in "LAEIOUÁÉÍÓÖŐÚÜŰFMNRSX" else "a")
        if "s" in kw:   # magyar névelő: az 1. / az 5., a 2. / a 3.
            az = str(kw["s"])[0] in "15"
            kw.setdefault("nevelo", "az" if az else "a")
            kw.setdefault("Nevelo", "Az" if az else "A")
        # mindkét nyelven elkészül: minden eszköz a saját nyelvén mutatja / mondja
        kw_hu = {k: (v.hu if isinstance(v, Ketnyelvu) else v) for k, v in kw.items()}
        hu = SZOVEG["hu"][kulcs].format(**kw_hu)
        kw_en = {k: (v.en if isinstance(v, Ketnyelvu) else re.sub(r"(\d),(\d)", r"\1.\2", v) if isinstance(v, str) else v) for k, v in kw.items()}
        kw_en = {k: ", ".join(EN_SZO.get(x, x) for x in v.split(", ")) if isinstance(v, str) else v for k, v in kw_en.items()}
        en = SZOVEG["en"][kulcs].format(**kw_en)
        return Ketnyelvu(hu if self.nyelv == "hu" else en, hu, en)

    # ---------------- rádió ----------------
    def mond(self, text, kind="info", kulcs=None, szunet=0.0, rc=None):
        most = time.time()
        if kulcs:
            if most - self.utoljara.get(kulcs, 0) < szunet:
                return
            self.utoljara[kulcs] = most
        uz = {"id": self.kov_id, "t": most, "text": str(text), "kind": kind, "lang": self.nyelv}
        if isinstance(text, Ketnyelvu):
            uz["hu"], uz["en"] = text.hu, text.en
        if rc:
            uz["rc"] = rc                      # a versenyirányítás eredeti, hivatalos szövege (képernyőre)
        self.uzenetek.append(uz)
        self.kov_id += 1
        self.uzenetek = self.uzenetek[-60:]
        if kind not in ("spot",):
            self.naplo.radio(str(text))

    def pilota_uzenet(self, szoveg, forras="irasos"):
        """A pilóta üzenete (írásban vagy rádión): bekerül a rádiónaplóba, és a mérnök válaszol rá."""
        self.mond(szoveg, "pilot")
        if not self.api_kulcs():
            self.mond(self.T("pilot_nokey"), "engineer")
            return
        self.q.put(("kerdes", szoveg))

    def allapot(self):
        return {"radio": self.uzenetek[-25:], "lang": self.nyelv, "hasKey": bool(self.api_kulcs()),
                "kb": len(self.kb), "llm": self.llm_allapot, "debrief": self.kiertekeles,
                "coach": getattr(self, "coach_eredmeny", None),
                "palya": {k: v for k, v in self.palya_info.items() if k != "kulcs"} if self.palya_info else None}

    # ---------------- fő lépés (minden frissítéskor) ----------------
    def lepes(self, st, extra):
        """st: a képernyőnek küldött állapot; extra: nyers zászló- és szakaszadatok."""
        if not st or "cars" not in st or not st.get("me"):
            return
        me_car = next((c for c in st["cars"] if c.get("me")), None)
        if not me_car:
            return
        if self.naplo.szakasz(st["session"].get("track"), st["session"].get("name"), st["me"].get("carName")):
            self.korok = []             # új szakasz (más pálya / szakasz / autó): tiszta lap
        sid = self.archiv.szakasz(st["session"].get("track"), st["session"].get("name"), st["me"].get("carName"),
                                  st["me"].get("team") or me_car.get("team") or "", me_car.get("num") or "", me_car.get("cls") or "")
        if sid != getattr(self, "_palya_szakasz", None):
            self._palya_szakasz = sid                  # új szakasz: a pálya kanyarjai a korábbi legjobb körödből
            if not self.palya_info or self.palya_info.get("palya") != st["session"].get("track"):
                self.palya_info = None
            threading.Thread(target=self.palya_frissit, args=(st, True), daemon=True).start()
        e = self.elozo
        fazis, sz_flag, blue = extra.get("phase"), extra.get("sectorFlags", [0, 0, 0]), extra.get("blue", False)
        rend = self.beall.get("szektor_zaszlo_sorrend", "rf2")  # rf2: [0]=3. szektor, [1]=1., [2]=2.
        szektor_nev = (lambda i: {0: 3, 1: 1, 2: 2}[i]) if rend == "rf2" else (lambda i: i + 1)
        if e:
            # --- zászlók ---
            if fazis != e["phase"]:
                if fazis == 6:
                    self.mond(self.T("fcy"), "flag", "fcy", 5)
                elif fazis == 5 and e["phase"] in (6, 4, 3):
                    self.mond(self.T("green"), "flag", "green", 5)
                elif fazis == 7:
                    self.mond(self.T("red"), "flag", "red", 5)
                elif fazis == 8:
                    self.mond(self.T("chk", pos=me_car["pos"]), "flag", "chk", 60)
                    self.kiertekeles_kerese("leintes")
            self._sarga(st, me_car, sz_flag, extra.get("mySector") or 0, szektor_nev)
            # --- lassú / álló autó előtted (pontos távolsággal) ---
            self._lassu_elottem(st, me_car)
            # --- a játék saját üzenetei (büntetés, szembeforgalom, boxutca…) ---
            for t in extra.get("gameMsgs") or []:
                self._jatek_uzenet(t)
            # az LMU eseménynaplója: mindent naplózunk, de csak a versenyirányítás ismert szövegeit mondjuk be
            # az LMU eseménynaplója: mindent naplózunk; a rád vonatkozó büntetést / pályaelhagyást a mérnök azonnal elmondja
            lattam = getattr(self, "_esemeny_lattam", None)
            if lattam is None:
                lattam = self._esemeny_lattam = set()
            for esem in extra.get("streamMsgs") or []:
                k = esemeny_kulcs(esem["nyers"])
                if k in lattam:
                    continue                    # a játék ugyanazt a sort többször is kiadja
                lattam.add(k)
                if len(lattam) > 5000:
                    lattam.clear()
                self._nyers_naplo("stream", esem["nyers"])
                r = esemeny_mondat(esem["nyers"], me_car.get("name") or "", me_car.get("id"))
                if r:
                    hu, hivatalos = r
                    hivatalos = re.sub(r"\s*Result:.*$", "", hivatalos).strip()
                    self.mond(Ketnyelvu(hu if self.nyelv == "hu" else hivatalos, hu, hivatalos), "rc", "rc:" + k, 5, rc=hivatalos)
            # --- spotter ---
            self._spotter(extra.get("spot"))
            # --- sérülés ---
            self._serules(st["me"].get("damage"), e["me"].get("damage"))
            # --- kék zászló / közeledő gyorsabb autó ---
            self._kek(st, me_car, blue)
            # --- kör vége ---
            me, pme = st["me"], e["me"]
            if me["lap"] != pme["lap"]:
                # a köridő gyakran csak a körváltás után néhány tized mp-cel érkezik; érvénytelen kör esetén 0 marad
                self.fuggo_kor = {"t": time.time(), "regi": pme.get("lastLap", 0), "kor": me["lap"] - 1}
            if self.fuggo_kor:
                uj = me.get("lastLap", 0)
                friss = uj > 0 and abs(uj - self.fuggo_kor["regi"]) > 1e-3
                if friss or time.time() - self.fuggo_kor["t"] > 4:
                    self._kor_vege(st, me_car, me, ervenyes=friss, kor=self.fuggo_kor["kor"])
                    self.fuggo_kor = None
            # --- helyezés ---
            if st["session"]["name"] == "VERSENY" and me_car["pos"] != e["pos"]:
                self.mond(self.T("pos", pos=me_car["pos"]), "pos", "pos", 8)
        self.elozo = {"phase": fazis, "sectorFlags": list(sz_flag), "me": dict(st["me"]), "pos": me_car["pos"]}

    def _sarga(self, st, me_car, sz_flag, sajat, szektor_nev):
        """Sárga zászló úgy, ahogy a játék versenyirányítója mutatja: csak a te szektorodban, vagy ha 400 m-en belül
        érsz a következő sárga szektorba; a boxban / garázsban nem. A pár másodperces villogást kiszűri
        (legalább 2 mp-ig kell fennállnia), a „tiszta” csak bemondott sárga után jön, szektoronként legfeljebb félpercenként."""
        most = time.time()
        S = getattr(self, "_sarga_all", None)
        if S is None:
            S = self._sarga_all = {i: {"ota": None, "mondva": False, "utolso": 0.0, "tiszta_ota": None} for i in range(3)}
        boxban = bool(me_car.get("inPit")) or (st["me"].get("speed") or 0) < 5
        L = st.get("trackLen") or 0
        hatar = st.get("sectors") or []                 # [1. szektor vége, 2. szektor vége] méterben
        d = me_car.get("lapDist") or 0
        kov = {1: 2, 2: 3, 3: 1}.get(sajat, 0)
        vege = {1: hatar[0] if len(hatar) > 0 else None, 2: hatar[1] if len(hatar) > 1 else None, 3: L or None}.get(sajat)
        kozel_kov = vege is not None and 0 <= (vege - d) % (L or 1) < 400
        for i in range(3):
            sz, a = szektor_nev(i), S[i]
            sarga = sz_flag[i] == 1
            if sarga:
                a["tiszta_ota"] = None
                a["ota"] = a["ota"] or most
                ram_tartozik = sz == sajat or (sz == kov and kozel_kov)
                if not a["mondva"] and most - a["ota"] >= 2.0 and ram_tartozik and not boxban and most - a["utolso"] > 30:
                    self.mond(self.T("sector_yellow_here" if sz == sajat else "sector_yellow_ahead", s=sz), "flag")
                    a["mondva"], a["utolso"] = True, most
            else:
                if a["ota"] and not a["mondva"] and most - a["ota"] >= 2.0:
                    self.mond(self.T("sector_yellow", s=sz), "log")      # rád nem tartozott: csak a naplóba
                a["ota"] = None
                if a["mondva"]:
                    a["tiszta_ota"] = a["tiszta_ota"] or most
                    if most - a["tiszta_ota"] >= 3.0:
                        self.mond(self.T("sector_clear", s=sz), "log" if boxban else "flag")
                        a["mondva"], a["tiszta_ota"] = False, None

    def _lassu_elottem(self, st, me_car):
        """Lassú vagy álló autó a pályán előtted (nem a boxban), 1 km-en belül – a sebességet a megtett útból számoljuk."""
        most = time.time()
        L = st.get("trackLen") or 0
        elozo = getattr(self, "_autopoz", {})
        uj = {}
        sajat_seb = (st["me"].get("speed") or 0) / 3.6
        for c in st["cars"]:
            uj[c["id"]] = (most, c.get("total", 0))
            if c.get("me") or c.get("inPit") or L <= 0 or c["id"] not in elozo:
                continue
            t0, tot0 = elozo[c["id"]]
            if most - t0 < 0.2:
                uj[c["id"]] = (t0, tot0)
                continue
            seb = (c.get("total", 0) - tot0) / (most - t0)
            elotte = (c["lapDist"] - me_car["lapDist"]) % L
            if sajat_seb > 15 and 40 < elotte < 1000 and seb < 8:
                m = int(round(elotte / 50.0) * 50) or 50
                self.mond(self.T("stopped_ahead" if seb < 1.5 else "slow_ahead", m=m, nev=c.get("name", "")), "flag", f"lassu{c['id']}", 25)
        self._autopoz = uj

    def _jatek_uzenet(self, eredeti, forras="uzenet"):
        """A versenyirányítás (Race Control) üzenete: a képernyőn az eredeti, hivatalos szöveg látszik,
        a rádión a mérnök mondja el magyarul – ahogy a valóságban is."""
        t = " ".join(str(eredeti).split()).strip()
        if not t or len(t) < 3:
            return
        self._nyers_naplo(forras, t)
        hu, ismert = mernok_mondat(t)
        if ismert and not hu:
            return                                   # kezelőfelületi zaj (pl. „PIT READY”)
        if not ismert:
            if self.api_kulcs():
                self.q.put(("forditas", t))          # ismeretlen üzenet: az AI mondja el a mérnök szavaival
                return
            hu = self.T("game_msg", t=t).hu
        self.mond(Ketnyelvu(hu if self.nyelv == "hu" else t, hu, t), "rc", "g:" + t.lower(), 20, rc=t)

    def _nyers_naplo(self, forras, t):
        """Minden nyers játéküzenet fájlba (RaceDesk_adatok/jatek_uzenetek.log) – így látjuk a pontos szövegeket."""
        try:
            ut = os.path.join(self.mappa, "jatek_uzenetek.log")
            if not os.path.exists(ut) or os.path.getsize(ut) < 3_000_000:
                with open(ut, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{forras}\t{t}\n")
        except OSError:
            pass

    def _spotter(self, sp):
        """Helyi spotter (felhő nélkül): mellettem lévő autók, tiszta, három széles, pályaelhagyás, pörgés, lassú autó."""
        if not sp or not self.beall.get("spotter", True):
            return
        most = time.time()
        sajat_seb = sp.get("spd", 0)
        S = self.spot
        if sajat_seb < 25:          # boxban / álló autónál nem spotterezünk
            S.update({"bal": False, "jobb": False})
            return
        bal = jobb = mogott = False
        tart = S["bal"] or S["jobb"]
        for c in sp.get("cars", []):
            x, z = c["x"], c["z"]                                  # x: balra +, z: hátra +
            if abs(z) < (5.2 if tart else 4.6) and 1.2 < abs(x) < (7.0 if tart else 5.5):
                if x > 0:
                    bal = True
                else:
                    jobb = True
            if 4.6 <= z < 9 and abs(x) < 1.6 and c["spd"] > sajat_seb - 5:
                mogott = True
            if -120 < z < -15 and abs(x) < 6 and c["spd"] < 50 and sajat_seb > 90:
                self.mond(self.T("sp_slow"), "spot", "sp_slow", 15)
        if (bal, jobb) != (S["bal"], S["jobb"]) and most - S["valt"] > 0.25:
            if bal and jobb:
                self.mond(self.T("sp_three"), "spot")
            elif bal and not S["bal"]:
                self.mond(self.T("sp_left"), "spot")
            elif jobb and not S["jobb"]:
                self.mond(self.T("sp_right"), "spot")
            elif not bal and not jobb:
                self.mond(self.T("sp_clear_left" if S["bal"] and not S["jobb"] else
                                 "sp_clear_right" if S["jobb"] and not S["bal"] else "sp_clear"), "spot")
            else:   # háromból kettő: az egyik oldal kitisztult
                self.mond(self.T("sp_clear_right" if bal else "sp_clear_left"), "spot")
            S.update({"bal": bal, "jobb": jobb, "valt": most})
        if mogott and not S["mogott"]:
            self.mond(self.T("sp_behind"), "spot", "sp_behind", 20)
        S["mogott"] = mogott
        off = sum(1 for f in sp.get("surf", []) if f in (2, 3, 4)) >= 2   # fű / föld / kavics
        if off and not S["off"]:
            self.mond(self.T("sp_off"), "spot", "sp_off", 8)
        S["off"] = off
        if abs(sp.get("yaw", 0)) > 1.6 and sajat_seb < 120:
            self.mond(self.T("sp_spin"), "spot", "sp_spin", 10)

    def _serules(self, d, elozo):
        if not d or not elozo:
            return
        zona = ["elöl", "bal elöl", "bal oldalt", "bal hátul", "hátul", "jobb hátul", "jobb oldalt", "jobb elöl"]
        kerek = ["bal első", "jobb első", "bal hátsó", "jobb hátsó"]
        uj = [zona[i] for i, (a, b) in enumerate(zip(d.get("dent", []), elozo.get("dent", []))) if a > b]
        if uj:
            self.mond(self.T("dmg", hol=", ".join(uj)), "dmg", "dmg", 8)
        for i, (w, pw) in enumerate(zip(d.get("wheels", []), elozo.get("wheels", []))):
            if w.get("flat") and not pw.get("flat"):
                self.mond(self.T("flat", hol=kerek[i]), "dmg", f"flat{i}", 30)
        if d.get("detached") and not elozo.get("detached"):
            self.mond(self.T("detached"), "dmg", "detached", 30)

    def _kek(self, st, me_car, blue_jatek):
        # boxban, garázsban vagy állva (nem ülsz az autóban) nincs kék zászló
        if me_car.get("inPit") or (st["me"].get("speed") or 0) < 30:
            self.mogotte_tav.clear()
            return
        L = st.get("trackLen") or 1
        seb = max(20.0, (st["me"].get("speed") or 0) / 3.6)
        sajat_rang = OSZTALY_RANG.get(me_car["cls"], 9)
        bemondva = False
        for c in st["cars"]:
            # saját autó soha: azonosító, rajtszám vagy név egyezése esetén sem (pl. duplikált bejegyzés)
            # (rajtszám szerint nem szűrünk: az LMU-ban minden egyedi csapatautó 397-nek látszik)
            if c.get("me") or c.get("inPit") or c["id"] == me_car["id"] \
                    or (c.get("name") and c.get("name") == me_car.get("name")):
                continue
            tav = (me_car["lapDist"] - c["lapDist"]) % L          # mennyivel van mögöttem a pályán
            if not (5 < tav < seb * 3.0):
                self.mogotte_tav.pop(c["id"], None)
                continue
            elozo = self.mogotte_tav.get(c["id"])
            self.mogotte_tav[c["id"]] = tav
            gyorsabb_kat = OSZTALY_RANG.get(c["cls"], 9) < sajat_rang
            lekorozo = c.get("total", 0) > me_car.get("total", 0) + L * 0.5
            if (gyorsabb_kat or lekorozo) and elozo is not None and tav < elozo - 0.5 and tav / seb < 2.0:
                self.mond(self.T("blue_car" if c.get("num") else "blue_car_nev", num=c.get("num"), nev=vezeteknev(c),
                                 cls=CLS_NEV.get(c["cls"], c["cls"]), gap=f"{tav / seb:.1f}".replace(".", ",")),
                          "blue", f"kek{c['id']}", 45)
                bemondva = True
        if blue_jatek and not bemondva:
            self.mond(self.T("blue"), "blue", "kek", 30)

    def _kor_vege(self, st, me_car, me, ervenyes=True, kor=None):
        szakasz = st["session"]["name"]
        utolso, legjobb = (me.get("lastLap", 0) if ervenyes else 0), me.get("best", 0)
        tyres = me.get("tyres") or []
        self.korok.append({"kor": kor if kor is not None else me["lap"] - 1,
                           "ido": fmt_kor(utolso) if utolso > 0 else "érvénytelen / nincs idő", "ido_s": round(utolso, 3) if utolso > 0 else None,
                           "s1": round(me.get("lastS1", 0), 3) if ervenyes else None,
                           "s2": round(me.get("lastS2", 0), 3) if ervenyes else None, "uzemanyag_L": round(me.get("fuel", 0), 2),
                           "gumi_hok_BE_JE_BH_JH": [t.get("temps") for t in tyres],
                           "karkasz": [t.get("carcass") for t in tyres], "kopas": [t.get("wear") for t in tyres],
                           "nyomas": [t.get("press") for t in tyres], "fek": [t.get("brake") for t in tyres],
                           "hely": me_car["pos"], "box": bool(me_car.get("inPit")),
                           "pulzus": (st.get("hr") or {}).get("bpm")})
        self.korok = self.korok[-80:]
        ses = st["session"]
        setup = setup_kivonat(st.get("garageRest"))
        idoj = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in
                {"levego_C": ses.get("air"), "palya_C": ses.get("trackTemp"), "eso": ses.get("rain"), "nedvesseg": ses.get("wetAvg"),
                 "felho": ses.get("cloud"), "szel": ses.get("windSpeed")}.items()}
        self.naplo.kor(dict(self.korok[-1], datum=time.strftime("%H:%M:%S")), setup, idoj)
        try:
            self.archiv.kor(dict(self.korok[-1], datum=time.strftime("%H:%M:%S"), oszt_hely=me_car.get("classPos")), idoj, setup)
            self._setup_figyel(setup)
            self._coach(st, szakasz)
            self.palya_frissit(st)
        except Exception:
            pass                        # az archívum hibája soha ne állítsa meg a mérnököt
        hu = self.nyelv == "hu"
        if legjobb and abs(utolso - legjobb) < 1e-3:
            self.mond(self.T("pb", lap=fmt_kor(utolso)), "pb", "pb", 5)
        elif szakasz != "VERSENY" and legjobb and utolso > 0:
            d = utolso - legjobb
            ds = (f"+{d:.1f}" if d >= 0 else f"{d:.1f}")
            self.mond(self.T("lap", lap=fmt_kor(utolso), d=ds.replace(".", ",")), "lap", "lap", 5)
        # üzemanyag
        fpl = me.get("fuelPerLap") or 0
        if fpl > 0 and szakasz == "VERSENY":
            elég = me.get("fuel", 0) / fpl
            hatra = st["session"].get("timeLeft", -1)
            lapT = legjobb or utolso or 120
            hatra_kor = hatra / lapT if hatra and hatra > 0 else 99
            if elég < hatra_kor:
                if elég < 1.4:
                    self.mond(self.T("fuel_box"), "fuel", "fuelbox", 20)
                elif elég < 3.2:
                    l = f"{elég:.1f}"
                    self.mond(self.T("fuel_low", l=l.replace(".", ",")), "fuel", "fuellow", 20)
        # hátrányok versenyben, minden 2. körben
        if szakasz == "VERSENY" and me["lap"] % 2 == 0:
            autok = sorted(st["cars"], key=lambda c: c["pos"])
            i = next((k for k, c in enumerate(autok) if c.get("me")), None)
            if i is not None:
                lapT = legjobb or utolso or 120
                def gap(c):
                    g = abs(c["total"] - me_car["total"]) / (st.get("trackLen") or 1) * lapT
                    s = f"{g:.1f}"
                    return self.T("gap_ahead" if c.get("num") else "gap_ahead_nev", num=c.get("num"), nev=vezeteknev(c), g=s.replace(".", ","))
                a = gap(autok[i - 1]) if i > 0 else "–"
                b = gap(autok[i + 1]) if i + 1 < len(autok) else "–"
                self.mond(self.T("gaps", a=a, b=b), "gaps", "gaps", 30)
        # Claude-alapú rádió (ha van kulcs)
        if self.api_kulcs():
            self.q.put(("radio", self._osszefoglalo(st, me_car, reszletes=False)))
        # kiállás edzésen -> kiértékelés
        if szakasz in ("SZABADEDZÉS", "TESZTNAP") and me_car.get("inPit") and len(self.korok) >= 3:
            self.kiertekeles_kerese("box")

    # ---------------- Claude (LLM) ----------------
    def kiertekeles_kerese(self, ok="kérés"):
        if not self.api_kulcs():
            self.kiertekeles.update({"err": "nokey"})
            return False
        if self.kiertekeles.get("busy"):
            return False
        self.kiertekeles.update({"busy": True, "err": ""})
        self.q.put(("debrief", ok))
        return True

    @staticmethod
    def _gumik(me):
        """A négy gumi és fék pillanatnyi állapota (ha a játék épp nem ad adatot – pl. a garázsban –, ezt kimondjuk)."""
        nevek = ["bal_elso", "jobb_elso", "bal_hatso", "jobb_hatso"]
        ki = {}
        for k, (nev, t) in enumerate(zip(nevek, me.get("tyres") or [])):
            temps = list(t.get("temps") or [])
            if k % 2 == 1:
                temps = temps[::-1]          # a jobb oldali gumiknál a játék belső→külső sorrendben adja
            if not any(v is not None for v in temps):
                continue
            ki[nev] = {"felulet_C_kulso_kozep_belso": temps, "karkasz_C": t.get("carcass"), "nyomas_kPa": round(t.get("press") or 0),
                       "kopas_megmaradt_szazalek": round((t.get("wear") or 0) * 100), "fek_C": round(t.get("brake") or 0), "keverek": t.get("compound")}
        return ki or "most nincs gumiadat (a garázsban / menüben a játék nem küldi)"

    @staticmethod
    def _kanyar_hol(e, nyelv):
        """„A 3-as kanyarban” / „In turn 3” – ha van kanyarnév (pálya-adatbázis), azzal."""
        from kiejtes import szam
        maganhangzo = lambda t: str(t)[:1].lower() in "aáeéiíoóöőuúüű"
        num = re.fullmatch(r"T(\d+)", str(e.get("nev") or ""))
        if num:                                     # hivatalos kanyarszám a pálya-adatbázisból
            e = dict(e, kanyar=int(num.group(1)), nev=None)
        if e.get("nev"):
            return (f"{'Az' if maganhangzo(e['nev']) else 'A'} {e['nev']} kanyarban") if nyelv == "hu" else f"At {e['nev']}"
        if nyelv != "hu":
            return f"In turn {e['kanyar']}"
        n = int(e["kanyar"])
        tol = ({1: "es", 2: "es", 3: "as", 4: "es", 5: "ös", 6: "os", 7: "es", 8: "as", 9: "es"}[n % 10] if n % 10 else
               {1: "es", 2: "as", 3: "as", 4: "es", 5: "es", 6: "as", 7: "es", 8: "as", 9: "es"}.get((n // 10) % 10, "as"))
        return f"{'Az' if maganhangzo(szam(n)) else 'A'} {n}-{tol} kanyarban"

    def kanyar_nevek(self, st, ref_minta):
        """{kanyarszám: név} a referenciakör kanyarjaihoz (kézi név, beépített adatbázis, különben nincs)."""
        try:
            hossz = st.get("trackLen") or 0
            lista = coach.kanyar_lista(ref_minta, hossz)
            if not lista:
                return None
            return self.knev.nevek(st["session"].get("track"), [k["apex_m"] for k in lista],
                                   [{"min_seb": k["min_seb"], "irany": k["irany"], "poz": k["apex_m"] / hossz} for k in lista], hossz) or None
        except Exception:
            return None

    def palya_frissit(self, st, kenyszer=False):
        """A pálya kanyarjai a pálya minden idők legjobb köréből (az autóval): fékpont, apex, sebesség, fokozat,
        teljes gáz – névvel, ha ismert. Új legjobb kör vagy kanyarnév-változás után frissül."""
        try:
            ses = st["session"]
            leg = self.archiv.legjobb_nyom(ses.get("track"), st["me"].get("carName"))
            hossz = st.get("trackLen") or 0
            if not leg or not hossz:
                return
            kulcs = (ses.get("track"), leg["szakasz_id"], leg["kor"])
            if not kenyszer and self.palya_info and self.palya_info.get("kulcs") == list(kulcs):
                return
            lista = coach.kanyar_lista(leg["minta"], hossz)
            nevek = self.knev.nevek(ses.get("track"), [k["apex_m"] for k in lista],
                                    [{"min_seb": k["min_seb"], "irany": k["irany"], "poz": k["apex_m"] / hossz} for k in lista], hossz) or {}
            for k in lista:
                k["nev"] = nevek.get(k["kanyar"])
                k.pop("irany", None)
            self.palya_info = {"kulcs": list(kulcs), "palya": ses.get("track"), "hossz": hossz, "ref_ido": leg["ido"],
                               "ref": f"{leg['datum']} · {leg['szakasz']}", "kanyarok": lista}
        except Exception:
            pass

    def _coach(self, st, szakasz):
        """Kör után: a kör összevetése a szakasz legjobb körével kanyaronként (fékpont, apex, gázadás, kijárat),
        és ha egy kanyarban érdemben vesztettél, egy rövid, konkrét tanács a rádión."""
        un = self.archiv.utolso_nyom
        if not un or un.get("box") or not un.get("ido") or un.get("kesz"):
            return
        un["kesz"] = True
        hossz = st.get("trackLen") or 0
        m = un["minta"]
        if not hossz or len(m) < 30 or m[0]["d"] > hossz * 0.05 or m[-1]["d"] < hossz * 0.95:
            return                                       # nem teljes kör (pl. kiállás után)
        ref = self.archiv.legjobb_nyom(None, szakasz_id=un["szakasz"], kiveve=(un["szakasz"], un["kor"]))
        pb = ref is not None and un["ido"] < ref["ido"]
        if ref is None or pb:
            # nincs még referencia ebben a szakaszban, vagy ez az új legjobb: a pálya valaha volt legjobbjához mérjük
            ses = st["session"]
            ref2 = self.archiv.legjobb_nyom(ses.get("track"), st["me"].get("carName"), kiveve=(un["szakasz"], un["kor"]))
            if ref2 and (ref is None or ref2["ido"] < un["ido"]):
                ref = ref2
        if not ref:
            return
        el = coach.kor_elemzes(m, ref["minta"], hossz, self.kanyar_nevek(st, ref["minta"]))
        if not el:
            return
        self.coach_eredmeny = {"kor": un["kor"], "ido": un["ido"], "ref_ido": ref["ido"], "t": time.time(),
                               "ref": ("ez a szakasz" if ref.get("szakasz_id") == un["szakasz"] else f"{ref['datum']} · {ref['szakasz']}"),
                               "kanyarok": [{k: e[k] for k in ("kanyar", "nev", "apex_m", "ido_kul", "fekpont_kul_m", "min_seb_kul", "gaz_kul_m", "kijarat_kul", "gurulas_kul_m")}
                                            | {"ok_hu": coach.ok_szoveg(e, "hu"), "ok_en": coach.ok_szoveg(e, "en"),
                                               "min_seb": e["most"]["min_seb"], "ref_min_seb": e["ref"]["min_seb"]} for e in el]}
        # menet közben: verseny alatt ritkábban, és ha épp sok minden történik, akkor nem
        verseny = szakasz == "VERSENY"
        if un["ido"] < ref["ido"]:
            nyer = min(el, key=lambda e: e["ido_kul"])
            if nyer["ido_kul"] <= -0.1 and not verseny:
                h = self._kanyar_hol(nyer, "hu")
                hu = h[0].lower() + h[1:]
                en = self._kanyar_hol(nyer, "en").replace("In turn", "in turn").replace("At ", "at ")
                self.mond(self.T("coach_pb_hol", hol=Ketnyelvu(hu if self.nyelv == "hu" else en, hu, en),
                                 d=f"{abs(nyer['ido_kul']):.1f}".replace(".", ",")), "coach", "coach", 30)
            return
        t = coach.legfobb_tanacs(el)
        if not t:
            return
        hu_hol, en_hol = self._kanyar_hol(t, "hu"), self._kanyar_hol(t, "en")
        ok = Ketnyelvu(coach.ok_szoveg(t, self.nyelv), coach.ok_szoveg(t, "hu"), coach.ok_szoveg(t, "en"))
        szoveg = self.T("coach", hol=Ketnyelvu(hu_hol if self.nyelv == "hu" else en_hol, hu_hol, en_hol),
                        d=f"{t['ido_kul']:.1f}".replace(".", ","), ok=ok)
        self.coach_eredmeny["tanacs"] = {"hu": szoveg.hu, "en": szoveg.en}
        self.mond(szoveg, "coach", "coach", 240 if verseny else 45)

    def _coach_adat(self, st):
        """A kiértékeléshez: kanyaronkénti elemzés (utolsó kör vs. szakasz legjobb), a szakasz legjobb köre a pálya
        valaha volt legjobbjához képest, és a vezetés egyenletessége (fékpont / apex-sebesség szórása körről körre)."""
        ki = {}
        try:
            hossz = st.get("trackLen") or 0
            ce = getattr(self, "coach_eredmeny", None)
            if ce:
                ki["utolso_elemzett_kor_vs_referencia"] = {"kor": ce["kor"], "ido": ce["ido"], "ref_ido": ce["ref_ido"], "ref": ce["ref"],
                                                          "kanyarok": [{k: v for k, v in e.items() if k != "ok_en"} for e in ce["kanyarok"]]}
            sid = self.archiv.akt
            sz_leg = self.archiv.legjobb_nyom(None, szakasz_id=sid) if sid else None
            ses = st["session"]
            mind = self.archiv.legjobb_nyom(ses.get("track"), st["me"].get("carName"))
            if sz_leg and mind and mind.get("szakasz_id") != sid and hossz:
                el = coach.kor_elemzes(sz_leg["minta"], mind["minta"], hossz)
                ki["szakasz_legjobb_vs_minden_idok_legjobb"] = {
                    "most": sz_leg["ido"], "minden_idok": mind["ido"], "mikor": mind["datum"],
                    "kanyarok": [{"kanyar": e["kanyar"], "ido_kul": e["ido_kul"], "fekpont_kul_m": e["fekpont_kul_m"], "min_seb_kul": e["min_seb_kul"],
                                  "gaz_kul_m": e["gaz_kul_m"], "kijarat_kul": e["kijarat_kul"], "ok": coach.ok_szoveg(e, "hu", 3)} for e in el]}
            if sid and hossz:
                ny = self.archiv.szakasz_nyomai(sid, 6)
                if len(ny) >= 3:
                    ki["egyenletesseg_utolso_korok"] = coach.egyenletesseg(ny, hossz, sz_leg["minta"] if sz_leg else None)
        except Exception as h:
            ki["hiba"] = str(h)
        return ki or "még nincs elég teljes kör a kanyarelemzéshez"

    def _setup_figyel(self, setup):
        """Menet közben figyeli a beállítás-változtatásokat (TC, ABS, fékerő-elosztás menet közben is, a többi a boxban),
        és ha az új beállítással már van 3 tiszta kör, megmondja, jobb lett-e."""
        sid = self.archiv.setup_id(setup) if isinstance(setup, dict) else None
        if not sid:
            return
        f = getattr(self, "setup_kov", None)
        if not f or f["szakasz"] != self.archiv.akt:
            self.setup_kov = {"szakasz": self.archiv.akt, "akt": sid, "regi": None, "kesz": True, "valt": []}
            return
        if sid != f["akt"]:
            s = self.archiv.setupok([f["akt"], sid])
            valt = setup_nevek.kulonbseg(s.get(f["akt"]), s.get(sid))
            f.update(regi=f["akt"], akt=sid, kesz=False, valt=valt)
            if valt:
                self.mond(self.T("setup_valt", valt=Ketnyelvu(setup_nevek.szovegesen(valt, 3), setup_nevek.szovegesen(valt, 3),
                                                               setup_nevek.szovegesen(valt, 3, "en"))), "info", "setupvalt", 20)
            return
        if f["kesz"] or not f["regi"] or not f["valt"]:
            return
        d = self.archiv.szakasz_setup_hatas(self.archiv.akt, f["akt"], f["regi"])
        if d is None:
            return
        f["kesz"] = True
        valt = Ketnyelvu(setup_nevek.szovegesen(f["valt"], 2), setup_nevek.szovegesen(f["valt"], 2), setup_nevek.szovegesen(f["valt"], 2, "en"))
        ds = f"{abs(d):.1f}".replace(".", ",")
        kulcs = "setup_ugyanaz" if abs(d) < 0.1 else ("setup_jobb" if d < 0 else "setup_rosszabb")
        self.mond(self.T(kulcs, valt=valt, d=ds), "info", "setuphatas", 30)

    def _archiv_kereses(self, kerdes, st):
        """Ha a pilóta egy másik (archivált) pályát említ, annak az összefoglalóját is megkapja a mérnök."""
        try:
            akt = (st or {}).get("session", {}).get("track") if st else None
            kl = kerdes.lower()
            ki = {}
            for p in self.archiv.szurok()["palyak"]:
                if p == akt:
                    continue
                szavak = [w for w in p.lower().replace("-", " ").split() if len(w) > 3 and w not in ("international", "circuit", "raceway", "park")]
                if any(w in kl for w in szavak):
                    ki[p] = self.archiv.osszefoglalo(p)
            return ki or None
        except Exception:
            return None

    def _osszefoglalo(self, st, me_car, reszletes):
        me = st["me"]
        autok = sorted(st["cars"], key=lambda c: c["pos"])
        i = next((k for k, c in enumerate(autok) if c.get("me")), 0)
        szomszed = []
        for c in autok[max(0, i - 2): i + 3]:
            szomszed.append({"hely": c["pos"], "rajtszam": c["num"] or "nincs (egyedi csapat)", "nev": c["name"], "kat": c["cls"],
                             "utolso": fmt_kor(c.get("last", 0)), "legjobb": fmt_kor(c.get("best", 0)), "kiallasok": c.get("pits", 0), "te": bool(c.get("me"))})
        o = {
            "szakasz": st["session"]["name"], "palya": st["session"]["track"], "hatralevo_ido_s": round(st["session"].get("timeLeft", -1)),
            "zaszlo": st["session"].get("flag"), "levego_C": st["session"].get("air"), "palya_C": st["session"].get("trackTemp"),
            "eso": st["session"].get("rain"), "nedvesseg": st["session"].get("wetAvg"),
            "auto": me.get("carName"), "hely": me_car["pos"], "kategoria_hely": me_car.get("classPos"), "kor": me.get("lap"),
            "utolso_kor": fmt_kor(me.get("lastLap", 0)) if me.get("lastLap", 0) > 0 else "nincs (érvénytelen vagy box)",
            "legjobb_kor": fmt_kor(me.get("best", 0)),
            "uzemanyag_L": round(me.get("fuel", 0), 2),
            "fogyasztas_L_kor": round(me.get("fuelPerLap"), 2) if (me.get("fuelPerLap") or 0) > 0 else "még nincs mérve",
            "virt_energia": me.get("ve") if (me.get("ve") or -1) >= 0 else "ebben az autóban nincs", "korulotted": szomszed, "utolso_korok": self.korok[-8 if reszletes else -4:],
            "eddigi_radio": [m["text"] for m in self.uzenetek[-6:]],
            "pilota_pulzus_bpm": (st.get("hr") or {}).get("bpm") or "nincs mérés (Apple Watch nincs csatlakoztatva)",
            "gumik_most": self._gumik(me),
            "motor_most": {"viz_C": me.get("water"), "olaj_C": me.get("oil"), "sebesseg_kmh": me.get("speed"), "fokozat": me.get("gear"),
                           "delta_a_legjobbhoz_s": me.get("delta")},
            "serules_most": (me.get("damage") or {}) or "nincs adat",
        }
        try:
            o["archivum_ezen_a_palyan"] = self.archiv.osszefoglalo(st["session"].get("track"), me.get("carName")) or "még nincs korábbi adat"
            if self.palya_info and self.palya_info.get("palya") == st["session"].get("track"):
                o["palya_kanyarok_a_legjobb_korodbol"] = {
                    "ref_ido": self.palya_info["ref_ido"], "mikor": self.palya_info["ref"],
                    "kanyarok": [{"kanyar": k["kanyar"], "nev": k["nev"], "fekpont_az_apex_elott_m": k["fek_tav_m"], "apex_m": k["apex_m"],
                                  "apex_seb": k["min_seb"], "fokozat": k["fokozat"], "teljes_gaz_az_apex_utan_m": k["gaz_tav_m"]}
                                 for k in self.palya_info["kanyarok"]]}
            ce = getattr(self, "coach_eredmeny", None)
            if ce:
                o["coach_utolso_kor"] = {"kor": ce["kor"], "ido": ce["ido"], "ref_ido": ce["ref_ido"], "ref": ce["ref"],
                                         "legtobb_veszteseg": [{"kanyar": e["kanyar"], "nev": e["nev"], "ido_kul": e["ido_kul"], "ok": e["ok_hu"]}
                                                               for e in sorted(ce["kanyarok"], key=lambda e: -e["ido_kul"])[:3]]}
            o["beallitasok_osszevetese_ezen_a_palyan"] = [
                {k: v for k, v in e.items() if k != "valtozas"} for e in
                self.archiv.setup_osszevetes(st["session"].get("track"), me.get("carName"), 8 if reszletes else 4)] or "még nincs adat"
        except Exception:
            pass
        if reszletes:
            o["korok_mind"] = self.korok[-40:]
            # utolsó kör vs. legjobb kör, 50 méterenként (sebesség, gáz, fék)
            lt, bt = st.get("lapTrace") or [], st.get("bestTrace") or []
            o["kor_osszevetes_50m"] = self._osszevet(lt, bt, st.get("trackLen") or 1)
            o["mech"] = me.get("mech")
            o["setup"] = setup_kivonat(st.get("garageRest"))
            o["korabbi_alkalmak_ezen_a_palyan"] = self.naplo.elozmenyek(st["session"].get("track"), me.get("carName")) or "még nincs korábbi mentett alkalom"
            o["coach"] = self._coach_adat(st)
        return o

    @staticmethod
    def _osszevet(cur, best, L):
        def at(tr, d):
            if not tr:
                return None
            lo, hi = 0, len(tr) - 1
            while hi - lo > 1:
                m = (lo + hi) // 2
                if tr[m]["d"] <= d:
                    lo = m
                else:
                    hi = m
            return tr[lo]
        out = []
        if not best:
            return out
        d = 0.0
        while d < L:
            a, b = at(cur, d), at(best, d)
            if b and (not a or abs(a["d"] - d) < 60):
                out.append([round(d), a and round(a["spd"]), round(b["spd"]), a and round(a["thr"]), round(b["thr"]),
                            a and round(a["brk"]), round(b["brk"])])
            d += 50
        return out

    def _api(self, modell, rendszer, uzenet, max_tokens, folytatas=0):
        """Claude-hívás. Ha a válasz elérné a hosszkorlátot, legfeljebb `folytatas` alkalommal tovább kéri;
        a végén a félbemaradt mondatot levágja (a rádió soha nem mond ki technikai megjegyzést)."""
        uzenetek = [{"role": "user", "content": uzenet}]
        szoveg = ""
        for kor in range(folytatas + 1):
            test = {"model": modell, "max_tokens": max_tokens,
                    "system": [{"type": "text", "text": rendszer[0], "cache_control": {"type": "ephemeral"}},
                               {"type": "text", "text": rendszer[1]}],
                    "messages": uzenetek}
            req = urllib.request.Request(API_URL, data=json.dumps(test).encode("utf-8"), method="POST",
                                         headers={"x-api-key": self.api_kulcs(), "anthropic-version": "2023-06-01",
                                                  "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=150) as r:
                v = json.loads(r.read().decode("utf-8"))
            resz = "".join(b.get("text", "") for b in v.get("content", []) if b.get("type") == "text")
            szoveg += resz
            if v.get("stop_reason") != "max_tokens":
                return szoveg.strip()
            if not szoveg.strip():
                # a modell a teljes keretet gondolkodásra használta, válasz nélkül: nagyobb kerettel újrakérjük
                # (üres válaszhoz nem lehet „folytatást” kérni)
                max_tokens = min(16000, max_tokens * 3)
                continue
            if kor < folytatas:
                uzenetek = [{"role": "user", "content": uzenet},
                            {"role": "assistant", "content": szoveg.rstrip()},
                            {"role": "user", "content": "Folytasd pontosan ott, ahol abbahagytad, ismétlés nélkül, és fejezd be röviden."}]
                if not szoveg.endswith((" ", "\n")):
                    szoveg += " "
        return self.mondat_vege(szoveg)

    @staticmethod
    def mondat_vege(szoveg):
        """Félbemaradt szövegből az utolsó teljes mondatig tartó rész."""
        szoveg = szoveg.strip()
        if not szoveg:
            return ""
        m = max(szoveg.rfind(j) for j in (". ", "! ", "? ", ".\n", "!\n", "?\n"))
        if szoveg.endswith((".", "!", "?")):
            return szoveg
        return szoveg[:m + 1].strip() if m > len(szoveg) * 0.3 else szoveg + "…"

    def _rendszer(self):
        nyelv = SZOVEG[self.nyelv]
        kb = self.kb or "(A tudásbázis-fájl hiányzik: RaceDesk_adatok/tudasbazis.md)"
        szabaly = (nyelv["radio_sys"] + f" Mindig {nyelv['lang_name']} nyelven válaszolj (language: {nyelv['lang_name']}). "
                   "Csak a kapott adatokból dolgozz, soha ne találj ki számot. Ha valamihez nincs adat, mondd ki. "
                   "A szakasz (szabadedzés / időmérő / verseny) szerint viselkedj, ahogy a tudásbázis D) része leírja. "
                   "Formátum: köridőket mindig perc:másodperc.ezred alakban írj (pl. 1:28.625), soha ne másodpercben. "
                   "A rádióüzenetet felolvassák: a mértékegységet betűvel írd (39 fok, 12 százalék, 250 kilométer per óra), "
                   "a sorszámot is betűvel (első szektor, harmadik hely), és ne használj ° jelet, rövidítést vagy zárójelet. "
                   "Soha ne írj ki JSON-mezőneveket, kódot vagy aláhúzásos kulcsokat (pl. korok_mind); helyettük köznyelvi kifejezést használj. "
                   "Ha valamihez nincs adat, azt egyszer, röviden mondd ki, és ne találgass.")
        return ("TUDÁSBÁZIS (versenymérnöki kivonat):\n" + kb, szabaly)

    def _llm_szal(self):
        while True:
            feladat, adat = self.q.get()
            try:
                if feladat == "radio":
                    # a sor végéről csak a legfrissebbet dolgozzuk fel
                    while not self.q.empty():
                        f2, a2 = self.q.get()
                        if f2 == "radio":
                            adat = a2
                        else:
                            self.q.put((f2, a2))
                            break
                    uz = ("Aktuális adatok JSON-ban:\n" + json.dumps(adat, ensure_ascii=False) +
                          "\n\nAdj EGY rövid rádióüzenetet (legfeljebb 20 szó) a pilótának, ami ÚJ és hasznos "
                          "(stratégia, gumi, tempó, ellenfél, technika). Az 'eddigi_radio' tartalmát ne ismételd. "
                          "Ha nincs érdemi új mondanivaló, válaszolj pontosan ezzel: -")
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"), self._rendszer(), uz, 2000, folytatas=1)
                    v = v.strip().strip('"')
                    if v and v != "-" and len(v) > 2:
                        self.mond(v, "engineer")
                    self.llm_allapot = "ok"
                elif feladat == "forditas":
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"),
                                  ("A versenyirányítás (Race Control) üzeneteit a versenymérnök mondja el a pilótának.",
                                   "Versenymérnök vagy. Egy mondatban, magyarul, rádióstílusban mondd el a pilótának."),
                                  "A versenyirányítás ezt az üzenetet küldte (a játék angol szövege). Mondd el a pilótának magyarul, "
                                  "legfeljebb egy-két rövid mondatban, a mértékegységet és a sorszámot betűvel. Csak a mondatot írd:\n" + str(adat),
                                  1000, folytatas=1).strip().strip('"')
                    self.mond(Ketnyelvu(v if self.nyelv == "hu" else str(adat), v or str(adat), str(adat)), "rc", "g:" + str(adat).lower(), 20, rc=str(adat))
                    self.llm_allapot = "ok"
                elif feladat == "kerdes":
                    st = getattr(self, "utolso_allapot", None)
                    me_car = next((c for c in st["cars"] if c.get("me")), None) if st and st.get("cars") else None
                    adatok = self._osszefoglalo(st, me_car, reszletes=False) if me_car else {"elo": "most nincs élő adat (nem fut a játék vagy nincs autó a pályán)"}
                    adatok = dict(adatok, masik_palyak_archivumbol=self._archiv_kereses(str(adat), st))
                    uz = ("A pilóta most ezt mondta / írta neked a rádión: «" + str(adat) + "»\n\n"
                          "Aktuális adatok JSON-ban:\n" + json.dumps(adatok, ensure_ascii=False) +
                          "\n\nVálaszolj neki versenymérnökként, rádióstílusban, legfeljebb 3 rövid mondatban, "
                          "konkrétan és a fenti adatok alapján. Ha kérdés, arra felelj; ha kérés (pl. figyeld X-et), nyugtázd röviden. "
                          "Ne köszönj, ne ismételd meg a kérdést, ne használj felsorolást. "
                          "Ha korábbi alkalmakra, akkori időjárásra vagy beállításra kérdez, az 'archivum_ezen_a_palyan' "
                          "(és ha van, a 'masik_palyak_archivumbol') adataiból felelj, dátummal.")
                    # a gondolkodás is a keretből fogy: bőven hagyunk helyet, és ha mégis elfogy, egyszer folytatja
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"), self._rendszer(), uz, 2000, folytatas=1)
                    v = v.strip().strip('"')
                    if not v or (len(v) < 15 and v.endswith("…")):
                        raise RuntimeError("csonka válasz")      # „A…” helyett inkább szóljon, hogy próbáld újra
                    if v:
                        self.mond(v, "engineer")
                    self.llm_allapot = "ok"
                elif feladat == "debrief":
                    if not self.elozo:
                        raise RuntimeError("nincs adat")
                    st = getattr(self, "utolso_allapot", None)
                    me_car = next((c for c in st["cars"] if c.get("me")), None) if st else None
                    if not st or not me_car:
                        raise RuntimeError("nincs adat")
                    uz = ("Részletes kiértékelést kérek (" + str(adat) + "). Adatok JSON-ban:\n" +
                          json.dumps(self._osszefoglalo(st, me_car, reszletes=True), ensure_ascii=False) +
                          "\n\nFelépítés: 1) Összegzés 2) A 3 legnagyobb időveszteség helye (méter a körben) okkal és konkrét "
                          "technikai tanáccsal, a 'kor_osszevetes_50m' alapján [d, seb_most, seb_legjobb, gaz_most, gaz_legjobb, fek_most, fek_legjobb] "
                          "2b) Vezetési stílus (coach): a 'coach' adatai alapján kanyaronként (kanyarszám vagy név), méterre és km/h-ra pontosan: "
                          "hol fékezel túl korán vagy túlfékezel, hol viszel kevés sebességet az apexbe, hol adsz későn gázt, hol gurulsz, "
                          "és hol nem egyenletes a fékpontod körről körre; a minden idők legjobb körödhöz képest is "
                          "3) Gumik, fékek, hőmérsékletek értékelése 4) Max. 3 setup-javaslat prioritással, indoklással; nézd meg a "
                          "'beallitasok_osszevetese_ezen_a_palyan' adatait is: melyik változtatás után lett jobb vagy rosszabb a medián köridő "
                          "(vedd figyelembe az eltérő pálya-hőmérsékletet és üzemanyagot), és erre építs "
                          "5) Összevetés a korábbi alkalmakkal ugyanezen a pályán (ha a 'korabbi_alkalmak_ezen_a_palyan' tartalmaz adatot): "
                          "javult vagy romlott a tempó, mi változott a setupban és az időjárásban, mi vált be "
                          "6) Terv a következő futásra. Tömören, pontokba szedve, legfeljebb kb. 350 szóban, a végén egy rövid lezáró mondattal. "
                          "A setup-javaslatoknál a 'setup' részben kapott jelenlegi értékekből indulj ki. "
                          "Ha van pulzusadat ('pilota_pulzus_bpm', a körökben 'pulzus'), egy-két mondatban értékeld a pilóta terhelését: "
                          "hol emelkedett meg (pl. forgalom, hibák után), és ha kell, adj tanácsot a nyugodt légzésre és a ritmusra.")
                    v = self._api(self.beall.get("mernok_modell_elemzes", "claude-sonnet-5-5"), self._rendszer(), uz, 8000, folytatas=2)
                    self.kiertekeles.update({"text": v, "t": time.time(), "busy": False, "err": ""})
                    self.naplo.kiertekeles(v)
                    self.llm_allapot = "ok"
            except urllib.error.HTTPError as e:
                try:
                    hiba = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
                except Exception:
                    hiba = ""
                self.llm_allapot = f"HTTP {e.code} {hiba}"[:160]
                if feladat == "kerdes":
                    self.mond(self.T("pilot_err"), "engineer")
                if feladat == "debrief":
                    self.kiertekeles.update({"busy": False, "err": self.llm_allapot})
            except Exception as e:
                self.llm_allapot = f"hiba: {e}"[:160]
                if feladat == "kerdes":
                    self.mond(self.T("pilot_err"), "engineer")
                if feladat == "debrief":
                    self.kiertekeles.update({"busy": False, "err": self.llm_allapot})
