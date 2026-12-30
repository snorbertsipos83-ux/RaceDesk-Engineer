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
import edzo
import lmu_telemetria
import rc9
import radiotar
import palyak
import strategia
import tervezo
from statistics import median
import erzes as erzes_mod
import race_signal
import bemondasok
from versenyiranyitas import esemeny_bontas, esemeny_kulcs, esemeny_mondat, mernok_mondat, radio_kulcs

API_URL = "https://api.anthropic.com/v1/messages"
OSZTALY_RANG = {"HY": 0, "P2": 1, "P3": 2, "GTE": 3, "GT3": 4}

UTKOZES_HATAR = 400          # a naplókban 640 alatti érintés nem okozott sérülést, 204 alatt pedig csak súrolás volt


def kontakt_ereje(nyers):
    x = re.search(r"contact \(([\d.]+)\)", nyers)
    return float(x[1]) if x else 0.0


def serules_allapot(d, rest):
    """Összehasonlítható lenyomat: horpadások, leszakadt rész, kerekek, futómű, aerodinamika."""
    d, rest = d or {}, rest or {}
    fut, aero = rest.get("suspension"), (rest.get("body") or {}).get("aero")
    return (tuple(d.get("dent") or []), bool(d.get("detached")),
            tuple((bool(k.get("flat")), bool(k.get("detached"))) for k in d.get("wheels") or []),
            tuple(round(x, 2) if isinstance(x, (int, float)) else 0 for x in fut) if isinstance(fut, list) and any(fut) else (),
            round(aero, 1) if isinstance(aero, (int, float)) else 0)


SZOVEG = {
    "hu": {
        "sector_yellow": "Sárga zászló {nevelo} {s}. szektorban!",
        "pit_request": "Boxkiállás kérve.",
        "pit_cancel": "Boxkiállás törölve.",
        "sector_clear": "{Nevelo} {s}. szektor tiszta.",
        "fcy": "Full course yellow! Lassíts, tartsd a tempót a delta szerint.",
        "green": "Zöld, zöld, zöld! Mehet!",
        "formacio1": "Indul a felvezető kör.",
        "check_damage": "Sérülést jelez az autó. Ellenőrizd az állapotát!",
        "critical": "Súlyos kerék- vagy futóműsérülés! Ne folytasd a versenyt!",
        "suspension_left": "Bal elöl és hátul súlyos futóműsérülés! Ne folytasd!",
        "left_wheels": "Mindkét bal keréknél súlyos futómű- és gumisérülés! Ne folytasd!",
        "suspension_right": "Jobb elöl és hátul súlyos futóműsérülés! Ne folytasd!",
        "right_wheels": "Mindkét jobb keréknél súlyos futómű- és gumisérülés! Ne folytasd!",
        "engine_hot": "Túlmelegszik a motor! Ellenőrizd a hőmérsékletet!",
        "impact": "Ütközés! Ellenőrizzük a sérülést.",
        "impact_ok": "Rendben vagyunk, nincs új sérülés.",
        "sector_yellow_most": "Sárga zászló!",
        "aero_damage": "Jelentős aerodinamikai sérülés. Óvatosan a boxig!",
        "susp_damage": "Sérült a futómű. Óvatosan a boxig!",
        "formacio2": "Kövesd az előtted haladó autót, ne cikázz túlzottan, és ne fékezz hirtelen.",
        "formacio_box": "Zárva a boxutca. Hajts a boxkijárathoz, és ott várd meg a zöld lámpát.",
        "green_pit": "Zöld zászló a pályán! A boxkijáratnál várd meg a zöld lámpát.",
        "pos_elso": "Átvetted a vezetést! Első vagy.",
        "pb_best": "Új legjobb kör: {lap}! Ez a futam leggyorsabb köre.",
        "lap_deleted": "Ez a kör érvénytelen.",
        "utolso_kor_elso": "Az első helyen álló{kat}, {ki}, megkezdte az utolsó kört.",
        "utolso_kor_osztaly": "A {kat} kategória első helyen álló autója, {ki}, is megkezdte az utolsó kört.",
        "rossz_irany": "Rossz irányba mész! Fordulj meg!",
        "fenyszoro": "Sötétedik. Ellenőrizd a fényszórót!",
        "red": "Piros zászló, a futamot megállították. Lassan a boxba.",
        "chk": "Kockás zászló, leintés! Helyezés: P{pos}.",
        "blue_car": "Közeledik mögötted {cnev} {cls}, rajtszám {num}, {gap} másodperc.",
        "blue_car_nev": "Közeledik mögötted {cnev} {cls}, {nev}, {gap} másodperc.",
        "dmg": "Kontakt! Sérülés: {hol}.",
        "sp_left": "Autó balról!", "sp_right": "Autó jobbról!", "sp_three": "Három széles, középen vagy!",
        "sp_clear_left": "Tiszta balra.", "sp_clear_right": "Tiszta jobbra.", "sp_clear": "Tiszta.",
        "sector_yellow_here": "Sárga a te szektorodban, {nevelo} {s}. szektorban! Ne előzz!",
        "sector_yellow_ahead": "Sárga zászló előtted, {nevelo} {s}. szektorban.",
        "slow_ahead": "Lassú autó előtted, kb. {m} méterre{hol}! ({nev})",
        "yellow_car": "Sárga zászló! {m} méterre előtted {mi} autó{hol}. Lassíts, ne előzz!",
        "yellow_passed": "Tiszta a pálya, mehetsz.",
        "game_yellow": "Sárga zászló, {nevelo} {s}. szektorban! Lassíts, ne előzz!",
        "game_yellow_0": "Sárga zászló! Lassíts, ne előzz!",
        "stopped_ahead": "Álló autó előtted, kb. {m} méterre{hol}! ({nev})",
        "game_msg": "A játék üzenete: {t}",
        "pilot_nokey": "Vettem az üzenetet, de AI-kulcs nélkül nem tudok rá válaszolni. A kulcsot a gépen, a Mérnök fülön add meg.",
        "erzes_szabaly": "Vettem: {mi}. Első lépésnek: {t}. Utána mondd, hogy jobb lett-e.",
        "erzes_kerdes": "Milyen volt az autó? Mondd el, alul- vagy túlkormányzott, és a kanyar melyik részén: bejáratnál, közepén vagy kijáratnál.",
        "pilot_err": "Vettem, de most nem érem el az AI-t, próbáld újra.",
        "sp_behind": "Autó szorosan mögötted.", "sp_off": "Pályán kívül. Óvatosan!",
        "sp_spin": "Megpördültél! Nézz körül, mielőtt visszaállsz.", "sp_slow": "Lassú autó előtted, vigyázz!",
        "flat": "Defekt: {hol} kerék. Gyere be a boxba!",
        "detached": "Levált egy alkatrész. Figyelj az autóra, nézzük a tempót.",
        "blue": "Kék zászló, engedd el a gyorsabb autót.",
        "pb": "Új legjobb kör: {lap}!",
        "setup_valt": "Látom, állítottunk: {valt}. Figyelem, hogyan hat.",
        "coach": "{hol} {d} másodpercet vesztettél: {ok}.",
        "coach_pb_hol": "Szép kör! A legtöbbet {hol} nyerted, {d} másodpercet.",
        "coach_gyorsabb": "{hol} {ki} {d} kilométer per órával gyorsabban megy át, mint te. Ott van a legtöbb tartalék.",
        "setup_jobb": "A medián köridőd {d} másodperccel javult.",
        "setup_rosszabb": "A medián köridőd {d} másodperccel romlott. Ellenőrizzük még egy etapban.",
        "setup_ugyanaz": "A tempókülönbség még bizonytalan. Menj még pár tiszta kört.",
        "setup_steady": "Egyenletesebbek a köreid. A tempókülönbség még bizonytalan.",
        "lap": "Köridő {lap}, {d} a legjobbhoz.",
        "pos": "Helyezés: P{pos}.",
        "gaps": "Előtted {a}, mögötted {b}.",
        "gap_ahead": "{g} másodperc (rajtszám {num})",
        "gap_ahead_nev": "{g} másodperc ({nev})",
        "gap_kor": "{n} kör (rajtszám {num})", "gap_kor_nev": "{n} kör ({nev})",
        "rival_out_kor": "{num} kijött a boxból, {n} körrel {hol}.",
        "required_last": "A megadott kötelező kiállások alapján ebben a körben állj ki.",
        "fuel_box": "Üzemanyag! Ebben a körben gyere be a boxba!",
        "strat_window": "Kiállási ablak nyitva, {a}. és {b}. kör között. Ha most jönnél be, {hely}. helyen jönnél vissza{kihez}.",
        "strat_last": "Ez az ablak utolsó köre: ebben a körben gyere be, különben nem érünk célba!",
        "strat_save": "Ha körönként {p} százalékkal kevesebbet fogyasztunk, kiállás nélkül célba érünk. Vegyél el gázt a fékezések előtt.",
        "strat_fcy_box": "Teljes pályás sárga: most olcsóbb a kiállás, gyere be ebben a körben!",
        "strat_fcy_info": "Teljes pályás sárga: ha kell, most olcsóbb kiállni. Az ablak a {a}. körtől nyílik.",
        "strat_veloss": "A virtuális energia fogy hamarabb: {k} körre elég.",
        "pitloss": "A mért boxveszteség ezen a pályán {s} másodperc.",
        "rival_in": "{ki} {num} kiállt a boxba.",
        "rival_out": "{num} kijött a boxból, kb. {g} másodperccel {hol}.",
        "rival_stint": "Az előtted lévő {num} már {k} köre van ezen a gumin, neked {e}.",
        "fuel_low": "Az üzemanyag még {l} körre elég.",
        "kb_missing": "",
        "radio_sys": "Te egy tapasztalt endurance-versenymérnök vagy a Le Mans Ultimate szimulátorban. Magyarul beszélsz, tegezed a pilótát, rövid rádióüzeneteket mondasz.",
        "lang_name": "magyar",
    },
    "en": {
        "sector_yellow": "Yellow flag in sector {s}!",
        "pit_request": "Pit stop requested.",
        "pit_cancel": "Pit stop cancelled.",
        "sector_clear": "Sector {s} is clear.",
        "fcy": "Full course yellow! Slow down, follow the delta.",
        "green": "Green, green, green! Go!",
        "formacio1": "Formation lap starting.",
        "check_damage": "Damage reported. Check the car!",
        "critical": "Severe wheel or suspension damage! Do not continue racing!",
        "left_wheels": "Severe suspension and tyre damage on both left wheels. Stop racing!",
        "right_wheels": "Severe suspension and tyre damage on both right wheels. Stop racing!",
        "suspension_left": "Severe suspension damage on both left corners. Do not continue racing!",
        "suspension_right": "Severe suspension damage on both right corners. Do not continue racing!",
        "engine_hot": "Engine overheating! Check temperatures!",
        "impact": "Contact! Checking damage.",
        "impact_ok": "We're fine, no new damage.",
        "sector_yellow_most": "Yellow flag!",
        "aero_damage": "Significant aero damage. Take it easy back to the pits.",
        "susp_damage": "Suspension damage. Take it easy back to the pits.",
        "formacio2": "Follow the car in front, no excessive weaving or erratic braking.",
        "formacio_box": "Pit lane is closed. Drive to the pit exit and wait for the green light.",
        "green_pit": "Green flag on track! Wait for the green light at the pit exit.",
        "pos_elso": "You've taken the lead! P1.",
        "pb_best": "New personal best: {lap}! Fastest lap of the race.",
        "lap_deleted": "That lap doesn't count.",
        "utolso_kor_elso": "The leading{kat}, {ki}, has started the last lap.",
        "utolso_kor_osztaly": "The {kat} class leader, {ki}, has also started the last lap.",
        "rossz_irany": "Wrong way! Turn around!",
        "fenyszoro": "Getting dark. Check your headlights!",
        "red": "Red flag, session stopped. Bring it slowly to the pits.",
        "chk": "Chequered flag! Position P{pos}.",
        "blue_car": "Car {num}, {cls}, closing behind, {gap} seconds.",
        "blue_car_nev": "{nev}, {cls}, closing behind, {gap} seconds.",
        "dmg": "Contact! Damage: {hol}.",
        "sp_left": "Car left!", "sp_right": "Car right!", "sp_three": "Three wide, you're in the middle!",
        "sp_clear_left": "Clear left.", "sp_clear_right": "Clear right.", "sp_clear": "Clear.",
        "sector_yellow_here": "Yellow in your sector, sector {s}! No passing!",
        "sector_yellow_ahead": "Yellow flag ahead, in sector {s}.",
        "slow_ahead": "Slow car ahead, about {m} metres{hol}! ({nev})",
        "yellow_car": "Yellow flag! {mi} car {m} metres ahead{hol}. Slow down, no overtaking!",
        "yellow_passed": "Track is clear, go.",
        "game_yellow": "Yellow flag, sector {s}! Slow down, no overtaking!",
        "game_yellow_0": "Yellow flag! Slow down, no overtaking!",
        "stopped_ahead": "Stopped car ahead, about {m} metres{hol}! ({nev})",
        "game_msg": "Game message: {t}",
        "pilot_nokey": "Copy, but I can't answer without an AI key. Enter it on the PC, on the Engineer tab.",
        "erzes_szabaly": "Copy: {mi}. First step: {t}. Then tell me if it got better.",
        "erzes_kerdes": "How was the car? Tell me: understeer or oversteer, and where: entry, mid-corner or exit.",
        "pilot_err": "Copy, but I can't reach the AI right now, try again.",
        "sp_behind": "Car close behind.", "sp_off": "You're off! Rejoin carefully.",
        "sp_spin": "You spun! Look before you rejoin.", "sp_slow": "Slow car ahead, careful!",
        "flat": "Puncture: {hol} tyre. Box, box!",
        "detached": "A part came off. Watch the car, we'll check the pace.",
        "blue": "Blue flag, let the faster car through.",
        "pb": "New personal best: {lap}!",
        "setup_steady": "More consistent laps. The pace difference is still inconclusive.",
        "setup_valt": "I see we changed the setup: {valt}. I'll watch how it works.",
        "coach": "{hol} you lost {d} seconds: {ok}.",
        "coach_pb_hol": "Nice lap! You gained the most {hol}, {d} seconds.",
        "coach_gyorsabb": "{hol}, {ki} carries {d} km/h more than you. That's where the most time is.",
        "setup_jobb": "Median lap time improved by {d} seconds.",
        "setup_rosszabb": "Median lap time increased by {d} seconds. Recheck over another run.",
        "setup_ugyanaz": "Pace difference inconclusive. Try a few more clean laps.",
        "lap": "Lap time {lap}, {d} to your best.",
        "pos": "Position P{pos}.",
        "gaps": "Ahead {a}, behind {b}.",
        "gap_ahead": "#{num} {g} seconds",
        "gap_ahead_nev": "{nev} {g} seconds",
        "gap_kor": "#{num} {n} lap(s)", "gap_kor_nev": "{nev} {n} lap(s)",
        "rival_out_kor": "{num} is out of the pits, {n} lap(s) {hol}.",
        "required_last": "Box this lap for the mandatory stops you specified.",
        "fuel_box": "Fuel! Box this lap, box this lap!",
        "strat_window": "Pit window open, laps {a} to {b}. If you pitted now you would rejoin P{hely}{kihez}.",
        "strat_last": "Last lap of the window: box this lap or we won't make the finish!",
        "strat_save": "Save {p} percent per lap and we make it to the end without stopping. Lift and coast before the braking zones.",
        "strat_fcy_box": "Full course yellow: the stop is cheaper now, box this lap!",
        "strat_fcy_info": "Full course yellow: if needed, stopping now is cheaper. The window opens on lap {a}.",
        "strat_veloss": "Virtual energy is the limit: enough for {k} laps.",
        "pitloss": "Measured pit loss on this track: {s} seconds.",
        "rival_in": "{ki} {num} has pitted.",
        "rival_out": "{num} is out of the pits, about {g} seconds {hol}.",
        "rival_stint": "The car ahead, {num}, has done {k} laps on these tyres, you {e}.",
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
    m, ezred = divmod(round(t * 1000), 60000)       # előbb kerekítünk, így nem lesz 1:60.000
    return f"{m}:{ezred // 1000:02}.{ezred % 1000:03}" if m else f"{ezred // 1000}.{ezred % 1000:03}"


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


ELOTTE_MAX_M = 500     # ennyi méteren belül szólunk a lassú / álló autóról (200 km/h-nál kb. 9 mp)


class LightLog:
    """One local journal per profile. Never infer a game event from a dark sample."""
    def __init__(self,folder,sid,track):
        self.samples=[]
        self.path=os.path.join(folder,"fenymeres.jsonl")
        self.session=sid
        self.track=track
        self.last=None
        self.first={}
        self.lock=threading.Lock()
        self.error=False

    def update(self,lights,pit,speed):
        with self.lock:
            stamp=lights.get("sampleTime")
            level=lights.get("feny")
            prev=self.last
            self.last=dict(sample=stamp,level=level,on=lights.get("en"),pit=pit,speed=round(speed or 0,1))
            self.last["gameTime"]=lights.get("gameTime")
            if stamp and (not self.samples or self.samples[-1]["sample"]!=stamp):
                self.samples=(self.samples+[self.last])[-8:]
            if level is not None and stamp and (not prev or any(self.last[k]!=prev[k] for k in ("sample","on","pit"))):
                self.write("sample",time.time())
            lights["first"]=self.first.copy()
            lights["logError"]=self.error

    def event(self,source):
        with self.lock:
            now=time.time()
            if not self.last or not self.last["sample"]:
                return False
            if source=="pilot" and (self.last["level"] is None or not 0<=now-self.last["sample"]<=4):
                return False
            if source in self.first:
                return True
            return self.write(source,now)

    def screen_event(self,captured):
        with self.lock:
            if "ocr" in self.first or not self.last:
                return
            recent=[v for v in self.samples if 0<=captured-v["sample"]<=4]
            value=recent[-1].copy() if recent else dict(self.last,level=None,gameTime=None,sample=None)
            value["delayMs"]=round(1000*(time.time()-captured))
            self.write("ocr",captured,value)

    def write(self,source,now,value=None):
        value=value if value is not None else self.last.copy()
        if source!="sample" and (not value["sample"] or not 0<=now-value["sample"]<=4):
            value["level"]=None
            value["gameTime"]=None
        value.update(t=round(now,3),clock=time.strftime("%H:%M:%S",time.localtime(now)),source=source)
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path)>8000000:
                os.replace(self.path,self.path+".1")
            with open(self.path,"a",encoding="utf-8") as f:
                f.write(json.dumps(dict(value,session=self.session,track=self.track),ensure_ascii=False)+"\n")
        except OSError:
            self.error=True
            return False
        if source!="sample":
            self.first[source]=value
        self.error=False
        return True


import boxfal
import muhely


class Mernok:
    def __init__(self, beall, adatmappa):
        self.beall = beall
        self.mappa = adatmappa
        self.library = radiotar.Library(adatmappa)
        self.message_lock = threading.RLock()
        self.variant = 0
        self.radio_lock = threading.Lock()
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
        literature=self._kb_betolt()
        self.kb_size=len(literature)
        self.kb=literature+"\n"+edzo.KNOWLEDGE
        self.trainer = None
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
        if self.beall.get("radio_offline"):
            return ""
        return (getattr(self,"_live_key","") or self.beall.get("anthropic_api_kulcs") or os.environ.get("ANTHROPIC_API_KEY") or "").strip()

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
        u = Ketnyelvu(hu if self.nyelv == "hu" else en, hu, en)
        u.pos = kw.get("pos") if kulcs == "pos" else None
        u.code = kulcs
        u.sector = kw.get("s") if kulcs.startswith(("sector_", "game_yellow")) else None
        return u

    # ---------------- rádió ----------------
    # nem sürgős üzenetek: ezeket fékezés / kanyar alatt visszatartjuk a következő egyenesig (legfeljebb TARTAS_MAX mp-ig)
    TARTHATO = {"info", "coach", "engineer", "pos", "gaps", "strat", "rival", "lap", "pb"}
    TARTAS_MAX = 25.0

    def _elfoglalt(self):
        """Épp fékezel, kanyarodsz, vagy 120 m-en belül jön a következő fékpont (a pálya-tudásból)?"""
        v = getattr(self, "_vezetes", None)
        if not v or (v.get("spd") or 0) < 60 or v.get("box"):
            return False
        if (v.get("brk") or 0) > 5 or abs(v.get("str") or 0) > 0.15:
            return True
        p, L, d = self.palya_info, v.get("L") or 0, v.get("d")
        if p and L and d is not None:
            for k in p.get("kanyarok") or []:
                fp = k.get("fekpont_m")
                if fp is not None and 0 <= (fp - d) % L < 120:
                    return True
        return False

    def tartottak_kiadasa(self, kenyszer=False):
        """Egyenesben (vagy ha már túl régóta várnak) a visszatartott üzenetek mennek ki, sorrendben."""
        T = getattr(self, "_tartott", None)
        if not T:
            return
        if kenyszer or not self._elfoglalt() or time.time() - T[0]["t"] > self.TARTAS_MAX:
            self._tartott = []
            for x in T:
                if x["kind"] in ("pos", "gaps") and time.time() - x["t"] > (12 if x["kind"] == "pos" else 4):
                    if x["kind"] == "pos":
                        self._pos_elveszett = getattr(x["text"], "pos", None)
                    continue
                if x["kind"] == "engineer" and x.get("context") != getattr(self, "_tanacs_id", 0):
                    continue
                if (x["kind"] in ("lap", "pb", "gaps", "strat") or getattr(x["text"],"parts",None)) and x.get("lap") != getattr(self, "_radio_kor", None):
                    continue
                self._kiad(x["text"], x["kind"], x["rc"])

    def mond(self, text, kind="info", kulcs=None, szunet=0.0, rc=None, azonnal=False):
        """azonnal: a pilóta kérdésére adott válasz – ő kérdezett, tehát akkor is most kell, ha épp kanyarban van."""
        if self._tiltott(kind, getattr(text, "code", "")):
            return
        most = time.time()
        if kulcs:
            if most - self.utoljara.get(kulcs, 0) < szunet:
                return
            self.utoljara[kulcs] = most
        if kind in self.TARTHATO and kind != "coach" and not azonnal and self._elfoglalt():
            if kind in ("pos", "lap", "pb", "gaps"):
                self._tartott = [x for x in getattr(self, "_tartott", []) if x["kind"] != kind]
            self._tartott = getattr(self, "_tartott", []) + [
                {"text": text, "kind": kind, "rc": rc, "t": most,
                 "context": getattr(self, "_tanacs_id", 0), "lap": getattr(self, "_radio_kor", None)}]
            return
        if kind in self.TARTHATO and kind != "coach":
            self.tartottak_kiadasa(kenyszer=True)   # ami eddig várt, az előbb megy ki (a sorrend marad)
        self._kiad(text, kind, rc)                  # a sürgős (zászló, versenyirányítás, spotter, sérülés) azonnal, a várakozók elé

    def radio_naplo(self, m, status):
        if not hasattr(self, "radio_lock"):
            return
        try:
            if m.get("kind") == "pos" and status in ("interrupted", "expired", "obsolete", "superseded"):
                self._pos_elveszett = m.get("position")      # nem hangzott el végig: ha még igaz, újra mondjuk
            if status=="playing" and m.get("code") in ("fenyszoro","lights_required") and getattr(self,"light_log",None):
                self.light_log.event("advisory" if m["code"]=="fenyszoro" else "relay")
            if getattr(self, "library", None):
                self.library.event(m,status,getattr(self,"utolso_allapot",None),getattr(self,"_radio_kor",None))
            trainer = getattr(self, "trainer", None)
            if trainer:
                trainer.event(m, status, round((time.time()-m["t"])*1000))
            ut = os.path.join(self.mappa, "radio.jsonl")
            most = time.time()
            sor = {"t": round(most, 3), "id": m["id"], "kind": m["kind"], "code": m.get("code"),
                   "tier":m.get("tier"), "status": status, "ms": round((most - m["t"]) * 1000)}
            with self.radio_lock:
                if os.path.exists(ut) and os.path.getsize(ut) > 2000000:
                    os.replace(ut, ut + ".1")
                with open(ut, "a", encoding="utf8") as f:
                    f.write(json.dumps(sor) + "\n")
        except OSError:
            pass

    def _kiad(self, text, kind, rc=None):
        with getattr(self, "message_lock", threading.RLock()):
            self._publish(text, kind, rc)

    def _publish(self, text, kind, rc=None):
        most = time.time()
        kod = getattr(text, "code", "")
        if self._tiltott(kind, kod):
            return
        # Friss ütközés után csak az hangozzon el, ami most kell: a sérülés, a visszatérés és a melletted lévő autók.
        if time.monotonic() - getattr(self, "_utkozes", -100) < 10 and (kind in ("lap", "pb") or kod in (
                "sector_yellow", "sector_yellow_here", "sector_yellow_most", "multi_yellow", "sector_clear", "yellow_passed", "sp_off", "sp_spin")):
            return
        if kod == "yellow_car":
            self._sargaauto_ota = time.monotonic()
        # Épp most szóltunk egy előtted lévő autóról: a távoli szektorok sárgája nem fontosabb (odaérve úgyis szólunk).
        if kod in ("sector_yellow", "multi_yellow") and time.monotonic() - getattr(self, "_sargaauto_ota", -100) < 6:
            return
        if kind == "pos" and getattr(text, "pos", None) != getattr(self, "_pozicio", None):
            return
        uz = {"id": self.kov_id, "t": most, "text": str(text), "kind": kind, "lang": self.nyelv}
        if isinstance(text, Ketnyelvu):
            uz["hu"], uz["en"] = text.hu, text.en
        if rc:
            uz["rc"] = rc                      # a versenyirányítás eredeti, hivatalos szövege (képernyőre)
        uz["code"] = getattr(text, "code", "")
        uz["sector"] = getattr(text, "sector", None)
        kod = uz["code"]
        uz["liveFlag"] = kod in ("sector_yellow", "sector_yellow_here", "sector_yellow_most", "game_yellow", "game_yellow_0",
                                 "yellow_car", "fcy", "red")
        uz["priority"] = (-4 if kind == "critical" else -3 if uz["liveFlag"] and kod != "sector_yellow"
                          else -2 if uz["liveFlag"] or kod in ("rejoin_rc","rejoin_local","impact", "engine_hot", "sp_spin", "sp_slow", "slow_ahead", "stopped_ahead")
                          else -1 if kind in ("spot", "blue") or kod in ("flat", "green")
                          else 0 if kind in ("rc", "fuel", "pen", "dmg", "flag")
                          else 1 if kind == "traffic" else 4 if kind == "coach" else 3)
        if kod in ("lap","pb") and uz.get("hu"):
            parts=radiotar.fragments(uz,"hu")
            if parts:
                uz["spoken"]={"hu":" ".join(parts)}
        if kod=="pb_best" and uz.get("hu"):
            parts=radiotar.fragments(dict(uz,code="pb",hu=uz["hu"].split("!")[0]+"!"),"hu")
            if parts:
                uz["spoken"]={"hu":" ".join(parts)+" Ez a futam leggyorsabb köre."}
        if kod=="sp_spin":
            uz["priority"]=-2.5
        if kod=="flat":
            uz["priority"]=-2.6
        if kind=="strat" or kod in ("pit_request","pit_cancel"):
            uz["priority"]=1.5
        uz["tier"]=(0 if kind=="critical" or kod in ("sp_left","sp_right","sp_three","yellow_car","stopped_ahead")
                    else 1 if uz["priority"]<=0 else 2 if uz["priority"]<3 else 3 if uz["priority"]==3 else 4)
        if getattr(text, "lesson", None):
            uz["lesson"] = text.lesson
        if kind == "engineer":
            uz["context"] = getattr(self, "_tanacs_id", 0)
        if kind == "pos":
            uz["position"] = getattr(text, "pos", None)
        if kind in ("lap", "pb", "gaps", "strat", "fuel") or kod in ("strat_last", "fuel_box", "required_last", "strat_fcy_box"):
            uz["lap"] = getattr(self, "_radio_kor", None)
        if kind == "traffic" or uz["code"] in ("slow_ahead", "stopped_ahead", "yellow_car", "sp_slow"):
            uz["target"] = getattr(text,"vehicle",getattr(self, "_cel_auto", None))
        if getattr(text,"parts",None):
            uz["parts"] = text.parts
            if kod=="query_position":
                uz["answerPosition"] = getattr(self,"_pozicio",None)
            uz["lap"] = getattr(self, "_radio_kor", None)
        if getattr(text,"sectors",None):
            uz["sectors"] = text.sectors
            uz["liveFlag"] = True
            uz["priority"] = -2
        if kod=="yellow_car":
            uz["priority"] = -3.5
        uz["source"] = getattr(text,"source","pilot" if kind=="pilot" else "rule")
        self.radio_naplo(uz, "created")
        self.uzenetek.append(uz)
        self.kov_id += 1
        self.uzenetek = self.uzenetek[-60:]
        if kind not in ("spot",):
            self.naplo.radio(str(text))

    def _local(self, parts, code, immediate=True):
        self.variant ^= 1
        text = Ketnyelvu(" ".join(parts), " ".join(parts), " ".join(parts))
        text.code, text.parts, text.source = code, parts, "local"
        self.mond(text,"engineer",azonnal=immediate)
        self.library.count("local")
        if self.api_kulcs():
            self.library.count("avoided")

    def _generated(self, value):
        text = Ketnyelvu(value,value,value)
        text.source = "ai"
        return text

    def pilota_uzenet(self, szoveg, forras="irasos"):
        """A pilóta üzenete (írásban vagy rádión): bekerül a rádiónaplóba, és a mérnök válaszol rá."""
        if szoveg.casefold().strip(" .!?") in ("most szólt a lámpa","lámpajelzés most","lámpa most","lights warning now"):
            self.mark_light()
            return
        self.mond(szoveg, "pilot")
        v = getattr(self, "_veszely", {})
        # Nem végzetes, már bemondott sérülésnél a ténykérdésekre (hány kör, melyik hely…) válaszolunk.
        if v.get("hold") and (v.get("critical") or not radiotar.intent(szoveg)):
            kod = v.get("warning") or ("engine_hot" if v.get("hot") else "check_damage")
            self.mond(self.T(kod), "critical" if v.get("critical") else "dmg", kod, 5)
            return
        trainer=getattr(self,"trainer",None)
        if trainer and time.monotonic()-getattr(self,"last_live",-100)<2:
            answer=(muhely.local_answer(szoveg,trainer.summary,self.nyelv)
                    or boxfal.coach_answer(szoveg,trainer.summary,trainer.turn_title,self.nyelv))
            if answer:
                self.mond(answer,"engineer",azonnal=True)
                return
        term = radiotar.topic(szoveg)
        if term and getattr(self,"library",None):
            cache_key = "definition:"+self.nyelv+":"+term
            reply = self.library.translation(cache_key)
            if reply:
                text = self._generated(reply)
                text.source = "memory"
                self.mond(text,"engineer",azonnal=True)
                if self.api_kulcs():
                    self.library.count("avoided")
                return
            if self.api_kulcs():
                self.q.put(("definition",(cache_key,term,self.nyelv,getattr(self,"_tanacs_id",0))))
                return
        key = radiotar.intent(szoveg)
        if key and getattr(self,"library",None):
            live = time.monotonic()-getattr(self,"last_live",-100)<2
            plan = {} if getattr(self, "strategy_error", None) else getattr(self,"terv",None) or {}
            tactical = self.trainer.summary.get("tactical",{}) if self.trainer else {}
            parts = radiotar.answer(key,self.utolso_allapot,plan,tactical,self.nyelv,self.variant) if live else None
            if parts:
                self._local(parts,"query_"+key)
            else:
                self.mond("Nincs friss adat." if self.nyelv=="hu" else "No current data.", "engineer",azonnal=True)
            return
        e = erzes_mod.felismer(szoveg)
        if e:
            try:
                self.archiv.erzes(self.korok[-1]["kor"] if self.korok else 0, szoveg, e)
            except Exception:
                pass
            self._erzes_ota_kor = len(self.korok)
        identity=((getattr(self,"utolso_allapot",None) or {}).get("me") or {}).get("identity") or {}
        data=trainer.details if trainer else {}
        mode=getattr(self,"_mode","monitor")
        if e and trainer and data and not data.get("historical") and mode in ("practice","review"):
            trainer.feedback=dict(e,setup=trainer.cache[-1].get("setup_id") if trainer.cache else None)
            diag=muhely.diagnosis(data,identity.get("fixed"),e)
            data["diagnosis"]=diag
            if diag["kind"]=="balance":
                self.mond(muhely.balance_tip(diag,self.nyelv),"engineer",azonnal=True)
                return
        if e and (not self.api_kulcs() or (data.get("training") or {}).get("block") or identity.get("fixed") or mode in ("qualifying","race")
                  or (data.get("trial") or {}).get("choice") in ("wait","repeat")):
            note=trainer.summary.get("brief",{}) if trainer else {}
            reply=(note.get(self.nyelv) if note and note.get("code") in ("training","repeat") and mode in ("practice","review")
                   else boxfal.feeling(e,data,identity,mode,self.nyelv))
            self.mond(reply,"engineer",azonnal=True)
            return
        if not self.api_kulcs():
            if self.beall.get("radio_offline"):
                self.mond("Csak helyi mód. Ehhez a kérdéshez AI szükséges." if self.nyelv=="hu"
                          else "Local mode. This question requires AI.", "engineer", azonnal=True)
                return
            self.mond(self.T("pilot_nokey"), "engineer", azonnal=True)
            return
        self.q.put(("kerdes", szoveg))

    def allapot(self):
        return {"radio": self.uzenetek[-25:], "lang": self.nyelv, "hasKey": bool(self.api_kulcs()), "hangGazda": getattr(self, "hang_gazda", ""),
                "kb": len(self.kb), "llm": self.llm_allapot, "debrief": self.kiertekeles,
                "lmuResult": getattr(getattr(self,"_signals",None),"official",None),
                "safety": getattr(self, "_veszely", {}),
                "context": getattr(self, "_tanacs_id", 0),
                "position": getattr(self, "_pozicio", None),
                "garageMenu": getattr(getattr(self,"garage",None),"inside",False),
                "stintReview": getattr(getattr(self,"garage",None),"report",None),
                "busy": not getattr(getattr(self,"garage",None),"inside",False) and (self._elfoglalt() or bool(getattr(self, "_zavar", None))),
                "blueActive": getattr(self, "_kek_aktiv", False),
                "spotState": getattr(self, "spot", {}),
                "mySector": getattr(self, "_sajat_szektor", None),
                "inPit": getattr(self, "_vezetes", {}).get("box", False),
                "localYellow": getattr(self, "_jatek_sarga_volt", False),
                "incident": bool(getattr(self, "_sarga_autok", {})),
                "phase": getattr(self, "_radio_phase", None),
                "sessionId": getattr(self, "_palya_szakasz", None),
                "yellowSectors": getattr(self, "sarga_szektorok", []),
                "brief": getattr(getattr(self,"trainer",None),"summary",{}).get("brief"),
                "pitForecast": (getattr(getattr(self,"trainer",None),"summary",{}).get("outlook") or {}).get("pick",[])[:1],
                "mode": self.trainer.mode if getattr(self,"trainer",None) else "monitor",
                "strategyError": getattr(self, "strategy_error", None) or (getattr(self, "terv", None) or {}).get("error"),
                "coach": getattr(self, "coach_eredmeny", None), "plan": getattr(self, "terv", None),
                "palya": {k: v for k, v in self.palya_info.items() if k != "kulcs"} if self.palya_info else None}

    # ---------------- fő lépés (minden frissítéskor) ----------------
    def _tervezo(self, st, auto, sid, fazis):
        most = time.monotonic()
        if most < getattr(self, "_terv_ido", 0):
            return
        self._terv_ido = most + 1
        if not hasattr(self, "_mult"):
            try:
                self._mult = tervezo.elozo(self.archiv, st["session"].get("track"), st["me"].get("carName"), sid)
            except Exception:
                self._mult = None
        self.terv = t = tervezo.elemzes(st, auto, self.korok, getattr(self, "_ve_fogy", []),
                                        self._mult, self._edzes)
        if ((st["me"].get("identity") or {}).get("fixed") or getattr(self,"_mode",None) not in ("practice","review")
                or (getattr(getattr(self,"trainer",None),"details",{}).get("trial") or {}).get("choice") in ("wait","repeat")):
            t["setup"]=None
        if self.korok and self.korok[-1].get("excluded"):
            t["excluded"] = sorted({x for ok in self.korok[-1]["excluded"].values() for x in ok})
        if auto.get("inPit") or fazis != 5 or (st["me"].get("speed") or 0) < 30:
            return
        hu = en = None
        g, b = t["tyres"], t["box"]
        if b and b.get("urgent"):
            hu = "A kör végére elfogyhat a tartalék. Ellenőrizd a hatótávot!"
            en = "You may run into the reserve before the end of this lap. Check your range."
            kulcs = "range"
        elif g and 0 < g["laps"] <= 3:
            hu = "A kopás alapján három körön belül negyven százalékra eshet az egyik gumi."
            en = "At this rate one tyre may reach forty percent within three laps."
            kulcs = "wear"
        elif b and b.get("target") == b["now"]+1:
            hu = "Az etaphosszak alapján a következő kör végén érdemes kiállni."
            en = "Based on stint lengths, consider pitting at the end of next lap."
            kulcs = "plan"
        if hu:
            self.mond(Ketnyelvu(hu if self.nyelv=="hu" else en, hu, en), "fuel" if kulcs == "range" else "strat", "urgent_range" if kulcs == "range" else "terv_"+kulcs, 120)

    def _privat_idomero(self, st, extra):
        """Privát időmérő: a többi autó adata megérkezik, de a vezető nem látja őket, és ütközni sem tud velük.
        A játék élő adata ezt nem jelzi. Az online időmérő jellemzően privát; a saját beállítás (PrivateQualifying=0)
        vagy egy másik autóval történt tényleges ütközés viszont azt bizonyítja, hogy látszanak."""
        if (st.get("game") or "lmu") != "lmu" or extra.get("demo") or st["session"].get("name") != "IDŐMÉRŐ":
            self._privat = None
            return False
        if getattr(self, "_privat", None) is None:
            self._privat = True
            try:
                mappa = lmu_telemetria.lmu_mappa(self.beall)
                if mappa:
                    with open(os.path.join(mappa, "UserData", "player", "Settings.JSON"), encoding="utf-8-sig", errors="replace") as f:
                        m = re.search(r'"PrivateQualifying"\s*:\s*(\d)', f.read())
                    self._privat = not (m and m.group(1) == "0")
            except OSError:
                pass
        d = st["me"].get("damage") or {}
        if self._privat and d.get("impactAgo") is not None and 0 <= d["impactAgo"] < .5 and (d.get("impactMag") or 0) >= 100 and any(
                abs(c["z"]) < 5.5 and abs(c["x"]) < 2.6 for c in (extra.get("spot") or {}).get("cars", [])):
            self._privat = False
        return self._privat

    def _korulmeny(self, st, auto, extra, szektor_nev):
        me, L = st["me"], st.get("trackLen") or 0
        d = auto.get("lapDist")
        ok = set()
        if extra.get("phase") in (6, 7) or extra.get("myPhase") == 10 or any(
                f == 1 and szektor_nev(i) == extra.get("mySector")
                for i, f in enumerate((extra.get("sectorFlags") or [])[:3])):
            ok.add("yellow")
        if extra.get("blue") or (L and d is not None and any(
                not c.get("me") and c.get("id") != auto.get("id") and not c.get("inPit")
                and c.get("lapDist") is not None and abs((c["lapDist"] - d + L/2) % L - L/2) < 30
                for c in st.get("cars", []))):
            ok.add("traffic")
        dmg = me.get("damage") or {}
        ago = dmg.get("impactAgo")
        if (ago is not None and 0 <= ago < 5 and (dmg.get("impactMag") or 0) > 0) or any(
                c.get("id") in getattr(self, "_lassu_ota", {}) and c.get("lapDist") is not None
                and L and d is not None and (c["lapDist"] - d) % L < 200 for c in st.get("cars", [])):
            ok.add("incident")
        if getattr(self, "_veszely", {}).get("hold") or dmg.get("detached") or any(dmg.get("dent") or []) or any(
                w.get("flat") or w.get("detached") for w in dmg.get("wheels", [])):
            ok.add("damage")
        if any(0 < (t.get("carcass") or 0) < 60 for t in me.get("tyres") or []):
            ok.add("cold")
        self._zavar = ok
        if ok and d is not None and not auto.get("inPit"):
            lap = me.get("lap", 0)
            z = self.__dict__.setdefault("_zavarok", {})
            z.setdefault(lap, {}).setdefault(int(d // 25), set()).update(ok)
            if len(z) > 4:
                del z[next(iter(z))]

    def _boxkeres(self, sid, car):
        state = car.get("pitState")
        if not hasattr(self,"_pit_sid") or self._pit_sid != sid:
            self._pit_sid, self._pit_ack, self._pit_reset = sid, False, None
            self._pit_pending = False
        if car.get("inPit") or state in (2,3,4,5):
            self._pit_pending = False
            self._pit_ack, self._pit_reset = False, None
        elif state == 0:
            now = time.monotonic()
            if self._pit_reset is None:
                self._pit_reset = now
            elif now-self._pit_reset >= .5:
                if self._pit_pending and self._pit_ack and not self._tiltott("info","pit_cancel"):
                    self.mond(self.T("pit_cancel"), "info", azonnal=True)
                self._pit_pending = self._pit_ack = False
        elif state == 1:
            self._pit_pending = True
            self._pit_reset = None
            if not self._pit_ack and not self._tiltott("info","pit_request"):
                self.mond(self.T("pit_request"), "info", azonnal=True)
                self._pit_ack = True
        else:
            self._pit_reset = None

    def lepes(self, st, extra):
        """st: a képernyőnek küldött állapot; extra: nyers zászló- és szakaszadatok."""
        if not st or "cars" not in st or not st.get("me"):
            return
        me_car = next((c for c in st["cars"] if c.get("me")), None)
        if not me_car:
            return
        st["lights"]=dict(extra.get("lights") or {})
        self._lights=st["lights"]
        self._my_number=str(me_car.get("num") or "").lstrip("0")
        st["pitRaw"]=extra.get("pitRaw")
        st["setupNames"]=extra.get("setups")
        self.last_live = time.monotonic()
        sequence = (st.get("game"), extra.get("session"), st["session"].get("elapsed"), st["me"].get("lap"))
        restart = boxfal.new_session(getattr(self,"_sequence",None),sequence)
        self._sequence = sequence
        if self.naplo.szakasz(st["session"].get("track"), st["session"].get("name"), st["me"].get("carName"), restart=restart):
            self.korok = []             # új szakasz (más pálya / szakasz / autó): tiszta lap
        sid = self.archiv.szakasz(st["session"].get("track"), st["session"].get("name"), st["me"].get("carName"),
                                  st["me"].get("team") or me_car.get("team") or "", me_car.get("num") or "", me_car.get("cls") or "", restart=restart)
        if sid != getattr(self, "_palya_szakasz", None):
            self.__dict__.pop("_mult", None)
            self.mogotte_tav.clear()
            self._kek_aktiv = False
            self._forgalom_utan = 0
            self._yellow_group = set()
            self._slow_calls = {}
            self._tavoli_sarga = {}
            self._uk = {"korok": {}, "elso_kesz": False, "elso_cel": None, "oszt_kesz": False, "kulcs": None}
            self._autopoz, self._lassu_ota, self._fcy_mondva = {}, {}, None
            self.garage=edzo.Garage()
            self._erzes_ota_kor=0
            self._sarga_all, self.sarga_szektorok, self._sarga_autok = {}, [], {}
            self._jatek_sarga_volt = False
            self._zavarok, self._tartott, self._ell, self._veszely = {}, [], {}, {}
            self.spot = {"bal": False, "jobb": False, "valt": 0.0, "off": False, "mogott": False}
            self._utkozes = -100
            self._tanacs_id = getattr(self, "_tanacs_id", 0) + 1
            self.utoljara.clear()
            self._edzes, self._ve_fogy, self._ve_tort = [], [], []
            self._terv_ido, self.terv, self.coach_eredmeny = 0, None, None
            self.required_stops = None
            self.strategy_error = self._ablak_mondva = None
            self.elozo = self.fuggo_kor = self.strat = None
            self._box_korben, self._allas_korben = False, 0
            if getattr(self, "trainer", None):
                self.trainer.stopped = True
            self.trainer = edzo.Trainer(self.archiv, sid, st)
            self.trainer.names = self.knev
            self.trainer.request()
            self._feny = {"ota":None,"db":0}
            self._feny_jatek = 0
            self.light_log=LightLog(self.mappa,sid,st["session"].get("track"))
            self.utoljara.pop("lights_required",None)
            self.utoljara.pop("fenyszoro",None)
            self._signals=race_signal.Signals()
            self._bemondo=bemondasok.Bemondo()
            self._palya_szakasz = sid                  # új szakasz: a pálya kanyarjai a korábbi legjobb körödből
            if not self.palya_info or self.palya_info.get("palya") != st["session"].get("track"):
                self.palya_info = None
            threading.Thread(target=self.palya_frissit, args=(st, True), daemon=True).start()
        st["requiredStops"] = getattr(self, "required_stops", None)
        ped = st["me"].get("pedal") or {}
        self._vezetes = {"spd": st["me"].get("speed") or 0, "brk": ped.get("brk"), "str": ped.get("str"), "d": me_car.get("lapDist"),
                         "L": st.get("trackLen") or 0, "box": bool(me_car.get("inPit"))}
        self._biztonsag(st, me_car, extra.get("phase"))
        before=self.garage.inside
        self.garage.update(extra.get("garageSignals"),me_car,st["me"].get("speed") or 0,time.monotonic())
        if before!=self.garage.inside:
            self._tanacs_id+=1
        st["garageMenu"]=self.garage.inside
        self._mode = "review" if self.garage.inside else edzo.mode(st["session"].get("name"), extra.get("phase"))
        self._lap_dist = me_car.get("lapDist") or 0
        self._track_length = st.get("trackLen") or 0
        self.tartottak_kiadasa()
        if me_car.get("inPit"):
            self._box_korben = True
        # a boxban állva töltött idő (tankolás, kerékcsere): ezt a boxveszteségből kivonjuk, mert a kiszolgálás hossza változik
        most_l = time.time()
        dt_l = most_l - getattr(self, "_allas_t", most_l)
        self._allas_t = most_l
        if me_car.get("inPit") and (st["me"].get("speed") or 0) < 3 and 0 < dt_l < 1.0:
            self._allas_korben = getattr(self, "_allas_korben", 0.0) + dt_l
        e = self.elozo
        fazis, sz_flag, blue = extra.get("phase"), extra.get("sectorFlags", [0, 0, 0]), extra.get("blue", False)
        st_lat = st                                    # amit a vezető is lát (privát időmérőn a többiek láthatatlanok)
        if self._privat_idomero(st, extra):
            sz_flag, blue = [0 if x == 1 else x for x in sz_flag], False
            extra = dict(extra, sectorFlags=sz_flag, blue=False, spot=dict(extra["spot"], cars=[]) if extra.get("spot") else extra.get("spot"))
            st_lat = dict(st, cars=[me_car])
        rend = self._zaszlo_sorrend()
        szektor_nev = (lambda i: {0: 3, 1: 1, 2: 2}[i]) if rend == "rf2" else (lambda i: i + 1)
        self._sajat_szektor = extra.get("mySector")
        self._korulmeny(st_lat, me_car, extra, szektor_nev)
        self._boxkeres(sid, me_car)
        if st.get("game")=="lmu" and not extra.get("demo"):
            signals=self._signals
            race=st["session"].get("name")=="VERSENY"
            before_signal=signals.prev
            for code in signals.step(extra,race):
                self._announce_signal(code, self._szakasz_vege(st,me_car) if code=="flag_end" and not race else
                                      (f"Célba értél. Helyezés: P{me_car['pos']}.", f"You've crossed the line. Position P{me_car['pos']}.")
                                      if code=="finished" and race and me_car.get("pos") else None)
            for b in self._bemondo.lep(st,extra,me_car,time.monotonic()):
                if b.code.startswith("lmu_count_") and not signals.accept(b.code[4:],time.monotonic()):
                    continue                    # a játék szövegként is kiadta
                m=Ketnyelvu(b.hu if self.nyelv=="hu" else b.en,b.hu,b.en)
                m.code=b.code
                self.mond(m,b.kind)
            if before_signal!=signals.prev and fazis in (0,1,2,3,4,5,6,8):
                self._nyers_naplo("phase",str(signals.prev))
            if race and (signals.flag or signals.done) and not signals.watch:
                signals.watch=True
                threading.Thread(target=race_signal.follow,args=(signals,self.beall,st["session"].get("track"),
                    st.get("trackLen"),me_car.get("name"),self.naplo,self.naplo.cel()),daemon=True).start()
            if (signals.done or signals.official or (signals.flag and not race)) and not signals.review:
                signals.review=True
                self._tartott=[v for v in self._tartott if v["kind"]!="pos"]
                self.kiertekeles_kerese("leintes")
            if signals.official and not getattr(signals,"announced",False):
                signals.announced=True
                pos=signals.official["position"]
                hely=signals.official.get("category") or pos       # többosztályos futamon a saját kategória számít
                if hely==1:
                    hu,en="Győzelem! Megnyerted a futamot, gratulálok!","You won the race! Congratulations!"
                elif hely in (2,3):
                    hu,en=f"Dobogó! {hely}. hely, gratulálok!",f"Podium! P{hely}, congratulations!"
                else:
                    hu,en=f"LMU végeredmény. {pos}. hely.",f"LMU result. P{pos}."
                self.mond(Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en),"rc","lmu_result",60)
        if getattr(self,"light_log",None):
            self.light_log.update(st["lights"],me_car.get("inPit"),st["me"].get("speed"))
            self._screen_lights(st,sid)
        if e:
            # --- zászlók ---
            if fazis != e["phase"]:
                if fazis == 3 and st["session"].get("name") == "VERSENY":
                    # a játék versenyigazgatója is ezt mondja a felvezető kör elején
                    self.mond(self.T("formacio1"), "flag", "formacio", 60)
                    # aki a garázsban maradt, annak nincs kit követnie: a boxkijáratnál kell megvárnia a mezőnyt
                    self.mond(self.T("formacio_box" if me_car.get("inPit") else "formacio2"), "flag", "formacio2", 60)
                elif fazis == 6:
                    self.mond(self.T("fcy"), "flag", "fcy", 5)
                elif fazis == 5 and e["phase"] in (6, 4, 3):
                    self.mond(self.T("green_pit" if e["phase"] in (3, 4) and me_car.get("inPit") else "green"), "flag", "green", 5)
                elif fazis == 7:
                    self.mond(self.T("red"), "flag", "red", 5)
                elif fazis == 8 and (st.get("game")!="lmu" or extra.get("demo")):
                    self.mond(self.T("chk", pos=me_car["pos"]), "flag", "chk", 60)
                    self.kiertekeles_kerese("leintes")
            # --- az első helyen álló autó (és a saját kategóriád első helyen álló autója) utolsó köre ---
            self._utolso_kor(st, me_car, fazis)
            # --- rossz irány (megpördülés után a menetiránnyal szemben) ---
            self._rossz_irany(st, me_car)
            # --- sötétedéskor: fényszórók ---
            self._fenyszoro(st, me_car, st["lights"])
            # --- sárga zászló a baleset helyéhez kötve + lassú / álló autó előtted ---
            self._zaszlo_naplo(extra, fazis, sz_flag)
            jatek_mod = self._jatek_sarga(st_lat, me_car, extra, sz_flag)
            helyi = self._lassu_elottem(st_lat, me_car, sz_flag, fazis, jatek_mod)
            self._sarga(st, me_car, sz_flag, extra.get("mySector") or 0, szektor_nev, helyi, jatek_mod, fazis)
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
                if len(lattam) > 50000:
                    lattam.clear()                  # (egy versenyhétvége sorai bőven elférnek benne)
                self._nyers_naplo("stream", esem["nyers"])
                parsed=esemeny_bontas(esem["nyers"])
                if parsed and not any(k in parsed[1] for k in ("Driver","ID")):
                    command=race_signal.parse(parsed[2])
                    if command:
                        self._announce_signal(command)
                        continue
                r = esemeny_mondat(esem["nyers"], me_car.get("name") or "", me_car.get("id"))
                if r:
                    hu, hivatalos = r
                    hivatalos = re.sub(r"\s*Result:.*$", "", hivatalos).strip()
                    if "headlight" in hivatalos.lower() and "flash" not in hivatalos.lower() and getattr(self,"light_log",None):
                        if re.search(r"turn on|switch on|now required|dark without",hivatalos,re.I):
                            self._lights_required(hivatalos)
                            continue
                    azon, szunet = radio_kulcs(esem["nyers"], k)
                    if azon.startswith("kontakt:"):
                        if kontakt_ereje(esem["nyers"]) < UTKOZES_HATAR:
                            continue                # súrolás: a naplókban ekkora érintés soha nem okozott sérülést
                        if not self._veszely.get("critical"):
                            self.mond(self.T("impact"), "dmg", "impact", 8, rc=hivatalos)
                        continue
                    msg=Ketnyelvu(hu if self.nyelv=="hu" else hivatalos,hu,hivatalos)
                    if "<TrackLimits" in esem["nyers"]:
                        msg.code="track_limits"
                        if re.search(r"invalid|lap deleted", hivatalos, re.I):
                            if getattr(self, "_ervenytelen_szolt", None) == st["me"].get("lap"):
                                continue            # ezt a kört már bemondtuk érvénytelennek
                            self._ervenytelen_szolt = st["me"].get("lap")
                    self.mond(msg,"rc",azon,szunet,rc=hivatalos)
            if not hasattr(self,"stop_watch"):
                self.stop_watch=rc9.StopWatch()
            active=(fazis==5 and not me_car.get("inPit") and not self.garage.inside
                    and (st.get("game") or "lmu")=="lmu" and not st.get("paused")
                    and me_car.get("lapDist") is not None and 0<=me_car["lapDist"]<self._track_length)
            if self.stop_watch.update(sid,time.monotonic(),st["me"].get("speed"),active):
                self._rejoin()
            # --- spotter ---
            if fazis in (None, 3, 4, 5, 6) and not me_car.get("inPit"):
                self._spotter(extra.get("spot"))
            # --- sérülés ---
            if not self._veszely.get("critical"):
                self._serules(st["me"].get("damage"), e["me"].get("damage"))
            # --- kék zászló / közeledő gyorsabb autó ---
            if fazis in (None, 5, 6):
                self._kek(st_lat, me_car, blue)
            else:
                self._kek_aktiv = False
                self.mogotte_tav.clear()
            # --- ellenfelek: kiállás, kijövetel, stint ---
            try:
                self._ellenfelek(st, me_car)
            except Exception:
                pass
            if fazis == 6:
                if e["phase"] != 6:
                    self._fcy_mondva = None
                self._strat_fcy(st, me_car, extra.get("yellowState"))
            # --- kör vége ---
            me, pme = st["me"], e["me"]
            if me["lap"] == pme["lap"] + 1:
                # a köridő gyakran csak a körváltás után néhány tized mp-cel érkezik; érvénytelen kör esetén 0 marad
                self.fuggo_kor = {"t": time.monotonic(), "start": pme.get("lapStartET"), "regi": pme.get("lastLap", 0), "kor": me["lap"] - 1}
            if self.fuggo_kor:
                friss = boxfal.lap_result(self.fuggo_kor, me, time.monotonic())
                if friss is not None:
                    self._kor_vege(st, me_car, me, ervenyes=friss, kor=self.fuggo_kor["kor"])
                    self.fuggo_kor = None
            # --- helyezés ---
            self._helyezes(st, me_car, e, extra, fazis)
            # --- érvénytelen kör: akkor szólunk, amikor a játék érvényteleníti, nem a kör végén ---
            self._ervenytelen(st, me_car, e, fazis)
        try:
            self._tervezo(st, me_car, sid, fazis)
        except Exception as exc:
            self.terv = {"issues": ["analysis"], "error": type(exc).__name__}
        try:
            expected = [szektor_nev(i) for i, flag in enumerate(sz_flag[:3]) if flag == 1] if fazis == 5 else []
            self.trainer.diag.flags(expected, self.sarga_szektorok, time.monotonic())
            self.trainer.update(st, me_car, fazis, self.terv or {})
            self._garage_review(st,me_car,fazis)
            if (self._mode == "practice" and fazis == 5 and not me_car.get("inPit")
                    and not self.sarga_szektorok and not self._elfoglalt()
                    and not self._veszely.get("hold") and not (st["me"].get("identity") or {}).get("fixed")):
                self._setup_eredmeny()
            self._edzo_radio(st, me_car, fazis)
        except Exception as exc:
            self.trainer.error = type(exc).__name__
        self.elozo = {"phase": fazis, "sectorFlags": list(sz_flag), "me": dict(st["me"]), "pos": me_car["pos"], "rest": st.get("damageRest")}

    def _helyezes(self, st, me_car, e, extra, fazis):
        """Minden helyezésváltozás elhangzik, legfeljebb 8 mp-enként; ami közben elmaradt, azt utólag mondjuk, ha még igaz."""
        pos, most = me_car["pos"], time.time()
        if fazis == 8 or extra.get("finishStatus") or st["session"]["name"] != "VERSENY":
            self._pos_mondva = None
            return
        if getattr(self, "_pos_mondva", None) is None:
            self._pos_mondva, self._pos_ujra = e["pos"], 0
        if getattr(self, "_pos_elveszett", None) is not None:
            if self._pos_elveszett == pos == self._pos_mondva and self._pos_ujra < 2:
                self._pos_ujra += 1
                self._pos_mondva = 0
            self._pos_elveszett = None
        if pos == self._pos_mondva or most - self.utoljara.get("pos", 0) < 8 or self._tiltott("pos", "pos"):
            return
        if self._pos_mondva:
            self._pos_ujra = 0
        self._pos_mondva = pos
        hely = self.T("pos", pos=pos)
        if pos == 1 and fazis == 5 and not me_car.get("inPit"):
            elso = self.T("pos_elso")
            elso.pos, elso.code, hely = 1, "pos", elso
        self.mond(hely, "pos", "pos", 8)

    def _ervenytelen(self, st, me_car, e, fazis):
        me, regi = st["me"], e["me"]
        a, b = (me.get("systems") or {}).get("invalid"), (regi.get("systems") or {}).get("invalid")
        kor = me.get("lap")
        if (a is True and b is False and kor == regi.get("lap") and fazis == 5 and not me_car.get("inPit")
                and not getattr(self, "_box_korben", False) and self.korok and getattr(self, "_ervenytelen_szolt", None) != kor):
            self._ervenytelen_szolt = kor
            self.mond(self.T("lap_deleted"), "rc", "lap_deleted", 5)

    def _garage_review(self,st,car,phase):
        g=self.garage
        if not (g.inside and g.pending) or self.fuggo_kor:
            return
        stint=list(g.laps)
        report=g.finish(st["cars"],car)
        report["local"]=edzo.local_review(stint,report,st["me"].get("identity") or {},self.nyelv)
        note=(getattr(getattr(self,"trainer",None),"summary",{}).get("brief") or {})
        if (report["valid"] and stint and note.get(self.nyelv) and note.get("code")!="monitor"
                and getattr(self,"trainer",None) and self.trainer.details.get("lap")==stint[-1].get("kor")):
            report["local"]+="\n"+note[self.nyelv]
        if phase in (7,8):
            return
        if not self.kiertekeles.get("busy"):
            self.kiertekeles.update(text="",t=0,err="")
        if not report["valid"]:
            return
        if (not self._veszely.get("hold") and st["session"]["name"] in ("SZABADEDZÉS","TESZTNAP")
                and getattr(self,"_erzes_ota_kor",0)!=len(self.korok)):
            self._erzes_ota_kor=len(self.korok)
            self.mond(self.T("erzes_kerdes"),"engineer","erzes_kerdes",60)
        if self.api_kulcs() and not self.kiertekeles.get("busy"):
            self.kiertekeles_kerese("garázs")

    def _edzo_radio(self, st, car, phase):
        if (phase != 5 or st.get("paused") or car.get("inPit") or self._veszely.get("hold") or self._elfoglalt()
                or getattr(self,"_mode",None)=="review"):
            return
        if self._jatek_sarga_volt or self._kek_aktiv or self.sarga_szektorok or self._zavar - ({"cold"} if self._mode=="warmup" else set()):
            return
        if (st["me"].get("speed") or 0) < 40 or time.monotonic() < self.trainer.battle:
            return
        lap = st["me"].get("lap") or 0
        if self._mode=="warmup":
            cold = self.trainer.summary.get("cold")
            if cold is not None and cold < 60:
                self.mond(Ketnyelvu("Még hidegek a gumik." if self.nyelv=="hu" else "Tyres are still cold.",
                                    "Még hidegek a gumik.", "Tyres are still cold."), "info", "warmup", 180)
            return
        if getattr(self,"_mode",None)=="race":
            brief=self.trainer.summary.get("brief") or {}
            outlook=self.trainer.summary.get("outlook") or {}
            pick=outlook.get("pick") or []
            if (outlook.get("reason")=="plan" and pick and pick[0]==lap+1
                    and getattr(self.trainer,"forecast_lap",None)!=lap and brief.get("code")=="race"):
                # Debounce the plan in case the projected rejoin oscillates in traffic.
                now=time.monotonic()
                prediction=(self.trainer.sid,lap,pick[0])
                if getattr(self.trainer,"forecast_key",None)!=prediction:
                    self.trainer.forecast_key=prediction
                    self.trainer.forecast_since=now
                elif now-self.trainer.forecast_since>=6:
                    self.trainer.forecast_lap=lap
                    hu,en="A jelenlegi terv szerint a következő kör végén javasolt a kiállás.","Current plan suggests a stop at the end of next lap."
                    call=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
                    call.code="pit_forecast"
                    self.mond(call,"strat","pit_forecast",60)
            else:
                self.trainer.forecast_key=None
            if brief.get("code") in ("wetter","drying","defend","attack"):
                self.mond(Ketnyelvu(brief[self.nyelv],brief["hu"],brief["en"]),"strat","brief_"+brief["code"],120)
            return
        if self._mode not in ("practice","qualifying") or not self._track_length:
            return
        if self._lap_dist > self._track_length * (.07 if self._mode=="qualifying" else .45):
            return
        # Leave space for the entire call before the next learned braking point.
        horizon=max(280,(st["me"].get("speed") or 0)/3.6*6+120)
        for turn in (getattr(self,"palya_info",None) or {}).get("kanyarok",[]):
            start=turn.get("fekpont_m")
            if start is not None and 0<=(start-self._lap_dist)%self._track_length<horizon:
                return
        tip=self.trainer.advice(lap)
        if not tip:
            return
        hu,en,lesson=tip
        text=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
        text.lesson=lesson
        text.code="lesson"
        recent=self.trainer.__dict__.setdefault("recent_tips",{})
        key=(self.trainer.sid, hu)
        if key in recent and 0 <= lap-recent[key] < 4:
            return
        if self._tiltott("coach","lesson") or time.time()-self.utoljara.get("coach",0)<25:
            return
        self.trainer.recent_tips={k:v for k,v in recent.items() if 0<=lap-v<4}
        self.trainer.recent_tips[key]=lap
        self.trainer.notified=lap
        self.mond(text,"coach","coach",25)

    KATEGORIA = {"HY": "Hypercar", "P2": "LMP2", "P3": "LMP3", "GTE": "GTE", "GT3": "GT3"}

    def _ki_az(self, c):
        """„a 7-es, Kiss Péter” – rajtszám és név (ami ismert)."""
        r = self._rajtszam(c, "A") if str(c.get("num") or "").isdigit() else ""
        r = (r[0].lower() + r[1:]) if r else ""
        nev = c.get("name") or ""
        hu = ", ".join(x for x in (r, nev) if x)
        en = ", ".join(x for x in (("#" + str(c["num"])) if c.get("num") else "", nev) if x)
        return Ketnyelvu(hu if self.nyelv == "hu" else en, hu, en)

    def _kor_becsles(self, c):
        return c.get("last") or c.get("best") or 0

    def _utolso_kor(self, st, me_car, fazis=None):
        """Bemondja, amikor az összesítésben első helyen álló autó megkezdi az utolsó kört (a kategóriájával, rajtszámával,
        nevével), többosztályos futamon a saját kategóriád első helyen álló autójáét is. Köralapú futamnál a köröszámból,
        időalapúnál: ha a célvonalon áthaladva a hátralévő idő kevesebb, mint egy köre, ez az utolsó (a futam az idő
        lejárta utáni első áthaladásnál ér véget). A többiek utolsó köre az, amelyik alatt az első helyezett leint."""
        ses = st["session"]
        if ses.get("name") != "VERSENY" or fazis not in (None, 5, 6):
            return
        U = self.__dict__.setdefault("_uk", {"korok": {}, "elso_kesz": False, "elso_cel": None, "oszt_kesz": False, "kulcs": None})
        kulcs = (ses.get("track"), ses.get("maxLaps"))
        if U["kulcs"] != kulcs:
            U.update({"korok": {}, "elso_kesz": False, "elso_cel": None, "oszt_kesz": False, "kulcs": kulcs})
        most = ses.get("elapsed") or 0
        ido = ses.get("timeLeft")
        cars = [c for c in st["cars"] if c.get("pos")]
        if not cars:
            return
        atlep = set()
        for c in cars:
            elozo = U["korok"].get(c["id"])
            if elozo is not None and c["laps"] > elozo:
                atlep.add(c["id"])
            U["korok"][c["id"]] = c["laps"]
        elso = min(cars, key=lambda c: c["pos"])
        sajat_oszt = me_car.get("cls")
        tobbosztalyos = len({c.get("cls") for c in cars}) > 1
        osztaly_elso = min((c for c in cars if c.get("cls") == sajat_oszt), key=lambda c: c["pos"], default=None)

        def utolso_e(c):
            if ses.get("maxLaps"):
                return c["laps"] == ses["maxLaps"] - 1
            kb = self._kor_becsles(c)
            return ido is not None and ido >= 0 and kb > 0 and ido < kb

        if not U["elso_kesz"]:
            if (elso["id"] in atlep and utolso_e(elso)) or (not ses.get("maxLaps") and ido == 0 and U.get("ido_volt", 1) > 0):
                # (ha a becslés nem jött be, az idő lejártakor mondjuk: az első helyen álló autó ebben a körben int le)
                U["elso_kesz"] = True
                U["elso_cel"] = most + (self._kor_becsles(elso) or 0) if elso["id"] in atlep else most + (self._kor_becsles(elso) or 0) * 0.5
                kat = self.KATEGORIA.get(elso.get("cls"), elso.get("cls") or "")
                self.mond(self.T("utolso_kor_elso", kat=(" " + kat) if kat else Ketnyelvu(" autó", " autó", " car"), ki=self._ki_az(elso)),
                          "flag", "utolsokor", 600)
                if not tobbosztalyos or (osztaly_elso and osztaly_elso["id"] == elso["id"]):
                    U["oszt_kesz"] = True
        elif tobbosztalyos and not U["oszt_kesz"] and osztaly_elso and osztaly_elso["id"] in atlep:
            kb = self._kor_becsles(osztaly_elso)
            if U["elso_cel"] is None or kb <= 0 or most + kb > U["elso_cel"]:
                U["oszt_kesz"] = True
                kat = self.KATEGORIA.get(osztaly_elso.get("cls"), osztaly_elso.get("cls") or "")
                self.mond(self.T("utolso_kor_osztaly", kat=kat, ki=self._ki_az(osztaly_elso)), "flag", "utolsokor_o", 600)
        U["ido_volt"] = ido if ido is not None else 1

    def _rossz_irany(self, st, me_car):
        """Ha a menetiránnyal szemben haladsz (a pályán megtett út csökken, legalább 15 m-t visszafelé, 8 km/h felett),
        szól, hogy fordulj meg – ahogy a játék is. A boxban nem."""
        L = st.get("trackLen") or 0
        d = me_car.get("lapDist")
        seb = st["me"].get("speed") or 0 if st.get("me") else 0
        R = self.__dict__.setdefault("_ri", {"d": None, "vissza": 0.0, "elore": 0.0})
        if not L or d is None or me_car.get("inPit"):
            R.update({"d": None, "vissza": 0.0, "elore": 0.0})
            return
        if R["d"] is not None:
            dd = d - R["d"]
            if dd > L / 2:
                dd -= L
            elif dd < -L / 2:
                dd += L
            if dd < -0.3 and seb > 8:
                R["vissza"] += -dd
                R["elore"] = 0.0
            elif dd > 0.3:
                R["elore"] += dd
                if R["elore"] > 20:
                    R["vissza"] = 0.0
        R["d"] = d
        if R["vissza"] >= 15:
            self.mond(self.T("rossz_irany"), "flag", "rosszirany", 8)
            R["vissza"] = 0.0

    def _zaszlo_sorrend(self):
        """A szektorjelzők sorrendje. A Le Mans Ultimate-ben egyenes: [0] = 1. szektor, [1] = 2., [2] = 3. – a 2026. 12. 14-i
        próbaversenyen a játék „sárga zászló az 1. szektorban” üzenetekor (a pilóta megpördült az 1. szektorban) és
        egy falnak csapódott autónál is a [0] jelző gyulladt fel. (Az rFactor 2 leírása szerinti „[0] = 3. szektor”
        sorrend az LMU-ban rossz szektort mondott.) Csak a játék autónkénti jelzéséből igazolt sorrend írhatja felül."""
        if self.beall.get("szektor_zaszlo_forras") == "jatek":
            return self.beall.get("szektor_zaszlo_sorrend", "egyenes")
        return "egyenes"

    def _zaszlo_naplo(self, extra, fazis, sz_flag):
        """Zászló-napló (RaceDesk_adatok/zaszlo_naplo.log): minden változásnál a játék nyers zászló-adatai –
        szektorjelzők, a te szektorod, a játék jelzése a te autódra –, hogy egy futam után pontosan lássuk a működést."""
        kulcs = (fazis, extra.get("yellowState"), tuple(sz_flag), extra.get("myRawSector"), extra.get("myPhase"))
        if kulcs == getattr(self, "_zaszlo_kulcs", None):
            return
        self._zaszlo_kulcs = kulcs
        try:
            ut = os.path.join(self.mappa, "zaszlo_naplo.log")
            if not os.path.exists(ut) or os.path.getsize(ut) < 3_000_000:
                with open(ut, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\tfazis={fazis}\tsarga_allapot={extra.get('yellowState')}"
                            f"\tszektorjelzok={list(sz_flag)}\tsajat_szektor_nyers={extra.get('myRawSector')}"
                            f"\tsajat_jelzes={extra.get('myPhase')}\tkor={extra.get('lap')}\ttav={extra.get('lapDist')}\n")
        except OSError:
            pass

    def _jatek_sarga(self, st, me_car, extra, sz_flag):
        """A sárga zászló pontosan úgy, ahogy a játék: amikor a játék a te autódat sárga zászló alá teszi
        (mIndividualPhase = 10, autónként, mint a kék zászló), azonnal bemondjuk; amikor leveszi, szólunk, hogy tiszta.
        Ugyanekkor a szektorjelzők sorrendjét is a játék igazolja: a te szektorod jelzőjének kell sárgának lennie.
        Visszaadja, hogy a játék adja-e ezt a jelzést (akkor a szektor-alapú bemondás csak naplóba megy)."""
        ip = extra.get("myPhase")
        if ip is None:
            return False
        most = time.time()
        sarga = ip == 10 and extra.get("phase") != 6      # teljes pályás sárgánál (FCY) azt mondjuk, nem a helyit
        if sarga and not self.beall.get("jatek_sarga_jelzes"):
            self.beall["jatek_sarga_jelzes"] = True          # a játék tölti ezt a jelzést: innentől erre hagyatkozunk
            self._ment()
        # a szektorjelzők sorrendje a játékból: a sárga alatt álló autód szektorának jelzője ég
        r = extra.get("myRawSector")
        if sarga and r in (0, 1, 2) and sum(1 for x in sz_flag if x == 1) == 1:
            szam = {0: 3, 1: 1, 2: 2}[r]
            rend = "rf2" if sz_flag[r] == 1 else ("egyenes" if sz_flag[szam - 1] == 1 else None)
            if rend and (self.beall.get("szektor_zaszlo_sorrend") != rend or self.beall.get("szektor_zaszlo_forras") != "jatek"):
                self.beall["szektor_zaszlo_sorrend"], self.beall["szektor_zaszlo_forras"] = rend, "jatek"
                self._ment()
        elozo = getattr(self, "_jatek_sarga_volt", False)
        self._jatek_sarga_volt = sarga
        boxban = bool(me_car.get("inPit"))
        if sarga and not elozo and not boxban and most - getattr(self, "_jatek_sarga_ota", 0) > 3.0:
            # a hely (ha ismert): lassú / álló autó előtted ebben a sárgában
            ok = self._sarga_ok(st, me_car)
            if ok:
                c, seb, elotte = ok
                self._cel_auto = c["id"]
                L = st.get("trackLen") or 0
                m = int(round(elotte / 50.0) * 50) or 50
                hu_hol, en_hol = self._kanyar_nal(c["lapDist"], L)
                mi = Ketnyelvu("álló" if seb < 1.5 else "lassú", "álló" if seb < 1.5 else "lassú", "Stopped" if seb < 1.5 else "Slow")
                self.mond(self.T("yellow_car", m=m, mi=mi, hol=Ketnyelvu(hu_hol if self.nyelv == "hu" else en_hol, hu_hol, en_hol)), "flag")
            else:
                sz = extra.get("mySector")
                self.mond(self.T("game_yellow", s=sz) if sz in (1, 2, 3) else self.T("game_yellow_0"), "flag")
            self._jatek_sarga_ota = most
        elif not sarga and elozo and not boxban and extra.get("phase") in (None, 5) and most - getattr(self, "_jatek_sarga_ota", 0) >= 1.0:
            self.mond(self.T("yellow_passed"), "flag", "sargaelhagy", 5)
        return bool(self.beall.get("jatek_sarga_jelzes"))

    def _sarga_ok(self, st, me_car):
        """A legközelebbi lassú / álló autó előtted (1200 m-en belül), ami a sárgát okozhatja: (autó, m/s, távolság)."""
        L = st.get("trackLen") or 0
        if not L:
            return None
        lassu = getattr(self, "_lassu_ota", {})
        seb = getattr(self, "_lassu_seb", {})
        jelolt = []
        for c in st["cars"]:
            if c.get("me") or c.get("inPit") or c["id"] not in lassu:
                continue
            elotte = (c["lapDist"] - me_car["lapDist"]) % L
            if 0 < elotte < 1200:
                jelolt.append((elotte, c))
        if not jelolt:
            return None
        elotte, c = min(jelolt, key=lambda x: x[0])
        return c, seb.get(c["id"], 5.0), elotte

    def _ment(self):
        cb = getattr(self, "ment_cb", None)
        if cb:
            try:
                cb()
            except Exception:
                pass

    def _sarga(self, st, me_car, sz_flag, sajat, szektor_nev, helyi=None, jatek_mod=False, fazis=5):
        """A szektorjelzés mindenkinek szól. A saját autó sárgája külön, elsőbbségi üzenet."""
        if fazis not in (None, 5):
            self._sarga_all = {}
            self._yellow_group = set()
            self.sarga_szektorok = []
            return
        most = time.time()
        allapot = self.__dict__.setdefault("_sarga_all", {})
        aktiv = {szektor_nev(i) for i, jel in enumerate(sz_flag[:3]) if jel == 1}
        self.sarga_szektorok = sorted(aktiv)
        box = bool(me_car.get("inPit"))
        hang = self.beall.get("szektor_sarga_hang", True) and not box
        previous = getattr(self,"_yellow_group",set())
        remaining = set()
        if previous and (not previous.issubset(aktiv) or sajat in previous):
            # A queued group announcement becomes invalid when the group changes.
            remaining = previous & aktiv
            for i in remaining:
                if i in allapot:
                    allapot[i]["jelzett"] = False
            self._yellow_group = set()
        remote = []
        for sz in sorted(aktiv, key=lambda x: (x != sajat, x)):
            a = allapot.setdefault(sz, {"ota": most})
            a.pop("tiszta", None)
            if box:
                a["box"] = True
                continue
            if a.pop("box", False):
                a.clear()
                a["ota"] = most
                continue
            if sz == sajat and (getattr(self, "_jatek_sarga_volt", False) or (helyi and sz in helyi)):
                a["helyi"] = a["jelzett"] = a["sajat"] = True
                continue
            if not hang or (sz != sajat and most - a["ota"] < 0.25):
                continue
            if sz == sajat and not jatek_mod and not a.get("helyi"):
                rovid = self.T("sector_yellow_most")
                rovid.sector = sz
                self.mond(rovid, "flag")               # abban a pillanatban, amikor a játék sárgát mutat
                a["helyi"] = a["jelzett"] = a["sajat"] = True
                a["reszlet"] = most + 1.5
            elif sz == sajat and a.get("reszlet") and most >= a["reszlet"]:
                a["reszlet"] = None
                if time.monotonic() - getattr(self, "_sargaauto_ota", -100) >= 6:
                    self.mond(self.T("sector_yellow_here", s=sz), "flag")
            elif not a.get("jelzett") and not (helyi and sz in helyi):
                remote.append(sz)
                a["jelzett"] = True
        # Távoli szektor villogó sárgája: ugyanazt a szektort 45 mp-en belül nem mondjuk újra (a sajátodat mindig).
        szolt = self.__dict__.setdefault("_tavoli_sarga", {})
        remote = [i for i in remote if i in remaining or not 0 <= most - szolt.get(i, -100) < 45]
        for sector in remote:
            szolt[sector] = most
        if len(remote)==1:
            self.mond(self.T("sector_yellow", s=remote[0]), "flag")
        elif remote:
            hu = "Sárga zászló. Érintett szektorok: " + ", ".join(map(str,remote)) + "."
            en = "Yellow flag in sectors " + ", ".join(map(str,remote)) + "."
            alert = Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
            self._yellow_group = set(remote)
            alert.code,alert.sectors = "multi_yellow",remote
            self.mond(alert,"flag")
        for sz in list(allapot):
            if sz in aktiv:
                continue
            a = allapot[sz]
            if not a.get("jelzett"):
                del allapot[sz]
                continue
            if most - a.setdefault("tiszta", most) >= 1:
                if hang and a.get("sajat") and sz == sajat and not jatek_mod:
                    self.mond(self.T("sector_clear", s=sz), "flag", "sargaelhagy", 5)
                del allapot[sz]

    def _kanyar_nal(self, d, L):
        """A pálya-tudásból: melyik kanyarnál van a d pont (±250 m) → (hu, en) toldalék, pl. „, a Toe kanyarnál”."""
        p = self.palya_info
        if not p or not p.get("kanyarok") or not L:
            return "", ""
        k = min(p["kanyarok"], key=lambda k: min(abs(k["apex_m"] - d) % L, L - abs(k["apex_m"] - d) % L))
        if min(abs(k["apex_m"] - d) % L, L - abs(k["apex_m"] - d) % L) > 250:
            return "", ""
        hu = self._kanyar_hol(k, "hu").replace(" kanyarban", " kanyarnál")
        en = self._kanyar_hol(k, "en").replace("In turn", "at turn").replace("At ", "at ")
        return ", " + hu[0].lower() + hu[1:], " " + en

    def _szektor_tav(self, st, d):
        """A pálya mentén d méter melyik szektorban van (a tanult szektorhatárokból), vagy None."""
        h = st.get("sectors") or []
        if len(h) < 2:
            return None
        return 1 if d < h[0] else (2 if d < h[1] else 3)

    def _lassu_elottem(self, st, me_car, sz_flag=(0, 0, 0), fazis=None, jatek_mod=False):
        """Lassú vagy álló autó a pályán (nem a boxban). Ha a szektorában sárga zászló van, a sárgát a baleset helyéhez
        kötve mondjuk – méterre és kanyarnévvel, ahogy a játék is csak a baleset előtt mutatja –, és ha elhagytad, szólunk.
        Visszaadja azokat a szektorokat, ahol a sárga oka (helye) ismert."""
        most = time.time()
        L = st.get("trackLen") or 0
        elozo = getattr(self, "_autopoz", {})
        lassu_ota = getattr(self, "_lassu_ota", {})
        uj = {}
        sajat_seb = (st["me"].get("speed") or 0) / 3.6
        lassuk = []
        jelen = {c["id"] for c in st["cars"]}
        for cid in list(lassu_ota):
            if cid not in jelen:
                lassu_ota.pop(cid, None)
        for c in st["cars"]:
            uj[c["id"]] = (most, c.get("total", 0))
            if c.get("inPit"):
                lassu_ota.pop(c["id"], None)
            if c.get("me") or c.get("inPit") or L <= 0 or c["id"] not in elozo:
                continue
            t0, tot0 = elozo[c["id"]]
            if most - t0 < 0.2:
                uj[c["id"]] = (t0, tot0)
                continue
            seb = (c.get("total", 0) - tot0) / (most - t0)
            if seb < 16.7:                               # 60 km/h alatt a pályán
                lassu_ota.setdefault(c["id"], most)
                self.__dict__.setdefault("_lassu_seb", {})[c["id"]] = seb
                lassuk.append((c, seb))
            else:
                lassu_ota.pop(c["id"], None)
        # A recovered vehicle can cause a new incident within the cooldown.
        for cid in list(getattr(self,"_slow_calls",{})):
            if cid not in jelen or (cid not in lassu_ota and cid in elozo and most-elozo[cid][0]>=.2
                                    and time.monotonic()-self._slow_calls[cid][0]>=8):
                del self._slow_calls[cid]
        self._autopoz, self._lassu_ota = uj, lassu_ota
        if len(lassuk) > 5 or fazis not in (None, 5) or me_car.get("inPit"):  # rajt előtt / garázsban / leintés után mindenki lassú: nem baleset
            return set()
        rend = self._zaszlo_sorrend()
        sz_nev = (lambda i: {0: 3, 1: 1, 2: 2}[i]) if rend == "rf2" else (lambda i: i + 1)
        sarga_szektorok = {sz_nev(i) for i in range(3) if sz_flag[i] == 1}
        # --- bemondás
        helyi = set()
        aktiv = getattr(self, "_sarga_autok", {})
        for c, seb in lassuk:
            elotte = (c["lapDist"] - me_car["lapDist"]) % L
            csz = self._szektor_tav(st, c["lapDist"])
            sargaban = csz in sarga_szektorok
            if sajat_seb <= 15 or not (40 < elotte < ELOTTE_MAX_M):
                continue
            # régóta (90 mp-e) ugyanott álló autó (kiesett, kilépett, a pálya szélén parkol): körönként nem mondjuk újra,
            # csak egyszer – és akkor újra, ha közben elmozdult (100 m-nél többet)
            bej = self.__dict__.setdefault("_allo_bejelentve", {})
            regota = most - lassu_ota.get(c["id"], most) > 90
            if regota and c["id"] in bej and abs(bej[c["id"]] - c["lapDist"]) < 100:
                continue
            m = int(round(elotte / 50.0) * 50) or 50
            hu_hol, en_hol = self._kanyar_nal(c["lapDist"], L)
            self._cel_auto = c["id"]
            hol_k = Ketnyelvu(hu_hol if self.nyelv == "hu" else en_hol, hu_hol, en_hol)
            if sargaban and jatek_mod:
                continue                                 # a sárgát a játék jelzése indítja (_jatek_sarga), a helyével együtt
            if sargaban:
                helyi.add(csz)
                szolt = self.__dict__.get("_slow_calls", {}).get(c["id"])
                if c["id"] not in aktiv and szolt and time.monotonic() - szolt[0] < 8:
                    aktiv[c["id"]] = {"t": most}         # erre az autóra épp most szóltunk: elég hozzá a szektor sárgája
                    helyi.discard(csz)
                    continue
                if c["id"] not in aktiv:
                    mi = Ketnyelvu("álló" if seb < 1.5 else "lassú", "álló" if seb < 1.5 else "lassú", "Stopped" if seb < 1.5 else "Slow")
                    self.mond(self.T("yellow_car", m=m, mi=mi, hol=hol_k), "flag", f"sargaauto{c['id']}", 40)
                    aktiv[c["id"]] = {"t": most}
                    if seb < 1.5:
                        bej[c["id"]] = c["lapDist"]
            elif seb < 8 and time.monotonic() - getattr(self, "_sargaauto_ota", -100) >= 5:
                szolt = self._slow_call(c["id"], "stopped_ahead" if seb < 1.5 else "slow_ahead",
                                        m=m, nev=c.get("name", ""), hol=hol_k)
                if szolt and seb < 1.5:
                    bej[c["id"]] = c["lapDist"]
        # elhagytad: a bemondott sárga autó mögötted van (vagy újra gyors), és előtted nincs másik sárga
        lassu_id = set(lassu_ota)          # amíg nem mérjük újra gyorsnak, lassúnak számít (nem minden lépésben mérünk)
        for cid in list(aktiv):
            c = next((x for x in st["cars"] if x["id"] == cid), None)
            mogotte = c is not None and 30 < (me_car["lapDist"] - c["lapDist"]) % L < L / 2
            if c is None or cid not in lassu_id or mogotte:
                del aktiv[cid]
                if (not aktiv and not getattr(self, "_jatek_sarga_volt", False)
                        and getattr(self, "_sajat_szektor", None) not in sarga_szektorok
                        and most - getattr(self, "_sarga_elhagyva", 0) > 10):
                    self.mond(self.T("yellow_passed"), "flag", "sargaelhagy", 10)
                    self._sarga_elhagyva = most
        self._sarga_autok = aktiv
        return helyi

    FENY_KUSZOB = 0.45  # RaceDesk advisory only, not a measured LMU rule.

    def mark_light(self):
        log=getattr(self,"light_log",None)
        return bool(log and log.event("pilot"))

    def _screen_lights(self,st,sid):
        reader=getattr(self,"ocr_reader",None)
        if not reader:
            return
        lights=st["lights"]
        active=(st.get("game")=="lmu" and not st.get("paused") and
                not st.get("garageMenu") and lights.get("en") is False)
        lights["ocr"],capture=reader.poll(sid,active)
        if capture is None:
            return
        self.light_log.screen_event(capture)
        self._lights_required("Turn on your headlights",screen=True)

    def _lights_required(self,t,screen=False):
        if not screen and getattr(self,"light_log",None):
            self.light_log.event("game")
        now=time.time()
        previous=getattr(self,"_feny_jatek",0)
        if getattr(self,"_lights",{}).get("en") is True or (previous and now-previous<10):
            return
        self._feny_jatek=now
        hu="Kapcsold fel a fényszórót!"
        msg=Ketnyelvu(hu if self.nyelv=="hu" else t,hu,t)
        msg.code="lights_required"
        self.mond(msg,"rc","lights_required",10,rc=None if screen else t)

    def _fenyszoro(self, st, me_car, L):
        """A light-level estimate is advisory. Only the game can require lights."""
        most = time.time()
        F = self.__dict__.setdefault("_feny", {"ota": None, "db": 0})
        level = (L or {}).get("feny")
        dark = isinstance(level,(int,float)) and 0 <= level < self.FENY_KUSZOB
        if L is not None:
            L["dark"] = dark
        if (not dark or not me_car or L.get("en") is not False or me_car.get("inPit")
                or st.get("garageMenu") or st.get("paused") or not me_car.get("me")
                or (st.get("game") or "lmu")!="lmu"):
            F["ota"] = None
            if (L or {}).get("en") or (isinstance(level,(int,float)) and level>=.5):
                F["db"] = 0
            return
        if F["ota"] is None:
            F["ota"] = most
            return
        if most - F["ota"] < 3 or F["db"] >= 3 or most - getattr(self, "_feny_jatek", 0) < 30 \
                or most - F.get("utolso", 0) < 30:
            return
        F["utolso"] = most
        F["db"] += 1
        self.mond(self.T("fenyszoro"), "rc", "fenyszoro", 30)

    def _rejoin(self, original=None):
        hu="Nézz körül, mielőtt visszaindulsz."
        en="Check traffic before rejoining."
        msg=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
        msg.code="rejoin_rc" if original else "rejoin_local"
        self.mond(msg,"rc","rejoin",15,rc=original)

    @staticmethod
    def _szakasz_vege(st,car):
        """Edzés vagy időmérő vége: a pályán még be kell fejezni a kört."""
        hu,en=("az időmérőnek","Qualifying") if st["session"].get("name")=="IDŐMÉRŐ" else ("az edzésnek","Practice")
        if car.get("inPit"):
            return f"Vége {hu}.",f"{en} is over."
        return f"Kockás zászló, vége {hu}. Fejezd be a kört, és gyere a boxba.",f"Chequered flag, {en.lower()} is over. Finish the lap and come in."

    def _announce_signal(self,code,szoveg=None):
        state=getattr(self,"_signals",None)
        if state and not state.accept(code,time.monotonic()):
            return
        hu,en=szoveg or race_signal.words(code)
        msg=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
        msg.code="lmu_"+code
        self.mond(msg,"rc",msg.code,0)

    def _jatek_uzenet(self, eredeti, forras="uzenet"):
        """A versenyirányítás (Race Control) üzenete: a képernyőn az eredeti, hivatalos szöveg látszik,
        a rádión a mérnök mondja el magyarul – ahogy a valóságban is."""
        t = " ".join(str(eredeti).split()).strip()
        if not t or len(t) < 3:
            return
        self._nyers_naplo(forras, t)
        target = re.match(r"car\s+#?(\d+)\s*[:, -]*\s*(.*)",t,re.I)
        command = target[2] if target else t
        if not target and command.casefold().startswith("chequered flag"):
            # ugyanaz a leintés, mint a játék állapotából: egyszer mondjuk, a szakasznak megfelelő szöveggel
            st=getattr(self,"utolso_allapot",None) or {}
            car=next((c for c in st.get("cars") or [] if c.get("me")),{})
            race=(st.get("session") or {}).get("name") in (None,"VERSENY")
            self._announce_signal("flag_end", None if race else self._szakasz_vege(st,car))
            return
        code=race_signal.parse(command)
        if code:
            if not target or target[1].lstrip("0")==getattr(self,"_my_number",""):
                self._announce_signal(code)
            return
        if command.casefold().rstrip("!. ")=="be careful when rejoining the circuit":
            if not target or target[1].lstrip("0")==getattr(self,"_my_number",""):
                self._rejoin(t)
            return
        if re.match(r"(turn on (?:your |the )?headlights?\b|driving in dark without headlights?\b|headlights (?:are (?:now )?required|are to be switched on|must be switched on)\b|switch on (?:your |the )?headlights?\b)",command,re.I):
            if target and target[1].lstrip("0")!=getattr(self,"_my_number",""):
                return
            self._lights_required(t)
            return
        if t.casefold() == "blue flag - stay predictable":
            self._forgalom_utan = time.monotonic() + 5
            self.mond(self.T("blue"), "blue", "kek", 5, rc=t)
            return
        hu, ismert = mernok_mondat(t)
        if ismert and not hu:
            return                                   # kezelőfelületi zaj (pl. „PIT READY”)
        if not ismert:
            saved = self.library.translation("rc:"+t) if getattr(self,"library",None) else None
            if saved or self.nyelv=="en":
                value = Ketnyelvu(saved if self.nyelv=="hu" else t,saved or t,t)
                value.source = "memory" if saved else "rule"
                self.mond(value,"rc","g:"+t.lower(),20,rc=t)
                if getattr(self,"library",None) and self.api_kulcs():
                    self.library.count("avoided")
                return
            if self.api_kulcs():
                self.q.put(("forditas", t))          # ismeretlen üzenet: az AI mondja el a mérnök szavaival
                return
            hu = self.T("game_msg", t=t).hu
        self.mond(Ketnyelvu(hu if self.nyelv == "hu" else t, hu, t), "rc", "g:" + t.lower(), 20, rc=t)

    def _nyers_naplo(self, forras, t):
        """Minden nyers játéküzenet fájlba (RaceDesk_adatok/jatek_uzenetek.log) – így látjuk a pontos szövegeket."""
        try:
            ut = os.path.join(self.mappa, "jatek_uzenetek.log")
            if os.path.exists(ut) and os.path.getsize(ut) >= 3_000_000:    # tele: a régi .1 néven marad, új kezdődik
                os.replace(ut, ut + ".1")
            if True:
                with open(ut, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{forras}\t{t}\n")
        except OSError:
            pass

    def _slow_call(self, vehicle, code, **kw):
        # Both scoring and spotter use the same LMU vehicle ID, including zero.
        now=time.monotonic()
        calls=self.__dict__.setdefault("_slow_calls",{})
        last=calls.get(vehicle)
        # A kimondott mondat autónként azonos: ugyanarra az autóra 25, egy másikra 8 mp-en belül nem ismételjük
        # (a közvetlenül előtted lévő másik autóra viszont mindig szólunk).
        if (last and now - last[0] < 25) or (code != "sp_slow" and any(now - t < 8 for t, _ in calls.values())):
            return False
        calls[vehicle]=(now,code)
        text=self.T(code,**kw)
        text.vehicle=vehicle
        self.mond(text,"spot" if code=="sp_slow" else "flag")
        return True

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
                self._slow_call(c.get("id"),"sp_slow")
        # „Tiszta” csak akkor, ha legalább fél másodperce tényleg tiszta (ne váltogasson balról–tiszta–balról között)
        tisztul = (S["bal"] and not bal or S["jobb"] and not jobb) and not (bal and not S["bal"] or jobb and not S["jobb"])
        if not tisztul:
            S["tisztul"] = None
        elif S.get("tisztul") is None:
            S["tisztul"] = most
        if (bal, jobb) != (S["bal"], S["jobb"]) and most - S["valt"] > 0.25 and (not tisztul or most - S["tisztul"] >= 0.5):
            S["tisztul"] = None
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
            self.mond(self.T("sp_behind"), "spot", "sp_behind", 45)
        S["mogott"] = mogott
        off = sum(1 for f in sp.get("surf", []) if f in (2, 3, 4)) >= 2   # fű / föld / kavics
        if off and not S["off"]:
            self.mond(self.T("sp_off"), "spot", "sp_off", 8)
        S["off"] = off
        if abs(sp.get("yaw", 0)) > 1.6 and sajat_seb < 120:
            self.mond(self.T("sp_spin"), "spot", "sp_spin", 10)

    def _biztonsag(self, st, auto, fazis):
        """A gyors telemetria már a részletes javítási adatok beérkezése előtt vétózhat."""
        me = st["me"]
        d = me.get("damage") or {}
        regi = ((getattr(self, "elozo", None) or {}).get("me") or {}).get("damage") or {}
        most = time.monotonic()
        box = bool(auto.get("inPit"))
        ido = d.get("impactAgo")
        becsapodas = (ido is not None and 0 <= ido < 2 and (d.get("impactMag") or 0) >= 100)
        ero = d.get("impactMag") or 0
        uj = (becsapodas and ero >= UTKOZES_HATAR and (regi.get("impactAgo") is None or regi["impactAgo"] > ido
                             or regi.get("impactMag") != d.get("impactMag")))
        uj = uj or (bool(d.get("detached")) and not regi.get("detached"))
        if uj and not box:
            self._utkozes = most
            if not getattr(self, "_utkozes_elott", None):      # több koccanás egymás után: az elsőtől számít
                self._utkozes_elott = dict(allapot=serules_allapot(regi, (getattr(self, "elozo", None) or {}).get("rest")))
            self._utkozes_elott["ota"] = most
        w = st.get("damageRest") or {}
        if w.get("javitva") or st.get("damageStamp", most) < getattr(self, "_utkozes", -1):
            w = {}
        def szam(x):
            return x if isinstance(x, (float, int)) and math.isfinite(x) else None
        def lista(v):
            return v if isinstance(v, list) and len(v) == 4 else [None]*4
        fut = lista(w.get("suspension"))
        gumi = lista(w.get("tires"))
        aero = szam((w.get("body") or {}).get("aero"))
        kerek = d.get("wheels") or []
        torott = [i for i, v in enumerate(fut) if szam(v) is not None and v >= 0.99]
        hiany = [i for i, v in enumerate(kerek) if v.get("detached")]
        defekt = any(v.get("flat") for v in kerek)
        nulla = [i for i, v in enumerate(gumi) if v == 0 and
                 (i in torott or i in hiany or any((szam(t) or 0) > 0 for t in gumi))]
        # A motor leállása önmagában nem bizonyít motorhibát.
        forro = bool(d.get("overheat"))
        lapos = [i for i, v in enumerate(kerek) if v.get("flat")]
        # Egyetlen defekt ép futóművel nem végzetes: a „Defekt … Gyere be a boxba!” a helyes tanács, nem a „Ne folytasd”.
        egy_defekt = len(lapos) == 1 and set(nulla) <= set(lapos)
        kritikus = bool(torott or hiany or (nulla and defekt and not egy_defekt))
        elozo = getattr(self, "_veszely", {})
        if not w and (elozo.get("suspension") or elozo.get("zeroTyres")) and elozo.get("critical") and not (st.get("damageRest") or {}).get("javitva"):
            kritikus = True
            torott = elozo["suspension"]
            nulla = elozo["zeroTyres"]
        var = most - getattr(self, "_utkozes", -100) < 6
        if not w and st.get("damageStamp") and st["damageStamp"] < getattr(self, "_utkozes", -1):
            var = True
        serult = bool(kritikus or nulla or forro or defekt or d.get("detached") or (aero or 0) >= 0.4
                      or any((szam(x) or 0) >= 0.4 for x in fut))
        rest_serult = bool((aero or 0) >= 0.4 or any((szam(x) or 0) >= 0.4 for x in fut))
        if not w and elozo.get("restDamage") and not (st.get("damageRest") or {}).get("javitva"):
            serult = rest_serult = True
        tilt = serult or var
        self._veszely = dict(critical=kritikus, hold=tilt, pit=box, hot=forro, suspension=torott,
                             zeroTyres=nulla, detachedWheels=hiany, aero=aero,
                             restDamage=rest_serult, check=bool(tilt and not serult))
        self._pozicio = auto.get("pos")
        self._radio_phase = fazis
        self._radio_kor = me.get("lap")
        if box or fazis not in (None, 3, 4, 5, 6):
            self.spot = {"bal": False, "jobb": False, "valt": 0.0, "off": False, "mogott": False}
        # Az ellenőrzés idejére csak várakoztatjuk a mérnök mondandóját; eldobni akkor kell, ha tényleg baj van.
        if (serult and (not elozo.get("hold") or elozo.get("check"))) or box != elozo.get("pit", False) or fazis != getattr(self, "_ai_fazis", None):
            self._ai_fazis = fazis
            self._tanacs_id = getattr(self, "_tanacs_id", 0) + 1
        if serult:
            self._tartott = [x for x in getattr(self, "_tartott", []) if x["kind"] in ("lap", "pb")]
        if box or fazis not in (5, 6, None):
            return
        if kritikus:
            if torott == [0, 2]:
                kod = "left_wheels" if nulla == torott else "suspension_left"
            elif torott == [1, 3]:
                kod = "right_wheels" if nulla == torott else "suspension_right"
            else:
                kod = "critical"
            if kod != elozo.get("warning") or elozo.get("pit"):
                self.mond(self.T(kod), "critical", kod, 8)
            self._veszely["warning"] = kod
        elif forro and not elozo.get("hot"):
            self.mond(self.T("engine_hot"), "dmg", "engine_hot", 30)
        elif (aero or 0) >= 0.4 and not elozo.get("restDamage"):
            self.mond(self.T("aero_damage"), "dmg", "aero_damage", 30)
        elif self._veszely["restDamage"] and not elozo.get("restDamage"):
            self.mond(self.T("susp_damage"), "dmg", "susp_damage", 30)
        elif uj and not defekt:
            self.mond(self.T("impact"), "dmg", "impact", 8)
        self._utkozes_eredmeny(d, st, w, serult, most)

    def _utkozes_eredmeny(self, d, st, w, serult, most):
        """Az „Ütközés!” után megmondjuk azt is, ha nem lett baj."""
        u = getattr(self, "_utkozes_elott", None)
        if not u:
            return
        if serult:
            self._utkozes_elott = None
            return
        eltelt = most - u["ota"]
        if eltelt < 4 or not w and eltelt < 12:
            return                              # megvárjuk az ütközés utáni friss sérülésadatot
        self._utkozes_elott = None
        if w and serules_allapot(d, st.get("damageRest")) == u["allapot"]:
            self.mond(self.T("impact_ok"), "dmg", "impact_ok", 8)

    def _tiltott(self, kind, kod):
        mode = getattr(self, "_mode", "monitor")
        if kind=="coach" and mode in ("race","warmup","review"):
            return True
        if mode=="qualifying" and kod not in ("pit_request","pit_cancel") and kind in ("rival","gaps","strat","info","traffic"):
            return True
        if mode=="review" and kind in ("traffic","pos","gaps","rival","strat","fuel"):
            return True
        v = getattr(self, "_veszely", {})
        fazis = getattr(self, "_radio_phase", None)
        if kind in ("pos", "rival") and (fazis not in (None, 5, 6) or v.get("pit")):
            return True
        if kind in ("engineer", "coach", "gaps", "rival", "strat", "info", "pos") or kod.startswith("strat_"):
            # Nem végzetes sérüléssel is ki kell állni: a boxablakot és az utolsó boxkört akkor is mondjuk.
            if v.get("hold") and not v.get("check") and (v.get("critical") or kod not in ("strat_last", "strat_window", "window_only") and not kod.startswith("query_")):
                return True
        return kind in ("coach", "gaps", "strat") and fazis not in (None, 5, 6)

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
            self._kek_aktiv = False
            return
        most = time.monotonic()
        if blue_jatek:
            if not getattr(self, "_kek_aktiv", False):
                self.mond(self.T("blue"), "blue", "kek", 5)
            self._kek_aktiv = True
            self._forgalom_utan = most + 5
            self.mogotte_tav.clear()
            return
        self._kek_aktiv = False
        if most < getattr(self, "_forgalom_utan", 0) or not st.get("trackLen"):
            return
        L = st["trackLen"]
        seb = max(20.0, (st["me"].get("speed") or 0) / 3.6)
        sajat_rang = OSZTALY_RANG.get(me_car["cls"], 9)
        jelolt = None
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
                if time.time() - self.utoljara.get(f"forgalom:{c['id']}", 0) < 45:
                    continue
                if jelolt is None or tav < jelolt[0]:
                    jelolt = tav, c
        if jelolt:
            tav, c = jelolt
            self._cel_auto = c["id"]
            self.mond(self.T("blue_car" if c.get("num") else "blue_car_nev", num=c.get("num"), nev=vezeteknev(c),
                             cls=CLS_NEV.get(c["cls"], c["cls"]), gap=f"{tav / seb:.1f}".replace(".", ",")),
                      "traffic", f"forgalom:{c['id']}", 45)
            self._forgalom_utan = most + 8
            self.mogotte_tav.clear()

    def _kor_vege(self, st, me_car, me, ervenyes=True, kor=None):
        szakasz = st["session"]["name"]
        ervenyes=ervenyes and not me.get("previousInvalid")
        utolso, legjobb = (me.get("lastLap", 0) if ervenyes else 0), me.get("best", 0)
        tyres = me.get("tyres") or []
        setup_sample = setup_kivonat(st.get("garageRest"))
        session = st.get("session") or {}
        self.korok.append({"setupKey": hash(tuple(sorted(setup_nevek.azonosito_resz(setup_sample).items()))) if isinstance(setup_sample,dict) else None,
                           "setupTrack": session.get("trackTemp"),
                           "wetSetup": (session.get("rain") or 0) > .01 or (session.get("wetAvg") or 0) > .01,
                           "game":st.get("game"), "length":st.get("trackLen"),
                           "compound":[t.get("compound") for t in tyres],
                           "kor": kor if kor is not None else me["lap"] - 1,
                           "ido": fmt_kor(utolso) if utolso > 0 else "érvénytelen / nincs idő", "ido_s": round(utolso, 3) if utolso > 0 else None,
                           "s1": round(me.get("lastS1", 0), 3) if ervenyes else None,
                           "s2": round(me.get("lastS2", 0), 3) if ervenyes else None, "uzemanyag_L": round(me.get("fuel", 0), 2),
                           "gumi_hok_BE_JE_BH_JH": [t.get("temps") for t in tyres],
                           "karkasz": [t.get("carcass") for t in tyres], "kopas": [t.get("wear") for t in tyres],
                           "nyomas": [t.get("press") for t in tyres], "fek": [t.get("brake") for t in tyres],
                           "hely": me_car["pos"], "box": bool(me_car.get("inPit")) or bool(getattr(self, "_box_korben", False)),
                           "allas_s": round(getattr(self, "_allas_korben", 0.0), 1),
                           "pulzus": (st.get("hr") or {}).get("bpm")})
        z = getattr(self, "_zavarok", {}).pop(self.korok[-1]["kor"], {})
        if z:
            self.korok[-1]["excluded"] = {str(b): sorted(ok) for b, ok in z.items()}
        if getattr(self,"garage",None) and self.garage.armed:
            self.garage.laps.append(self.korok[-1])
        self.korok = self.korok[-80:]
        self._box_korben = bool(me_car.get("inPit"))
        self._allas_korben = 0.0
        ses = st["session"]
        self.strat = None
        self._terv_ido = 0
        self.strategy_error = None
        try:
            self._strat_kor(st, me_car, me, legjobb or utolso)
        except Exception as exc:
            self.strategy_error = type(exc).__name__
        setup = setup_kivonat(st.get("garageRest"))
        idoj = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in
                {"levego_C": ses.get("air"), "palya_C": ses.get("trackTemp"), "eso": ses.get("rain"), "nedvesseg": ses.get("wetAvg"),
                 "felho": ses.get("cloud"), "szel": ses.get("windSpeed")}.items()}
        self.naplo.kor(dict(self.korok[-1], datum=time.strftime("%H:%M:%S")), setup, idoj)
        try:
            self.archiv.kor(dict(self.korok[-1], datum=time.strftime("%H:%M:%S"), oszt_hely=me_car.get("classPos")), idoj, setup)
            if getattr(self, "trainer", None) and ervenyes and utolso>0 and not self.korok[-1].get("box"):
                self.trainer.request(self.korok[-1]["kor"])
            if getattr(self,"_mode",None) == "practice" and not (me.get("identity") or {}).get("fixed"):
                self._setup_figyel(setup)
            self._coach(st, szakasz)
            self.palya_frissit(st)
            # A gyorsabb ellenfél adata a kiértékelés része. A rádión csak egy feladatot adunk.
        except Exception as exc:
            self.strategy_error = "lap/" + type(exc).__name__
        hu = self.nyelv == "hu"
        if legjobb and abs(utolso - legjobb) < 1e-3:
            tobbi = [c["best"] for c in st["cars"] if not c.get("me") and (c.get("best") or 0) > 0]
            leggyorsabb = szakasz == "VERSENY" and len(self.korok) > 1 and tobbi and utolso < min(tobbi)
            self.mond(self.T("pb_best" if leggyorsabb else "pb", lap=fmt_kor(utolso)), "pb", "pb", 5)
        elif not ervenyes and getattr(self, "_ervenytelen_szolt", None) == self.korok[-1].get("kor"):
            pass                                    # menet közben már szóltunk
        elif not ervenyes and not self.korok[-1].get("box") and len(self.korok) > 1 and getattr(self, "_radio_phase", 5) == 5:
            self.mond(self.T("lap_deleted"), "rc", "lap_deleted", 30)
        elif szakasz != "VERSENY" and legjobb and utolso > 0:
            d = utolso - legjobb
            ds = (f"+{d:.1f}" if d >= 0 else f"{d:.1f}")
            self.mond(self.T("lap", lap=fmt_kor(utolso), d=ds.replace(".", ",")), "lap", "lap", 5)
        # Hatótávriasztás kizárólag a közös tervből (_tervezo és _strat_kor).
        # hátrányok versenyben, minden 2. körben
        if szakasz == "VERSENY" and me["lap"] % 2 == 0:
            # a saját kategóriádban előtted és mögötted lévő autó (multiclassban egy másik kategória autója nem ellenfél)
            autok = sorted([c for c in st["cars"] if c.get("cls") == me_car.get("cls")], key=lambda c: c["pos"])
            i = next((k for k, c in enumerate(autok) if c.get("me")), None)
            if i is not None:
                lapT = legjobb or utolso or 120
                def gap(c):
                    g, korok = self.kulonbseg(me_car, c, st.get("trackLen") or 0, lapT)
                    if g is None:
                        return self.T("gap_kor" if c.get("num") else "gap_kor_nev", num=c.get("num"), nev=vezeteknev(c), n=abs(korok))
                    s = f"{abs(g):.1f}"
                    return self.T("gap_ahead" if c.get("num") else "gap_ahead_nev", num=c.get("num"), nev=vezeteknev(c), g=s.replace(".", ","))
                a = gap(autok[i - 1]) if i > 0 else "–"
                b = gap(autok[i + 1]) if i + 1 < len(autok) else "–"
                self.mond(self.T("gaps", a=a, b=b), "gaps", "gaps", 30)
        # Claude-alapú rádió (ha van kulcs)
        if szakasz == "VERSENY" and me["lap"] % 3 == 0 and getattr(self, "_radio_phase", 5) == 5 and not me_car.get("inPit") and not self._tiltott("engineer", ""):
            tactical = self.trainer.summary.get("tactical",{}) if getattr(self,"trainer",None) else {}
            parts = radiotar.race(getattr(self,"terv",None) or {},tactical,self.nyelv,getattr(self,"variant",0))
            if parts and getattr(self,"library",None):
                self._local(parts,"race_update",False)
            elif self.api_kulcs():
                self.q.put(("radio", self._osszefoglalo(st, me_car, reszletes=False)))
        # kiállás edzésen -> kiértékelés
        if st.get("game")!="lmu" and szakasz in ("SZABADEDZÉS", "TESZTNAP") and me_car.get("inPit") and len(self.korok) >= 3:
            # a beállításhoz kell a pilóta érzése is: ha a legutóbbi visszajelzés óta legalább 3 kört ment, megkérdezzük
            if not getattr(self, "_volt_box", False) and len(self.korok) - getattr(self, "_erzes_ota_kor", 0) >= 3:
                self._erzes_ota_kor = len(self.korok)
                self.mond(self.T("erzes_kerdes"), "engineer", "erzes_kerdes", 60)
            self.kiertekeles_kerese("box")
        self._volt_box = bool(me_car.get("inPit"))

    # ---------------- Claude (LLM) ----------------
    def kiertekeles_kerese(self, ok="kérés"):
        if not self.api_kulcs():
            self.kiertekeles.update({"err": "nokey"})
            return False
        if self.kiertekeles.get("busy"):
            return False
        self.kiertekeles.update({"busy": True, "err": "", "started": time.time()})
        # a kiértékelés ahhoz a szakaszhoz tartozik, amelyikben kérték (amíg elkészül, a játék már a következőt indíthatja)
        self._kiert_cel = self.naplo.cel()
        if ok=="garázs":
            ok=(ok,self.garage,self.garage.report)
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
        return f"{'Az' if maganhangzo(szam(n)) else 'A'} {n}-{Mernok._szam_tol(n)} kanyarban"

    @staticmethod
    def _szam_tol(n):
        """A szám -s képzője: 7-es, 3-as, 5-ös, 6-os, 20-as."""
        n = int(n)
        return ({1: "es", 2: "es", 3: "as", 4: "es", 5: "ös", 6: "os", 7: "es", 8: "as", 9: "es"}[n % 10] if n % 10 else
                {1: "es", 2: "as", 3: "as", 4: "es", 5: "es", 6: "as", 7: "es", 8: "as", 9: "es"}.get((n // 10) % 10, "as"))

    @staticmethod
    def _rajtszam(c, rag=""):
        """Rajtszám magyarul ragozva: („A 7-es”, „7-esnek”); rajtszám nélkül a név. rag: "" | "nak"."""
        from kiejtes import szam
        num = str(c.get("num") or "")
        if not num.isdigit():
            return c.get("name") or ""
        tol = Mernok._szam_tol(int(num))
        if rag == "nak":
            return f"{num}-{tol}{'nek' if tol in ('es', 'ös') else 'nak'}"
        if rag == "A":
            return f"{'Az' if szam(int(num))[:1] in 'aáeéiíoóöőuúüű' else 'A'} {num}-{tol}"
        return f"{num}-{tol}"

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
        self.coach_eredmeny = None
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
                               "kanyarok": [{k: e[k] for k in ("kanyar", "nev", "apex_m", "ido_kul", "fekpont_kul_m", "min_seb_kul", "gaz_kul_m", "kijarat_kul", "gurulas_kul_m", "vonal_m")}
                                            | {"ok_hu": coach.ok_szoveg(e, "hu"), "ok_en": coach.ok_szoveg(e, "en"),
                                               "min_seb": e["most"]["min_seb"], "ref_min_seb": e["ref"]["min_seb"]} for e in el]}
        self._edzes = (self._edzes + [self.coach_eredmeny])[-5:]
        # Az edző a háttérben több körből választ egyetlen feladatot.

    def gyorsabb_adat(self, st):
        """A saját legjobb köröd kanyar-minimumsebessége az osztály leggyorsabb autójának legjobb köréhez képest
        (a játék pozíció-adataiból; a fékpontjukat és pedáljukat nem látjuk, csak a sebességüket)."""
        try:
            f = getattr(self, "gyorsabb_forras", None)
            pr = f() if f else None
            hossz = st.get("trackLen") or 0
            sid = self.archiv.akt
            sajat = self.archiv.legjobb_nyom(None, szakasz_id=sid) if sid else None
            if not pr or not sajat or not hossz or pr["ido"] >= sajat["ido"] - 0.05:
                return None
            auto = next((c for c in st.get("cars", []) if str(c.get("id")) == str(pr["id"])), {})
            sor = coach.gyorsabb_osszevetes(sajat["minta"], pr["pontok"], hossz)
            nevek = self.kanyar_nevek(st, sajat["minta"]) or {}
            for e in sor:
                e["nev"] = nevek.get(e["kanyar"])
            return {"ki": auto.get("name"), "rajtszam": auto.get("num"), "legjobb_kore": pr["ido"], "te": sajat["ido"],
                    "kanyarok": sor, "megjegyzes": "km/h, a kanyar legkisebb sebessége; negatív kul = ő gyorsabb ott"}
        except Exception:
            return None

    def _gyorsabb_tanacs(self, st):
        """Szakaszonként egyszer (edzésen / időmérőn): ahol az osztály leggyorsabbja legalább 5 km/h-val gyorsabban
        viszi át a kanyart, azt bemondjuk."""
        if getattr(self, "_gy_mondva", None) == self.archiv.akt:
            return
        gy = self.gyorsabb_adat(st)
        if not gy or not gy["kanyarok"]:
            return
        e = min(gy["kanyarok"], key=lambda e: e["kul"])
        if e["kul"] > -5:
            return
        self._gy_mondva = self.archiv.akt
        c = {"num": gy["rajtszam"], "name": gy["ki"]}
        hol_hu = self._kanyar_hol({"kanyar": e["kanyar"], "nev": e["nev"]}, "hu")
        hol_en = self._kanyar_hol({"kanyar": e["kanyar"], "nev": e["nev"]}, "en")
        d = f"{abs(e['kul']):.0f}"
        self.mond(self.T("coach_gyorsabb", hol=Ketnyelvu(hol_hu if self.nyelv == "hu" else hol_en, hol_hu, hol_en),
                         ki=Ketnyelvu(self._rajtszam(c, "A").replace("A ", "a ", 1).replace("Az ", "az ", 1) if self.nyelv == "hu" else f"#{c['num'] or c['name']}",
                                      self._rajtszam(c, "A").replace("A ", "a ", 1).replace("Az ", "az ", 1), f"#{c['num'] or c['name']}"), d=d),
                  "coach", "coach_gy", 600)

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
            gy = self.gyorsabb_adat(st)
            if gy:
                ki["leggyorsabb_az_osztalyban_vs_te"] = gy
            if sid and hossz:
                ny = self.archiv.szakasz_nyomai(sid, 6)
                if len(ny) >= 3:
                    ki["egyenletesseg_utolso_korok"] = coach.egyenletesseg(ny, hossz, sz_leg["minta"] if sz_leg else None)
        except Exception as h:
            ki["hiba"] = str(h)
        return ki or "még nincs elég teljes kör a kanyarelemzéshez"

    # ---------------- stratégia ----------------
    def _strat_kor(self, st, me_car, me, kor_ido):
        """Minden kör végén: virtuális energia körönként, boxveszteség mérése, kiállási ablak, spórolás – bemondással (versenyen)."""
        # virtuális energia fogyása körönként (tankolás / újratöltés nélküli körökből)
        ve = me.get("ve")
        h = getattr(self, "_ve_tort", [])
        if ve is not None and ve >= 0:
            if h and 0 < h[-1] - ve < 0.5:
                self._ve_fogy = (getattr(self, "_ve_fogy", []) + [h[-1] - ve])[-4:]
            h = (h + [ve])[-6:]
        self._ve_tort = h
        vpl = median(self._ve_fogy[-3:]) if getattr(self, "_ve_fogy", None) else None
        # boxveszteség: a saját kiállásaidból mérve, pályánként megjegyezve
        bv = strategia.boxveszteseg([{"ido": k.get("ido_s"), "box": k.get("box"), "allas": k.get("allas_s") or 0,
                                       "zavart": "yellow" in str(k.get("excluded") or "")} for k in self.korok])
        palya = st["session"].get("track")
        if bv and palya:
            tar = self.beall.setdefault("boxveszteseg_palyankent", {})
            regi = tar.get(palya)
            if not isinstance(regi, (int, float)) or not 8 < regi < 60:
                regi = 0                                  # a régi, a boxban állást is tartalmazó mérés nem számít
            if abs(regi - bv) >= 0.5:
                tar[palya] = bv
                cb = getattr(self, "ment_cb", None)
                if cb:
                    try:
                        cb()
                    except Exception:
                        pass
                self.mond(self.T("pitloss", s=f"{bv:.1f}".replace(".", ",")), "strat", "pitloss", 600)
        if st["session"].get("name") != "VERSENY" or not kor_ido:
            self.strat = None
            return
        akt = me_car.get("laps", 0) + 1
        tiszta = [k["ido_s"] for k in self.korok if k.get("ido_s") and not k.get("box") and not k.get("excluded")]
        kor_ido = median(tiszta[-5:]) if tiszta else kor_ido
        terv = tervezo.boxterv(st, me_car, kor_ido, vpl)
        if not terv:
            self.strat = None
            return
        hatra = terv["left"]
        er = strategia.eroforras(me, vpl)
        ab = {"kiallas": terv.get("stops"), "ablak": [terv["start"], terv["end"]] if "start" in terv else None}
        box_v = st.get("pitLoss")
        # a visszaállás becsléséhez a kiszolgálás (tankolás, kerékcsere) ideje is kell: a legutóbbi mért állásidő
        allasok = [k.get("allas_s") for k in self.korok if (k.get("allas_s") or 0) > 3]
        vissza = (strategia.visszaallas(st, me_car, box_v+allasok[-1], kor_ido)
                  if box_v and box_v>0 and allasok and st["session"].get("flag")=="GREEN"
                  and not st.get("paused") and len(tiszta)>=3 else None)
        spor = terv.get("savePct")
        self.strat = {"hatralevo_kor": hatra, "uzemanyag_kor": er["uzemanyag_kor"] and round(er["uzemanyag_kor"], 1),
                      "ve_kor": er["ve_kor"] and round(er["ve_kor"], 1), "korlat": er["korlat"], "kiallas": (ab or {}).get("kiallas"),
                      "ablak": (ab or {}).get("ablak"), "boxveszteseg_s": box_v, "ha_most_kiallsz": vissza, "sporolas_szazalek": spor,
                      "aktualis_kor": akt}
        if terv.get("urgent"):
            hu,en=("Kevés a virtuális energia. Ellenőrizd a hatótávot!","Virtual energy low. Check range!") if terv["ve"] else (
                "Kevés az üzemanyag. Ellenőrizd a hatótávot!","Fuel low. Check range!")
            call=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
            call.code="urgent_range"
            self.mond(call,"fuel","urgent_range",60)
            return
        if (terv.get("stops") or 0) > 0 and not terv["ve"] and 1.4 <= terv["range"] < 3.2 and akt < terv["end"]:
            self.mond(self.T("fuel_low", l=f'{terv["range"]:.1f}'.replace(".", ",")), "fuel", "fuellow", 20)
        if not ab or not ab.get("ablak"):
            return
        a, b = ab["ablak"]
        if er["korlat"] == "virtuális energia" and er["ve_kor"] is not None:
            self.mond(self.T("strat_veloss", k=f"{er['ve_kor']:.1f}".replace(".", ",")), "strat", "veloss", 900)
        # Az ablak eleje minden körrel együtt halad: csak akkor új hír, ha a vége több mint egy kört változott.
        mondva = getattr(self, "_ablak_mondva", None)
        if a <= akt < b and (mondva is None or abs(mondva[1] - b) > 1):
            self._ablak_mondva = (a, b)
            kihez = ""
            if vissza and vissza.get("elotte") and vissza["elotte"].get("res_s") is not None:
                e = vissza["elotte"]
                ki_hu = self._rajtszam({"num": e.get("num"), "name": e.get("nev")}, "A")
                ki_hu = ki_hu[0].lower() + ki_hu[1:]
                hu = f", {ki_hu} mögé, {e['res_s']:.1f} másodpercre".replace(".", ",")
                kihez = Ketnyelvu(hu, hu, f", {e['res_s']:.1f} s behind #{e['num'] or e['nev']}")
            if vissza:
                self.mond(self.T("strat_window", a=a, b=b, hely=vissza["hely"], kihez=kihez), "strat", "ablak", 60)
            else:
                nev=lambda n: "az" if str(n)[0]=="5" or n==1 else "a"
                hu,en=f"Kiállási ablak {nev(a)} {a}. és {nev(b)} {b}. kör között.",f"Pit window from lap {a} to {b}."
                call=Ketnyelvu(hu if self.nyelv=="hu" else en,hu,en)
                call.code="window_only"
                self.mond(call,"strat","ablak",60)
        if akt == b and terv.get("mandatory"):
            self.mond(self.T("required_last"), "flag", "ablakvege", 120)
        elif akt == b and ab["kiallas"] >= 1 and not (terv["range"] >= terv["left"] and spor):
            # (ha a célig elég, csak a tartalék hiányzik, akkor spórolást kérünk, nem boxkiállást)
            code = "fuel_box" if not terv["ve"] and terv["range"] < 1.4 else "strat_last"
            self.mond(self.T(code), "flag", "ablakvege", 120)
        if spor and st["session"].get("flag")=="GREEN" and not st.get("paused"):
            self.mond(self.T("strat_save", p=f"{spor:.1f}".replace(".", ",")), "strat", "sporolas", 600)

    def _strat_fcy(self, st, me_car, y=None):
        """Teljes pályás sárga / biztonsági autó: ilyenkor a kiállás kevesebb időbe kerül a többiekhez képest."""
        S = getattr(self, "strat", None)
        if not S or not S.get("kiallas") or not S.get("ablak"):
            return
        a, b = S["ablak"]
        akt = me_car.get("laps", 0) + 1
        if akt > b or me_car.get("inPit"):
            return
        # Az ablak nyílása előtt a kiállás eggyel több megállást jelentene: akkor csak tájékoztatunk.
        # Boxba csak nyitott boxutcánál hívunk (a játék jelzése: 1–2 zárva, 3 csak a vezető körben lévőknek).
        kod = "strat_fcy_box" if a <= akt else "strat_fcy_info"
        if kod == "strat_fcy_box" and (y in (1, 2) or y == 3 and me_car.get("lapsBehind")):
            return
        if getattr(self, "_fcy_mondva", None) == kod:
            return
        self._fcy_mondva = kod
        if kod == "strat_fcy_box":
            self.mond(self.T(kod), "flag", "fcybox", 60)
        else:
            self.mond(self.T(kod, a=a), "strat", "fcyinfo", 60)

    @staticmethod
    def kulonbseg(me_car, c, L, lap_t):
        """A c autó és a saját autó közötti különbség: (másodperc, kör). Pozitív = c mögötted van.
        Ha legalább egy kör a különbség (lekörözött / leköröződ autó), a kört adja (mp = None) – a köridővel
        felszorzott távolság ilyenkor értelmetlen (pl. „323 másodperc”). Egy körön belül a játék saját időbeli
        hátránya (a vezetőhöz mért idők különbsége) a pontosabb; ha az nincs vagy nem hihető, a távolságból becsül."""
        if not L:
            return None, 0
        d = (me_car.get("total") or 0) - (c.get("total") or 0)
        kor = int(abs(d) // L)
        if kor >= 1:
            return None, kor if d > 0 else -kor
        g1, g2 = me_car.get("gap"), c.get("gap")
        if (g1 is not None and g2 is not None and (me_car.get("lapsBehind") or 0) == (c.get("lapsBehind") or 0)
                and (g1 > 0 or g2 > 0)):
            ido = g2 - g1
            if abs(ido) < lap_t * 1.2 and (ido > 0) == (d > 0):
                return ido, 0
        return d / L * lap_t, 0

    # ---------------- ellenfelek ----------------
    def _ellenfelek(self, st, me_car):
        """Az osztályodban közvetlenül előtted és mögötted lévő autó kiállása és kijövetele (versenyen), és hogy
        hány köre van a gumin. Minden autónál megjegyzi a kiállások számát és a stint hosszát (a mérnök kérdéseihez)."""
        L = st.get("trackLen") or 0
        if not L:
            return
        if getattr(self, "_radio_phase", 5) not in (5, 6):
            self._ell = {}
            return
        E = getattr(self, "_ell", {})
        verseny = st["session"].get("name") == "VERSENY"
        osztaly = sorted([c for c in st["cars"] if c.get("cls") == me_car.get("cls")], key=lambda c: c.get("pos") or 999)
        i = next((k for k, c in enumerate(osztaly) if c.get("me")), None)
        elotte = osztaly[i - 1] if i is not None and i > 0 else None
        mogotte = osztaly[i + 1] if i is not None and i + 1 < len(osztaly) else None
        kor_ido = (st["me"].get("best") or st["me"].get("lastLap") or 0) or 120
        for c in st["cars"]:
            if c.get("me"):
                continue
            x = E.setdefault(c["id"], {"pits": c.get("pits", 0), "box": bool(c.get("inPit")), "kiallas_kor": None})
            szomszed = c is elotte or c is mogotte
            ki = Ketnyelvu("Az előtted lévő" if c is elotte else "A mögötted lévő", "Az előtted lévő" if c is elotte else "A mögötted lévő",
                           "The car ahead," if c is elotte else "The car behind,")
            num = self._rajtszam(c)
            num_en = f"#{c.get('num')}" if c.get("num") else (c.get("name") or "")
            num_k = Ketnyelvu(num, num, num_en)
            if c.get("inPit") and not x["box"]:
                x["kiallas_kor"] = c.get("laps")
                if verseny and szomszed:
                    self.mond(self.T("rival_in", ki=ki, num=num_k), "rival", f"rivin{c['id']}", 60)
            elif x["box"] and not c.get("inPit"):
                if verseny and (szomszed or x.get("figyelt")):
                    g, korok = self.kulonbseg(me_car, c, L, kor_ido)
                    mogott = (korok > 0) if g is None else (g > 0)
                    hol = Ketnyelvu("mögötted" if mogott else "előtted", "mögötted" if mogott else "előtted",
                                    "behind you" if mogott else "ahead of you")
                    alany = self._rajtszam(c, "A")
                    if g is None:
                        self.mond(self.T("rival_out_kor", num=Ketnyelvu(alany, alany, num_en), n=abs(korok), hol=hol),
                                  "rival", f"rivout{c['id']}", 60)
                    else:
                        self.mond(self.T("rival_out", num=Ketnyelvu(alany, alany, num_en), g=f"{abs(g):.1f}".replace(".", ","), hol=hol),
                                  "rival", f"rivout{c['id']}", 60)
            x["figyelt"] = szomszed or (x.get("figyelt") and c.get("inPit"))
            x["box"], x["pits"] = bool(c.get("inPit")), c.get("pits", 0)
        self._ell = E
        # stint: az előtted lévő sokkal régebbi gumin van (verseny, ritkán)
        if verseny and elotte:
            sajat = (me_car.get("laps") or 0) - (me_car.get("stintStart") or 0)
            ové = (elotte.get("laps") or 0) - (elotte.get("stintStart") or 0)
            if ové >= sajat + 8 and sajat >= 3:
                num = self._rajtszam(elotte, "nak")
                self.mond(self.T("rival_stint", num=Ketnyelvu(num, num, f"#{elotte.get('num')}"), k=ové, e=sajat), "rival", "rivstint", 900)

    def ellenfel_adat(self, st, me_car, db=3):
        """A mérnöknek: az osztályodban körülötted lévő autók (±db hely) – rés, körök, kiállások, kör a gumin."""
        L = st.get("trackLen") or 0
        kor_ido = (st["me"].get("best") or st["me"].get("lastLap") or 0) or 120
        osztaly = sorted([c for c in st["cars"] if c.get("cls") == me_car.get("cls")], key=lambda c: c.get("pos") or 999)
        i = next((k for k, c in enumerate(osztaly) if c.get("me")), 0)
        ki = []
        for c in osztaly[max(0, i - db): i + db + 1]:
            if c.get("me"):
                continue
            ki.append({"osztaly_hely": c.get("classPos"), "rajtszam": c.get("num"), "nev": c.get("name"),
                       "res_hozzad_s": (lambda g: round(-g[0], 1) if g[0] is not None else None)(self.kulonbseg(me_car, c, L, kor_ido)),
                       "kor_kulonbseg": -self.kulonbseg(me_car, c, L, kor_ido)[1],
                       "utolso_kor": c.get("last") or None, "legjobb_kor": c.get("best") or None, "kiallasok": c.get("pits"),
                       "kor_a_gumin": (c.get("laps") or 0) - (c.get("stintStart") or 0), "boxban": bool(c.get("inPit"))})
        return ki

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
            f.update(regi=f["akt"], akt=sid, kesz=False, valt=valt, last_choice=None)
            if valt:
                self.mond(self.T("setup_valt", valt=Ketnyelvu(setup_nevek.szovegesen(valt, 3), setup_nevek.szovegesen(valt, 3),
                                                               setup_nevek.szovegesen(valt, 3, "en"))), "info", "setupvalt", 20)
            return

    def _setup_eredmeny(self):
        # Wait for the worker to finish the current lap. Never query telemetry on the 30 Hz loop.
        f = getattr(self,"setup_kov",None)
        if not f or f["kesz"] or not f["valt"] or f["szakasz"] != self.trainer.sid:
            return
        data = self.trainer.details
        trial = data.get("setup")
        if not trial or data.get("sid") != self.trainer.sid or not self.korok or data.get("lap") != self.korok[-1]["kor"]:
            return
        if (trial["a"],trial["b"]) != (f["regi"],f["akt"]):
            return
        if trial.get("single") is False:
            f["kesz"]=True
            self.mond("Nem különíthető el egyetlen állítás hatása. Végezzünk külön próbát." if self.nyelv=="hu"
                      else "Cannot isolate one change. Test one setting at a time.", "info","setuphatas",30)
            return
        d, uncertain, steadier = trial["delta"], trial["choice"]=="repeat", trial["steadier"]
        if f.get("last_choice") == trial["choice"]:
            return
        f["last_choice"] = trial["choice"]
        f["kesz"] = not uncertain
        ds = f"{abs(d):.1f}".replace(".", ",")
        kulcs = "setup_ugyanaz" if abs(d) < 0.1 else ("setup_jobb" if d < 0 else "setup_rosszabb")
        if uncertain:
            kulcs="setup_steady" if steadier else "setup_ugyanaz"
        self.mond(self.T(kulcs, d=ds), "info", "setuphatas", 30)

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

    @staticmethod
    def _kor_kivonat(k):
        if not k.get("excluded"):
            return k
        okok = sorted({x for ok in k["excluded"].values() for x in ok})
        return dict(k, excluded=okok, megjegyzes="Zavart kör, időveszteségből ne vonj le vezetési következtetést.")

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
            "virt_energia": me.get("ve") if (me.get("ve") or -1) >= 0 else "ebben az autóban nincs", "korulotted": szomszed, "utolso_korok": [self._kor_kivonat(k) for k in self.korok[-8 if reszletes else -4:]],
            "gumik_most": self._gumik(me),
            "motor_most": {"viz_C": me.get("water"), "olaj_C": me.get("oil"), "sebesseg_kmh": me.get("speed"), "fokozat": me.get("gear"),
                           "delta_a_legjobbhoz_s": me.get("delta")},
            "tanacs_id": getattr(self, "_tanacs_id", 0),
            "edzoi_mod": getattr(self, "_mode", "monitor"),
            "auto_rendszerek": me.get("systems") or {},
            "boxmuveletek": {k:v for k,v in ((getattr(getattr(self,"trainer",None),"summary",{}) or {}).get("service") or {}).items() if k in ("options","breakEven","litres","energy","warnings","game")},
            "box_szerviz_ideje_a_boxmenu_szerint_mp": st.get("pitEstimate") or "nincs friss adat",
            "gumikeszlet": st.get("tyreStock") or "nincs friss adat",
            "edzoi_meresek": self.trainer.details if getattr(self,"trainer",None) else {},
            "verseny_elorejelzes": self.trainer.summary.get("tactical") if getattr(self,"trainer",None) else {},
            "serules_ertekeles": getattr(self, "_veszely", {}),
            "futomu_es_aero": st.get("damageRest") or "nincs friss adat",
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
            h = self.knev.helyek(st["session"].get("track"), st.get("trackLen") or 0)
            if h:
                o["palya_egyenesei"] = [{"nev": n, "tol_m": a, "ig_m": b} for a, b, n in h["straights"]]
            ce = getattr(self, "coach_eredmeny", None)
            if ce:
                o["coach_utolso_kor"] = {"kor": ce["kor"], "ido": ce["ido"], "ref_ido": ce["ref_ido"], "ref": ce["ref"],
                                         "legtobb_veszteseg": [{"kanyar": e["kanyar"], "nev": e["nev"], "ido_kul": e["ido_kul"], "ok": e["ok_hu"]}
                                                               for e in sorted(ce["kanyarok"], key=lambda e: -e["ido_kul"])[:3]]}
            if getattr(self, "strat", None):
                o["strategia"] = self.strat
            if st["session"].get("name") == "VERSENY":
                o["ellenfelek_az_osztalyodban"] = self.ellenfel_adat(st, me_car)
            ez = self.archiv.erzesek(st["session"].get("track"), me.get("carName"), 8 if reszletes else 4)
            if ez:
                o["vezetoi_visszajelzesek"] = ez
        except Exception:
            pass
        if reszletes:
            o["korok_mind"] = [self._kor_kivonat(k) for k in self.korok[-40:]]
            # utolsó kör vs. legjobb kör, 50 méterenként (sebesség, gáz, fék)
            lt, bt = st.get("lapTrace") or [], st.get("bestTrace") or []
            o["kor_osszevetes_50m"] = self._osszevet(lt, bt, st.get("trackLen") or 1)
            o["mech"] = me.get("mech")
            o["setup"] = setup_kivonat(st.get("garageRest"))
            o["coach"] = self._coach_adat(st)
        trainer=getattr(self,"trainer",None)
        if trainer:
            o.update({key:trainer.summary.get(key) for key in ("brief","projection","weather","outlook")})
        if (me.get("identity") or {}).get("fixed"):
            o.pop("setup",None)
        if not reszletes:
            info=o["edzoi_meresek"] or {}
            o["edzoi_meresek"]={k:info[k] for k in ("trial","form","focus","patterns","drills","observations","historical","result","profile","lap","refLap","training","diagnosis") if k in info}
        o["elozo_jelzesek"]=[m.get("code") or m.get("kind") for m in self.uzenetek[-6:]]
        return boxfal.anonymise(o)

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
            if not self.api_kulcs():
                raise RuntimeError("AI kikapcsolva")
            if getattr(self,"library",None):
                self.library.count("ai")
            with urllib.request.urlopen(req, timeout=75) as r:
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

    def _rendszer(self, query=""):
        nyelv = SZOVEG[self.nyelv]
        kb = self.kb or "(A tudásbázis-fájl hiányzik: RaceDesk_adatok/tudasbazis.md)"
        if query:
            kb=boxfal.select_knowledge(kb,query)
        elif getattr(self,"_mode",None)=="race":
            kb=boxfal.select_knowledge(kb,"futam taktika energia fogyasztás verseny stratégia gumik kiállás forgalom")
        szabaly = (nyelv["radio_sys"] + f" Mindig {nyelv['lang_name']} nyelven válaszolj (language: {nyelv['lang_name']}). "
                   "Az E rész szerint adj legfeljebb egy gyakorlási feladatot. Versenyben azonnali taktikai információt adj. "
                   "Az edzoi_meresek historical jelzése korábbi menetet jelent. Ne kezeld aktuálisnak. "
                   "A telemetria és a helyi mérnök számításai az elsődlegesek. A szakirodalom alapján magyarázz, ne találj ki hiányzó mérést. "
                   "Az effects.corners abs és tc értéke a beavatkozás ideje másodpercben. Önmagában egyik sem bizonyít hibát. "
                   "A lock és spin becslés. Az n mért szakasz, nem feltétlen hivatalos kanyarszám. "
                   "A boxmuveletek becsléseit ne kezeld biztos időként. Ne írd felül az élő zászló- vagy boxutasításokat. "
                   "Csak a kapott adatokból dolgozz, soha ne találj ki számot. Ha valamihez nincs adat, mondd ki. "
                   "A szakasz (szabadedzés / időmérő / verseny) szerint viselkedj, ahogy a tudásbázis D) része leírja. "
                   "Formátum: köridőket mindig perc:másodperc.ezred alakban írj (pl. 1:28.625), soha ne másodpercben. "
                   "A rádióüzenetet felolvassák: a mértékegységet betűvel írd (39 fok, 12 százalék, 250 kilométer per óra), "
                   "a sorszámot is betűvel (első szektor, harmadik hely), és ne használj ° jelet, rövidítést vagy zárójelet. "
                   "Soha ne írj ki JSON-mezőneveket, kódot vagy aláhúzásos kulcsokat (pl. korok_mind); helyettük köznyelvi kifejezést használj. "
                   "Ha valamihez nincs adat, azt egyszer, röviden mondd ki, és ne találgass.")
        identity=((getattr(self,"utolso_allapot",None) or {}).get("me") or {}).get("identity") or {}
        szabaly+=" Ha van aktív training.block, tartsd meg ugyanazt a gyakorlatot és célt. A diagnosis csak hipotézis. Fix setup esetén ne javasolj állítást. A futam újratervezéséhez az outlook.pick az irányadó, csak ha reason=plan. Köridő-előnyt sose ígérj."
        szabaly+=" A helyi mérnöki terv (brief) és az összehasonlítható körök az irányadók. Ha a trial.choice wait vagy repeat, ne minősítsd jobbnak egyik setupot sem. Adj egy ellenőrizhető vezetési feladatot."
        if identity.get("fixed"):
            szabaly+=" Fix beállítás. Ne javasolj setupváltoztatást. A beállítási feladatokat helyettesítsd vezetési gyakorlatokkal."
        return ("TUDÁSBÁZIS (versenymérnöki kivonat):\n" + kb, szabaly)

    def _ai_ervenyes(self, adat):
        return (adat.get("tanacs_id", getattr(self, "_tanacs_id", 0)) == getattr(self, "_tanacs_id", 0)
                and not self._tiltott("engineer", ""))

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
                    if not self._ai_ervenyes(adat):
                        continue
                    uz = ("Aktuális adatok JSON-ban:\n" + json.dumps(adat, ensure_ascii=False) +
                          "\n\nAdj EGY rövid rádióüzenetet (legfeljebb 20 szó) a pilótának, ami ÚJ és hasznos "
                          "(stratégia, gumi, tempó, ellenfél, technika). Az 'elozo_jelzesek' tartalmát ne ismételd. "
                          "Ha nincs érdemi új mondanivaló, válaszolj pontosan ezzel: -")
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"), self._rendszer(), uz, 2000, folytatas=1)
                    v = v.strip().strip('"')
                    if v and v != "-" and len(v) > 2 and self._ai_ervenyes(adat):
                        self.mond(self._generated(v), "engineer")
                    self.llm_allapot = "ok"
                elif feladat == "definition":
                    name,term,lang,context = adat
                    reply = self.library.translation(name)
                    if not reply:
                        reply = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"),
                            ("Explain a sim racing term in one short sentence. No live data or driving instruction.",
                             "Language: "+lang),term,500).strip()
                        self.library.remember(name,reply)
                    if reply and lang==self.nyelv and self._ai_ervenyes({"tanacs_id":context}):
                        self.mond(self._generated(reply),"engineer",azonnal=True)
                elif feladat == "forditas":
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"),
                                  ("A versenyirányítás (Race Control) üzeneteit a versenymérnök mondja el a pilótának.",
                                   "Versenymérnök vagy. Egy mondatban, magyarul, rádióstílusban mondd el a pilótának."),
                                  "A versenyirányítás ezt az üzenetet küldte (a játék angol szövege). Mondd el a pilótának magyarul, "
                                  "legfeljebb egy-két rövid mondatban, a mértékegységet és a sorszámot betűvel. Csak a mondatot írd:\n" + str(adat),
                                  1000, folytatas=1).strip().strip('"')
                    if v and v!="-":
                        self.library.remember("rc:"+str(adat),v)
                    message = Ketnyelvu(v if self.nyelv=="hu" and v else str(adat),v or str(adat),str(adat))
                    message.source = "ai"
                    self.mond(message,"rc","g:"+str(adat).lower(),20,rc=str(adat))
                    self.llm_allapot = "ok"
                elif feladat == "kerdes":
                    st = getattr(self, "utolso_allapot", None)
                    me_car = next((c for c in st["cars"] if c.get("me")), None) if st and st.get("cars") else None
                    adatok = self._osszefoglalo(st, me_car, reszletes=False) if me_car else {"elo": "most nincs élő adat (nem fut a játék vagy nincs autó a pályán)"}
                    adatok = dict(adatok, masik_palyak_archivumbol=self._archiv_kereses(str(adat), st))
                    e = erzes_mod.felismer(adat)
                    erzes_uz = ""
                    if e:
                        adatok["felismert_erzes"] = erzes_mod.leiras(e, "hu")
                        adatok["szabalytar_iranyok"] = erzes_mod.tanacs(e)
                        if st:
                            adatok["setup"] = setup_kivonat(st.get("garageRest"))
                            adatok["gumik"] = self._gumik(st.get("me") or {})
                        erzes_uz = ("A pilóta az autó viselkedéséről beszél ('felismert_erzes'). Először az edzoi_meresek alapján vizsgáld az ívet, féket, gázt, kormányzást, ABS-t és TC-t. A mért eltérést ne tekintsd bizonyított oknak. Ha van adat, nevezz meg egy kanyart, fázist és vezetési próbát. Csak ha a mérések indokolják és a setup állítható, adj egy beállítási javaslatot "
                                    "lépéssel (pl. első stabilizátor eggyel puhábbra), a 'setup' jelenlegi értékeiből, a gumihőkből, a "
                                    "'szabalytar_iranyok' irányaiból és a 'vezetoi_visszajelzesek' korábbi bejegyzéseiből (ha egy irány "
                                    "korábban nem segített, ne azt ismételd). Egyszerre egy változtatást javasolj, hogy mérhető legyen. ")
                    uz = ("A pilóta most ezt mondta / írta neked a rádión: «" + str(adat) + "»\n\n"
                          "Aktuális adatok JSON-ban:\n" + json.dumps(boxfal.anonymise(adatok), ensure_ascii=False) +
                          "\n\n" + erzes_uz + "Válaszolj neki versenymérnökként, rádióstílusban, legfeljebb 3 rövid mondatban, "
                          "konkrétan és a fenti adatok alapján. Ha kérdés, arra felelj; ha kérés (pl. figyeld X-et), nyugtázd röviden. "
                          "Ne köszönj, ne ismételd meg a kérdést, ne használj felsorolást. "
                          "Ha korábbi alkalmakra, akkori időjárásra vagy beállításra kérdez, az 'archivum_ezen_a_palyan' "
                          "(és ha van, a 'masik_palyak_archivumbol') adataiból felelj, dátummal.")
                    # a gondolkodás is a keretből fogy: bőven hagyunk helyet, és ha mégis elfogy, egyszer folytatja
                    v = self._api(self.beall.get("mernok_modell_radio", "claude-haiku-5-5"), self._rendszer(str(adat)), uz, 2000, folytatas=1)
                    v = v.strip().strip('"')
                    if not v or (len(v) < 15 and v.endswith("…")):
                        raise RuntimeError("csonka válasz")      # „A…” helyett inkább szóljon, hogy próbáld újra
                    if v and self._ai_ervenyes(adatok):
                        self.mond(self._generated(v), "engineer", azonnal=True)
                    self.llm_allapot = "ok"
                elif feladat == "debrief":
                    visit=None
                    if isinstance(adat,tuple):
                        adat,garage,visit=adat
                        if garage is not self.garage or not garage.inside or garage.report is not visit:
                            self.kiertekeles.update(busy=False,err="")
                            continue
                    if not self.elozo:
                        raise RuntimeError("nincs adat")
                    st = getattr(self, "utolso_allapot", None)
                    me_car = next((c for c in st["cars"] if c.get("me")), None) if st else None
                    if not st or not me_car:
                        raise RuntimeError("nincs adat")
                    summary=self._osszefoglalo(st, me_car, reszletes=True)
                    summary["auto_tipus"]=st["me"].get("identity")
                    summary["kanyarfazisok"]=(getattr(getattr(self,"trainer",None),"details",{}) or {}).get("patterns",[])
                    if visit:
                        summary["lezart_etap_masodpercben"]=visit
                    uz = ("Részletes kiértékelést kérek (" + str(adat) + "). Adatok JSON-ban:\n" +
                          json.dumps(boxfal.anonymise(summary), ensure_ascii=False) +
                          "\n\nFelépítés: 1) Összegzés 2) A 3 legnagyobb időveszteség helye (méter a körben) okkal és konkrét "
                          "technikai tanáccsal, a 'kor_osszevetes_50m' alapján [d, seb_most, seb_legjobb, gaz_most, gaz_legjobb, fek_most, fek_legjobb] "
                          "2b) A legfeljebb három mért kanyarszakasz (observations) és az ismétlődő eltérések (drills). "
                          "A fázisokat bejárat, közép, kijárat sorrendben kapod. A changes értékei sebesség km/h-ban, fék és gáz százalékpontban. "
                          "Az AI-ív támpont. Az egyes kanyarok eltérő referenciakörének veszteségeit ne add össze. "
                          "3) Gumik, fékek, hőmérsékletek. 4) A pilóta visszajelzése és a mért ív, kormány, pedálok, ABS, TC alapján egy vezetési próba. "
                          "A beállításokat kizárólag az edzoi_meresek.trial alapján hasonlítsd össze. Várakozás vagy bizonytalan eredmény esetén "
                          "ne javasolj állítást. Ha hiányzik a trial, ne állítsd, hogy korábbi változtatás segített vagy rontott. "
                          "5) A baseline adataiból értékeld a hasonló edzések tempóját és következetességét, ha van elég adat. "
                          "6) Terv a következő futásra. Tömören, pontokba szedve, legfeljebb kb. 350 szóban, a végén egy rövid lezáró mondattal. "
                          "A setup-javaslatoknál a 'setup' részben kapott jelenlegi értékekből indulj ki. "
                          "A vezetési feladatot és a bizonytalanságot mindig a tiszta körök alapján fogalmazd meg.")
                    if (summary["auto_tipus"] or {}).get("fixed"):
                        uz=uz.split("\n\nFelépítés:")[0]+"\nFix setup. Csak mért adatokból foglald össze a tempót, a gumikat, fékeket és a következő vezetési gyakorlatot. A sérült és zavart köröket különítsd el. A TC önmagában nem bizonyít túlkormányzottságot. Legfeljebb 180 szó."
                    if st.get("game")=="lmu" and st["session"].get("name")=="VERSENY":
                        uz+="\nAz élő sorrend ideiglenes. A végeredményt és helyezést hagyd ki a szövegből, külön az LMU eredményfájljából jelenik meg."
                    v = self._api(self.beall.get("mernok_modell_elemzes", "claude-sonnet-5-5"), self._rendszer(), uz, 3000)
                    if not v.strip():
                        raise RuntimeError("Üres kiértékelés")
                    if visit is not None and (garage is not self.garage or garage.report is not visit):
                        self.kiertekeles.update(busy=False)
                    else:
                        self.kiertekeles.update({"text": v, "t": time.time(), "busy": False, "err": ""})
                    self.naplo.kiertekeles(v, getattr(self, "_kiert_cel", None))
                    self.llm_allapot = "ok"
            except urllib.error.HTTPError as e:
                try:
                    hiba = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
                except Exception:
                    hiba = ""
                self.llm_allapot = f"HTTP {e.code} {hiba}"[:160]
                if feladat == "forditas":            # AI nélkül is halld: az eredeti szöveggel
                    self.mond(self.T("game_msg", t=str(adat)), "rc", "g:"+str(adat).lower(), 20, rc=str(adat))
                if feladat in ("kerdes","definition"):
                    self.mond(self.T("pilot_err"), "engineer", azonnal=True)
                if feladat == "debrief":
                    self.kiertekeles.update({"busy": False, "err": self.llm_allapot})
            except Exception as e:
                self.llm_allapot = f"hiba: {e}"[:160]
                if feladat == "forditas":            # AI nélkül is halld: az eredeti szöveggel
                    self.mond(self.T("game_msg", t=str(adat)), "rc", "g:"+str(adat).lower(), 20, rc=str(adat))
                if feladat in ("kerdes","definition"):
                    self.mond(self.T("pilot_err"), "engineer", azonnal=True)
                if feladat == "debrief":
                    self.kiertekeles.update({"busy": False, "err": self.llm_allapot})
