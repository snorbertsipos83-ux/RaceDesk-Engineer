# -*- coding: utf-8 -*-
"""
RACEDESK ENGINEER – PC-s program a Le Mans Ultimate-hez
==========================================================

A játék adatait ugyanonnan olvassa, mint az LMU Adatolvasó 1.0:
  * rF2 Shared Memory plugin (telemetria + futamállás),
  * az LMU helyi REST API-ja (virtuális energia, ha elérhető).

A képernyő csak ezen a gépen érhető el:
  * http://127.0.0.1:8765/      – a Pit Wall képernyő (böngészőből is megnyitható)
  * ws://127.0.0.1:8765/ws      – élő adatfolyam a képernyőnek
  * http://127.0.0.1:8765/ping  – ebből látszik, hogy fut-e már a program

Indítás:  RaceDesk-Engineer.exe            (vagy: python pitwall.py)
          RaceDesk-Engineer.exe --demo     – kitalált adatokkal, játék nélkül (kipróbáláshoz)
Csak olvas, a játékba semmit nem ír.
"""
import argparse
import base64
import ctypes
import hashlib
import json
import math
import os
import re
import socket
import struct
import sys
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# A portable preview must never run with the installed driver's settings.
if __name__ == "__main__" and os.path.isfile(os.path.join(os.path.dirname(__file__), "..", "preview.flag")):
    area="Demoadat" if "--demo" in sys.argv else "Tesztadat"
    expected=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","..",area,"RaceDesk-Engineer"))
    if (os.environ.get("RACEDESK_PREVIEW")!="1" or
            os.path.normcase(os.environ.get("RACEDESK_ADAT",""))!=os.path.normcase(expected)):
        raise SystemExit("Indítsd a Demo.cmd vagy az LMU.cmd fájllal.")

from kormany_radio import KormanyRadio
import edzo
import atlasz
import lmu_live
import boxadat
import jatekterkep
import palyanevek
import race_signal
from rf2_structs import rF2Extended, rF2MappedBufferVersionBlock, rF2Scoring, rF2Telemetry
from mernok import Mernok, SZOVEG as MERNOK_SZOVEG
from hang import Hang
from muhold import Muhold
from jatekok import JATEKOK, JatekValaszto
from frissites import Frissito
import lmu_telemetria

import boxfal
VERZIO = "4.0.28"
ALAP_PORT = 8765
REST_ALAP = "http://127.0.0.1:6397"

# ---------------------------------------------------------------------------
# Fájlhelyek (PyInstaller-rel csomagolva is működjön)
# ---------------------------------------------------------------------------
def eroforras(ut):
    # a telepített változatban a program (és a web mappa) az app mappában van, a forrásfájlok mellett;
    # az egyfájlos exe-ben a csomag belsejében (_MEIPASS)
    sajat = os.path.join(os.path.dirname(os.path.abspath(__file__)), ut)
    if os.path.exists(sajat):
        return sajat
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), ut)


def adatmappa():
    if os.environ.get("RACEDESK_ADAT"):          # telepített változat: %APPDATA%\RaceDesk-Engineer
        m = os.environ["RACEDESK_ADAT"]
        os.makedirs(m, exist_ok=True)
        return m
    alap = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    m = os.path.join(alap, "RaceDesk_adatok")
    os.makedirs(m, exist_ok=True)
    return m


def gyari_adatok(cel=None):
    """A telepítővel érkező gyári adatok (gyari/) bemásolása az adatmappába – soha nem írja felül a sajátodat.
    Pályarajzok és műholdas illesztések: ha nincs meg; tudásbázis: ha nincs; kanyarnevek: a hiányzó pályák hozzáadása."""
    cel = cel or adatmappa()
    forras = eroforras("gyari")
    if not os.path.isdir(forras):
        return
    import shutil
    def masol(a, b):
        tmp = b + ".tmp"
        shutil.copyfile(a, tmp)
        os.replace(tmp, b)
    try:
        pm = os.path.join(forras, "palyak")
        for f in (os.listdir(pm) if os.path.isdir(pm) else []):
            b = os.path.join(cel, f)
            if f.endswith(".json") and not os.path.exists(b):
                masol(os.path.join(pm, f), b)
                if "__gyari" in f:
                    os.utime(b, (946684800, 946684800))   # régi dátum: a saját rajzod mindig előbbre kerül
        a, b = os.path.join(forras, "tudasbazis.md"), os.path.join(cel, "tudasbazis.md")
        if os.path.isfile(a) and not (os.path.isfile(b) and os.path.getsize(b) > 0):
            masol(a, b)
        a, b = os.path.join(forras, "kanyarnevek.json"), os.path.join(cel, "kanyarnevek.json")
        if os.path.isfile(a):
            with open(a, encoding="utf-8") as fh:
                gyari = json.load(fh)
            try:
                with open(b, encoding="utf-8") as fh:
                    sajat = json.load(fh)
            except (OSError, ValueError):
                sajat = {}
            if isinstance(gyari, dict) and isinstance(sajat, dict) and any(k not in sajat for k in gyari):
                for k, v in gyari.items():
                    sajat.setdefault(k, v)
                with open(b + ".tmp", "w", encoding="utf-8") as fh:
                    json.dump(sajat, fh, ensure_ascii=False, indent=2)
                os.replace(b + ".tmp", b)
    except Exception as e:
        print("gyári adatok:", e)


_API_FIELDS=("anthropic_api_kulcs","elevenlabs_api_kulcs")

def _dpapi(raw, encrypt):
    class Blob(ctypes.Structure):
        _fields_=[("size",ctypes.c_uint32),("data",ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buf))
    dst=Blob()
    fn=ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError("Windows credential storage unavailable")
    try:
        return ctypes.string_at(dst.data,dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))

def _stored_settings(settings):
    safe=dict(settings)
    for k in _API_FIELDS:
        if safe.get(k):
            if os.name!="nt":
                raise OSError("Windows required for storing API keys")
            safe[k]="dpapi:"+base64.b64encode(_dpapi(safe[k].encode(),True)).decode()
    return safe

def _read_keys(settings):
    for k in _API_FIELDS:
        value=settings.get(k,"")
        if isinstance(value,str) and value.startswith("dpapi:"):
            settings[k]=_dpapi(base64.b64decode(value[6:],validate=True),False).decode()

def beallitasok():
    ut = os.path.join(adatmappa(), "beallitasok.json")
    alap = {"port": ALAP_PORT, "boxveszteseg_mp": 32, "frissites_hz": 10, "mintavetel_hz": 30, "nyelv": "hu",
            "anthropic_api_kulcs": "", "mernok_hang": True, "mernok_modell_radio": "claude-haiku-5-5",
            "mernok_modell_elemzes": "claude-sonnet-5-5", "szektor_zaszlo_sorrend": "rf2"}
    jo = hibas = zarolt = None
    for _ in range(10):
        try:
            with open(ut, encoding="utf-8-sig") as f:          # a Jegyzettömb BOM-ja sem hiba
                jo = json.load(f)
            if not isinstance(jo, dict):
                raise ValueError("nem objektum")
            break
        except FileNotFoundError:
            break
        except ValueError:                                   # sérült fájl: félretesszük, soha nem írjuk felül
            jo, hibas = None, True
            break
        except OSError:                                      # pillanatnyi zárolás (vírusirtó, mentés)
            hibas = zarolt = True
            time.sleep(.2)
    if jo is None and hibas:
        import shutil
        try:
            shutil.copyfile(ut, ut[:-5] + time.strftime(".serult-%Y%m%d-%H%M%S.json"))
        except OSError:
            pass
        try:
            with open(ut + ".bak", encoding="utf-8") as f:
                jo = json.load(f)
            print("  A beállításfájl sérült: a legutóbbi jó mentést használom.")
        except (OSError, ValueError):
            print("  A beállításfájl sérült, és nincs korábbi mentés: alapbeállításokkal indulok.")
    if isinstance(jo,dict):
        _read_keys(jo)
    alap.update(jo if isinstance(jo, dict) else {})
    for kulcs, also, felso, ertek in (("port", 1, 65535, ALAP_PORT), ("frissites_hz", 1, 30, 10), ("mintavetel_hz", 5, 60, 30)):
        v = alap.get(kulcs)
        if type(v) not in (int, float) or not also <= v <= felso:
            alap[kulcs] = ertek
    if (jo is not None or not zarolt) and beallitas_ment(alap):
        try:
            with open(ut + ".bak.tmp", "w", encoding="utf-8") as f:
                json.dump(_stored_settings(alap), f, indent=2, ensure_ascii=False)
            os.replace(ut + ".bak.tmp", ut + ".bak")
        except OSError:
            pass
    return alap


def preview_ai(beall,demo):
    """Only the live preview launcher opts in. Secrets never enter serializable settings."""
    beall.update(radio_offline=True,elevenlabs_api_kulcs="",anthropic_api_kulcs="")
    os.environ.pop("ELEVENLABS_API_KEY",None)
    os.environ.pop("ANTHROPIC_API_KEY",None)
    root=os.environ.pop("RACEDESK_LIVE_PROFILE","")
    if demo or not root:
        return "",""
    try:
        with open(os.path.join(root,"beallitasok.json"),encoding="utf-8-sig") as file:
            profile=json.load(file)
            _read_keys(profile)
        with open(os.path.join(adatmappa(),"tudasbazis.md"),encoding="utf8") as file:
            if not file.read().strip():
                return "",""
        keys=[profile.get(k,"") for k in ("anthropic_api_kulcs","elevenlabs_api_kulcs","elevenlabs_hang")]
        if not all(isinstance(k,str) and k.strip() for k in keys):
            return "",""
        for k in ("mernok_modell_radio","mernok_modell_elemzes","elevenlabs_modell","elevenlabs_hang"):
            if isinstance(profile.get(k),str) and profile[k].strip():
                beall[k]=profile[k].strip()
        beall.update(radio_offline=False,elevenlabs=True,mernok_hang=True)
        return keys[0].strip(),keys[1].strip()
    except (OSError,ValueError,AttributeError):
        return "",""


_save_lock=threading.RLock()

def beallitas_ment(beall):
    with _save_lock:
        path=os.path.join(adatmappa(),"beallitasok.json")
        try:
            with open(path+".tmp","w",encoding="utf-8") as f:
                json.dump(_stored_settings(beall),f,indent=2,ensure_ascii=False)
            os.replace(path+".tmp",path)
            return True
        except OSError:
            try:
                os.unlink(path+".tmp")
            except OSError:
                pass
            return False


# ---------------------------------------------------------------------------
# Megosztott memória (Windows) – az LMU Adatolvasó MegosztottMemoria osztálya alapján
# ---------------------------------------------------------------------------
VB = ctypes.sizeof(rF2MappedBufferVersionBlock)
PUFFEREK = {"telemetria": ("$rFactor2SMMP_Telemetry$", rF2Telemetry),
            "allas": ("$rFactor2SMMP_Scoring$", rF2Scoring)}
# nem kötelező: a játék saját üzenetei (büntetés, szembeforgalom, boxutca…) – ha a plugin nem adja, nélküle is megy
PUFFEREK_OPC = {"kiegeszito": ("$rFactor2SMMP_Extended$", rF2Extended)}




def serules_pillanat(dmg):
    """A megosztott memória sérülésjelzései a sérülésnaplóhoz (None, ha még nincs adat)."""
    if not dmg:
        return None
    return {"zonak": list(dmg.get("dent") or []), "alkatresz_levalt": bool(dmg.get("detached")),
            "kerek_levalt": [bool(k.get("detached")) for k in dmg.get("wheels") or []],
            "kerek_defekt": [bool(k.get("flat")) for k in dmg.get("wheels") or []]}


def kor_tomorit(kor):
    minta = kor.get("minta")
    if minta:
        kor["csomag"] = zlib.compress(json.dumps(minta, separators=(",", ":")).encode(), 1)
        kor.pop("minta", None)


def kor_minta(kor):
    return kor.get("minta") or (json.loads(zlib.decompress(kor["csomag"])) if kor.get("csomag") else None)


class MegosztottMemoria:
    FILE_MAP_READ = 0x0004

    def __init__(self):
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.Open = k32.OpenFileMappingW
        self.Open.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
        self.Open.restype = ctypes.c_void_p
        self.Map = k32.MapViewOfFile
        self.Map.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        self.Map.restype = ctypes.c_void_p
        self.nezetek = {}
        self.rejects = 0
        self.Close = k32.CloseHandle
        self.Close.argtypes=[ctypes.c_void_p]
        self.Unmap=k32.UnmapViewOfFile
        self.Unmap.argtypes=[ctypes.c_void_p]

    def leall(self):
        for addr,_ in self.nezetek.values():
            self.Unmap(addr)
        self.nezetek.clear()
        self._score_version = None
        self._score_live = False
        if getattr(self,"lmu_cim",None):
            self.Unmap(self.lmu_cim)
            self.lmu_cim=None

    def csatlakozas(self):
        for nev, (fajl, tipus) in list(PUFFEREK.items()) + list(PUFFEREK_OPC.items()):
            if nev in self.nezetek:
                continue
            h = self.Open(self.FILE_MAP_READ, False, fajl)
            if not h:
                continue
            cim = self.Map(h, self.FILE_MAP_READ, 0, 0, VB + ctypes.sizeof(tipus))
            self.Close(h)
            if cim:
                self.nezetek[nev] = (cim, tipus)
        if not all(n in self.nezetek for n in PUFFEREK):
            if self.nezetek:
                self.leall()
            return False
        # A megnyitott nézet a játék kilépése után is életben tarthatja az
        # előző futam adatait. A befejezett írásokat figyeljük, nem a köridőt.
        addr = self.nezetek["allas"][0]
        version = rF2MappedBufferVersionBlock.from_address(addr).mVersionUpdateEnd
        now = time.monotonic()
        previous = getattr(self, "_score_version", None)
        if previous is None or version != previous:
            self._score_version = version
            self._score_time = now
            self._score_live = previous is not None
        elif now - self._score_time >= 8:
            self.leall()
            return False
        return self._score_live

    def varakozas(self):
        if self.nezetek:
            return "Várakozás az LMU friss időmérési adataira…"
        return "Nincs friss LMU-adat. A játék és az rF2 Shared Memory plugin ellenőrzése folyamatban."

    # Az LMU saját megosztott memóriája ("LMU_Data", plugin nélkül): ebben van a játék eseménynaplója
    # (results stream: büntetések, incidensek…). Eltolások a játék SharedMemoryInterface.hpp-jából (V1.5).
    LMU_MERET, LMU_STREAM_HOSSZ, LMU_STREAM = 324824, 2184, 62928

    def lmu_stream(self):
        if not self.lmu_stream_kesz():
            return None
        n = ctypes.c_uint64.from_address(self.lmu_cim + self.LMU_STREAM_HOSSZ).value
        if not 0 < n <= 65536:
            return ""
        raw=ctypes.string_at(self.lmu_cim+self.LMU_STREAM,n)
        if n!=ctypes.c_uint64.from_address(self.lmu_cim+self.LMU_STREAM_HOSSZ).value or raw!=ctypes.string_at(self.lmu_cim+self.LMU_STREAM,n):
            return None
        return raw.split(b"\x00",1)[0].decode("utf-8","replace")

    # az LMU saját telemetriája (LMU_Data): a játékos virtuális energiája, gázelvétel-jelzője, akkumulátora, időkülönbségek
    LMU_TELE_JATEKOS, LMU_TELE_VAN, LMU_TELE_INFO, LMU_TELE_MERET = 128465, 128466, 128468, 1888
    LMU_T_VE, LMU_T_LC, LMU_T_SOC, LMU_T_ELOTTE, LMU_T_MOGOTTE = 776, 766, 772, 780, 784

    def lmu_jatekos(self):
        if not self.lmu_stream_kesz():
            return None
        c = self.lmu_cim
        for _ in range(3):
            header=ctypes.string_at(c+self.LMU_TELE_JATEKOS,2)
            i,active=header
            if active!=1 or i>=104:
                return None
            b=c+self.LMU_TELE_INFO+i*self.LMU_TELE_MERET
            raw=ctypes.string_at(b,796)
            if raw==ctypes.string_at(b,796) and header==ctypes.string_at(c+self.LMU_TELE_JATEKOS,2):
                return lmu_live.player(raw)
        self.rejects+=1
        return None

    def lmu_stream_kesz(self):
        if not getattr(self, "lmu_cim", None):
            h = self.Open(self.FILE_MAP_READ, False, "LMU_Data")
            if not h:
                return False
            self.lmu_cim = self.Map(h, self.FILE_MAP_READ, 0, 0, self.LMU_MERET)
            self.Close(h)
        return bool(self.lmu_cim)

    def olvas(self, nev):
        if nev not in self.nezetek:
            return None
        cim, tipus = self.nezetek[nev]
        vb = rF2MappedBufferVersionBlock.from_address(cim)
        meret = ctypes.sizeof(tipus)
        adat = None
        for _ in range(5):
            eleje = vb.mVersionUpdateBegin
            if eleje != vb.mVersionUpdateEnd:
                time.sleep(0.0005)
                continue
            adat = tipus.from_buffer_copy(ctypes.string_at(cim + VB, meret))
            if vb.mVersionUpdateBegin == eleje and vb.mVersionUpdateEnd == eleje:
                return adat
        self.rejects+=1
        return None


# ---------------------------------------------------------------------------
# Demó / teszt "memória": ugyanazokat a szerkezeteket tölti ki, mint a játék,
# így a teljes feldolgozás kipróbálható játék nélkül is.
# ---------------------------------------------------------------------------
class DemoMemoria:
    NEVEK = ["A. Kovács", "M. Lindqvist", "J. Moreau", "T. Novak", "R. Bianchi", "K. Tanaka", "L. Varga",
             "S. Hoffmann", "D. Costa", "P. Nagy", "E. Larsen", "F. Duarte", "G. Weber", "H. Szabó",
             "N. Sipos", "Sébastien Baud", "V. Ivanov", "O. Berg", "B. Horváth", "I. Rossi"]
    SZAMOK = [7, 8, 50, 51, 6, 93, 22, 28, 183, 37, 10, 92, 27, 46, 63, 60, 77, 88, 33, 85]
    OSZT = ["Hyper"] * 6 + ["LMP2"] * 5 + ["LMGT3"] * 9
    TEMPO = {"Hyper": 0.86, "LMP2": 0.91, "LMGT3": 1.0}

    def __init__(self, gyorsitas=1.0):
        self.t0 = time.time()
        self.gy = gyorsitas
        self.R = 1150.0                      # pálya "sugara"
        self.HOSSZ = self._hossz()
        self.ALAPKOR = 123.0                 # GT3 köridő (s)
        self.uzemanyag = 62.0

    def csatlakozas(self):
        return True

    def _pont(self, f):                      # f: 0..1 a körön -> (x, z)
        t = f * 2 * math.pi
        r = self.R * (1 + 0.22 * math.cos(3 * t) + 0.08 * math.sin(5 * t))
        return r * math.cos(t), r * 0.62 * math.sin(t)

    def _hossz(self):
        h, p = 0.0, self._pont(0)
        for i in range(1, 2001):
            q = self._pont(i / 2000)
            h += math.dist(p, q)
            p = q
        return h

    def _seb(self, f):                       # sebesség-profil (km/h) a kör mentén
        v = 265.0
        for c, m in ((0.10, 95), (0.30, 140), (0.47, 105), (0.55, 130), (0.66, 92), (0.86, 160)):
            d = min(abs(f - c), 1 - abs(f - c))
            v = min(v, m + d * 2400)
        return v

    def olvas(self, nev):
        if nev == "kiegeszito":
            return getattr(self, "kiegeszito", None)     # tesztből beállítható
        T = (time.time() - self.t0) * self.gy + 1200
        if nev == "allas":
            sc = rF2Scoring()
            si = sc.mScoringInfo
            si.mTrackName = b"Demo-ring"
            si.mSession = 10
            si.mCurrentET = T
            si.mEndET = 6 * 3600
            si.mLapDist = self.HOSSZ
            si.mNumVehicles = 20
            si.mGamePhase = 5
            si.mAmbientTemp = 21.0 + math.sin(T / 1800) * 1.5
            si.mTrackTemp = 34.0 + math.sin(T / 1500) * 3
            si.mDarkCloud = 0.35 + 0.25 * math.sin(T / 900)
            si.mRaining = max(0.0, math.sin(T / 700) * 0.4 - 0.1)
            si.mAvgPathWetness = si.mRaining * 0.6
            si.mMinPathWetness = si.mAvgPathWetness * 0.5
            si.mMaxPathWetness = min(1.0, si.mAvgPathWetness * 1.6)
            si.mWind.x, si.mWind.z = 2.1, 3.4
            autok = []
            for i in range(20):
                kor = self.ALAPKOR * self.TEMPO[self.OSZT[i]] * (1 + (i % 6) * 0.0035)
                ossz = (T / kor) - i * 0.018 - (0.08 if self.OSZT[i] == "LMGT3" else 0.04 if self.OSZT[i] == "LMP2" else 0)
                autok.append((ossz, i, kor))
            sorrend = sorted(autok, reverse=True)
            vezeto = sorrend[0][0]
            for hely, (ossz, i, kor) in enumerate(sorrend, 1):
                v = sc.mVehicles[i]
                f = ossz % 1.0
                korok = int(ossz)
                v.mID = i
                v.mDriverName = self.NEVEK[i].encode("utf-8")  # az LMU is UTF-8-at ad
                v.mVehicleName = f"#{self.SZAMOK[i]} Demo {self.OSZT[i]}".encode()
                v.mVehicleClass = self.OSZT[i].encode()
                v.mTotalLaps = korok
                v.mLapDist = f * self.HOSSZ
                v.mPlace = hely
                v.mIsPlayer = (i == 14)
                v.mInPits = (i == 9 and f < 0.04)
                v.mNumPitstops = int(T // 2400)
                v.mSector = 1 if f < 0.33 else (2 if f < 0.68 else 0)
                jit = lambda n: kor * (1 + math.sin(n * 12.99 + i * 78.2) * 0.004)
                if korok > 0:
                    v.mLastLapTime = jit(korok)
                    v.mBestLapTime = min(jit(n) for n in range(max(1, korok - 12), korok + 1))
                    v.mLastSector1 = v.mLastLapTime * 0.33
                    v.mLastSector2 = v.mLastLapTime * 0.68
                    v.mBestSector1 = v.mBestLapTime * 0.33
                    v.mBestSector2 = v.mBestLapTime * 0.68
                if f > 0.33:
                    v.mCurSector1 = jit(korok + 1) * 0.33
                if f > 0.68:
                    v.mCurSector2 = jit(korok + 1) * 0.68
                hatr = vezeto - ossz
                v.mLapsBehindLeader = int(hatr)
                v.mTimeBehindLeader = hatr * kor
                if hely > 1:
                    elotte = sorrend[hely - 2][0]
                    v.mTimeBehindNext = (elotte - ossz) * kor
                x, z = self._pont(f)
                v.mPos.x, v.mPos.z = x, z
            return sc
        if nev == "telemetria":
            tel = rF2Telemetry()
            tel.mNumVehicles = 1
            v = tel.mVehicles[0]
            kor = self.ALAPKOR * (1 + 2 * 0.0035)
            ossz = (T / kor) - 14 * 0.018 - 0.08
            f = ossz % 1.0
            v.mID = 14
            v.mLapNumber = int(ossz)
            v.mElapsedTime = T
            v.mLapStartET = T - f * kor
            sp = self._seb(f) * (1 + math.sin(ossz * 2 * math.pi * 7) * 0.01)
            elore = self._seb((f + 0.004) % 1)
            v.mLocalVel.z = -sp / 3.6
            v.mGear = max(1, min(6, 2 + int((sp - 60) // 45)))
            v.mEngineRPM = 4800 + ((sp - 60) % 45) * 75
            v.mEngineMaxRPM = 8400
            v.mEngineWaterTemp = 88
            v.mEngineOilTemp = 104
            v.mFuel = max(0.0, self.uzemanyag - (T - 1200) / kor * 3.42)
            v.mFuelCapacity = 100
            gyorsul = elore - sp
            v.mUnfilteredThrottle = 1.0 if gyorsul >= -1 else 0.0
            v.mUnfilteredBrake = min(1.0, -gyorsul / 25) if gyorsul < -1 else 0.0
            x1, z1 = self._pont(f)
            x2, z2 = self._pont((f + 0.003) % 1)
            x0, z0 = self._pont((f - 0.003) % 1)
            a1 = math.atan2(z1 - z0, x1 - x0)
            a2 = math.atan2(z2 - z1, x2 - x1)
            d = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
            v.mUnfilteredSteering = max(-1, min(1, d * 12))
            v.mPos.x, v.mPos.z = x1, z1
            v.mVehicleName = b"#63 Demo LMGT3"
            v.mFrontTireCompoundName = b"Medium"
            v.mRearTireCompoundName = b"Medium"
            for k in range(4):
                w = v.mWheels[k]
                for j in range(3):
                    w.mTemperature[j] = 273.15 + 85 + k * 2 + j * 2 + math.sin(T * 0.3 + j) * 3
                w.mWear = 0.84 - k * 0.02
                w.mPressure = 178 + k * 0.4
                w.mBrakeTemp = 520 - k * 40
                w.mTireCarcassTemperature = 273.15 + 78 + k * 1.5
                w.mCamber = math.radians(-3.1 if k < 2 else -2.2)
                w.mToe = math.radians(-0.12 if k < 2 else 0.18)
                w.mRideHeight = 0.052 if k < 2 else 0.071
                w.mTireLoad = 3800 + k * 150
                w.mGripFract = 0.04
            v.mRearBrakeBias = 0.452
            v.mFrontRideHeight, v.mRearRideHeight = 0.052, 0.071
            v.mFrontDownforce, v.mRearDownforce, v.mDrag = 4200, 5900, 2100
            v.mMaxGears = 6
            return tel
        return None


# ---------------------------------------------------------------------------
# Feldolgozás: nyers adat -> a Pit Wall képernyő formátuma
# ---------------------------------------------------------------------------
def szoveg(b):
    nyers = bytes(b).split(b"\0", 1)[0]
    try:
        return nyers.decode("utf-8").strip()      # az LMU UTF-8-at ad (pl. Sébastien)
    except UnicodeDecodeError:
        return nyers.decode("cp1252", errors="replace").strip()


def osztaly(nev):
    n = nev.lower()
    if "hyper" in n:
        return "HY"
    if "lmp2" in n:
        return "P2"
    if "lmp3" in n:
        return "P3"
    if "gte" in n:
        return "GTE"
    if "gt3" in n:
        return "GT3"
    return nev[:6] or "?"


def futam_nev(s):
    if s == 0:
        return "TESZTNAP"
    if 1 <= s <= 4:
        return "SZABADEDZÉS"
    if 5 <= s <= 8:
        return "IDŐMÉRŐ"
    if s == 9:
        return "BEMELEGÍTÉS"
    return "VERSENY"


def sajat_szektor_sarga(si, jv):
    """Sárga van-e ott, ahol most vagy – ahogy a játék mutatja: a játék autónkénti jelzése, vagy a saját szektorod
    jelzője. A Le Mans Ultimate-ben a jelzők sorrendje egyenes ([0] = 1. szektor), a te szektorod (mSector) viszont
    0 = 3. szektor, 1 = 1., 2 = 2."""
    if jv is None:
        return False
    if getattr(jv, "mIndividualPhase", 0) == 10:
        return True
    sz = {1: 1, 2: 2, 0: 3}.get(int(jv.mSector), 0)
    return bool(sz) and si.mSectorFlag[sz - 1] == 1


def zaszlo(si, sajat_sarga=False):
    """A fejléc zászlója: helyi sárga akkor, ha ott, ahol vagy, sárga van (sajat_szektor_sarga) – a más szektorok
    jelzője nem számít."""
    if si.mGamePhase == 7:
        return "RED"
    if si.mGamePhase == 8:
        return "CHK"
    if si.mGamePhase == 6:
        return "FCY"
    if sajat_sarga:
        return "YELLOW"
    if si.mGamePhase == 5:
        return "GREEN"
    return "NONE"


def boxveszteseg_ertek(beall, palya):
    """A pályán mért boxveszteség, ha hihető (8–60 mp; a 4.8–5.1 a boxban állást is beleszámolta, az ilyen régi
    mérés kimarad), különben a beállított alapérték (32 mp)."""
    v = (beall.get("boxveszteseg_palyankent") or {}).get(palya)
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = None
    return v if v and 8 < v < 60 else float(beall.get("boxveszteseg_mp", 32))


def archiv_palyarajz(palya, nyom=None):
    """Egy pálya mentett rajza (bármelyik autóval készült, a vonalvezetés ugyanaz): {"palya": név, "track": [[x,z,d]…],
    "trackLen"}. Ha a pályáról nincs kész rajz, de a kör nyomában van helyzet (5.0-tól), abból rajzoljuk."""
    ki = {"palya": palya, "track": [], "trackLen": 0}
    if palya:
        elotag = re.sub(r"[^\w\-]+", "_", palya + "__")
        try:
            fajlok = sorted((f for f in os.listdir(adatmappa()) if f.startswith(elotag) and f.endswith(".json")),
                            key=lambda f: -os.path.getmtime(os.path.join(adatmappa(), f)))
        except OSError:
            fajlok = []
        for f in fajlok:
            try:
                with open(os.path.join(adatmappa(), f), encoding="utf-8") as fh:
                    pts = json.load(fh).get("palya")
            except (OSError, ValueError):
                continue
            if pts and len(pts) > 20 and len(pts[0]) >= 3:
                ki["track"], ki["trackLen"] = pts, round(pts[-1][2] + PALYA_RACS, 1)
                return ki
    if nyom and "x" in (nyom[0] if nyom else {}):
        pts, utolso = [], -1e9
        for m in nyom:
            if m["d"] - utolso >= PALYA_RACS:
                pts.append([m["x"], m["z"], m["d"]])
                utolso = m["d"]
        if len(pts) > 20:
            ki["track"], ki["trackLen"] = pts, round(pts[-1][2] + PALYA_RACS, 1)
    return ki


PALYA_RACS = 10.0        # a pályarajz szakaszhossza (m)
PALYA_MINTA_MAX = 9      # szakaszonként ennyi tiszta áthaladásból számolunk (utána rögzül)


def palya_median(m):
    """A minták mediánja (x, z, d külön), a mediántól 6 m-nél messzebbi minták nélkül újraszámolva."""
    def med(a):
        a = sorted(a)
        n = len(a)
        return a[n // 2] if n % 2 else (a[n // 2 - 1] + a[n // 2]) / 2
    if len(m) <= 2:
        return list(m[-1]) if len(m) == 1 else [round(med([p[i] for p in m]), 1) for i in range(3)]
    x0, z0 = med([p[0] for p in m]), med([p[1] for p in m])
    jo = [p for p in m if math.hypot(p[0] - x0, p[1] - z0) <= 6.0] or m
    return [round(med([p[i] for p in jo]), 1) for i in range(3)]


def ritkit(pontok, n):
    if len(pontok) <= n:
        return pontok
    lep = len(pontok) / n
    return [pontok[int(i * lep)] for i in range(n)]


def rajtszam(m):
    """Rajtszám a járműnévből (<Csapat> #<szám>:<sorozat>). Az LMU az egyedi csapatfestésű autóknál
    nem adja át a valódi számot, mindegyiknél 397 áll (hivatalos ismert hiba), ezt üresnek vesszük.
    A belső azonosító (mID) sem rajtszám, ezért azt sem írjuk ki helyette."""
    if not m:
        return ""
    return "" if m.group(1) == "397" else m.group(1)


class Feldolgozo:
    def __init__(self, beall):
        self.beall = beall
        self.kor_minta = []          # aktuális kör mintái
        self.utolso_stream = None    # az LMU eseménynaplójának utolsó olvasott állapota
        self.stream = None
        self.ext_ticks = {}          # a játéküzenetek utolsó frissítési ideje (Extended puffer)
        self.ext = None
        self.kor_archiv = []         # az eddigi körök mintái (Telemetria fül: bármelyik kör, bármelyik referencia)
        self.legjobb = None          # {"ido":..., "minta":[...]} pályánként/autónként mentve
        self.palya = None            # kész pályarajz [[x,z,d],...] (mentve)
        self.palya_gyujt = []        # (régi, a saját körből; már nem használjuk)
        self.racs = {}               # 10 méteres szakaszonként a pont becslése (a minták mediánja) az összes autóból
        self.racs_minta = {}         # 10 méteres szakaszonként a tiszta áthaladások helyei [[x, z, d], …] (mentve)
        self.racs_latott = {}        # szakasz -> (autó, kör) párok, hogy egy áthaladás egyszer számítson
        self.palya_valtozott = 0.0
        self.grid_generation = 0
        self.kulcs = None
        self.akt_kor = None
        self.box_volt = False
        self.uzema_kor_eleje = None
        self.fogyasztasok = []
        self.szektorhatar = [None, None]
        self.elozo_szektor = None
        self.stint = {}
        self.inpit = {}
        self.poll=lmu_live.Poll()
        self.rest_beat=-100
        self.rest_pit=None
        self.rest_check=threading.Event()
        self.setup_check=threading.Event()
        self.setup_names=[]
        self.ve = -1.0
        self.idojaras = []
        self.garazs_rest = None      # az LMU REST API garázs-adatai (ha elérhető)
        self.idojaras_rest = None    # az LMU REST API időjárás-terve (ha elérhető)
        self.palya_most = None       # (pályanév, hossz) – ehhez kéri le a REST-szál a játék saját pályarajzát
        self.jatek_terkep = None     # (palya_most, jatekterkep.Terkep)
        self.terkep_pontok = ([], False)   # az autók helye és távolsága a rajz igazításához
        self.box_becsles = self.gumi_keszlet = None   # (menet, idő, adat) – a játék boxidő-becslése és gumikészlete
        self.serules_keres = threading.Event()
        self.serules_menet = None
        self.serules_jel = None
        self.serules_rest = None     # REST RepairAndRefuel → wearables (futómű / aero / karosszéria / fékkopás)
        self.allas_rest = {}         # REST állás: slot-azonosító / pilótanév → {"num", "team"} (valódi rajtszám, ha a játék adja)
        self.allas_minta = None

    # -- mentés / betöltés pályánként és autónként --
    def _fajl(self):
        return os.path.join(adatmappa(), re.sub(r"[^\w\-]+", "_", self.kulcs) + ".json")

    def _betolt(self):
        try:
            with open(self._fajl(), encoding="utf-8") as f:
                d = json.load(f)
            self.legjobb = d.get("legjobb")
            self.palya = d.get("palya")
            if self.palya and len(self.palya[0]) < 3:   # régi (1.0) formátum távolság nélkül -> újraépítjük
                self.palya = None
            self.racs_minta = {int(k): v for k, v in (d.get("palya_minta") or {}).items()}
            if self.palya and not self.racs_minta:
                # régebbi mentés: a kész rajz pontjai egy-egy mintaként számítanak, és a további tiszta körök felülírják
                hossz_r = PALYA_RACS
                self.racs_minta = {int(p[2] // hossz_r): [list(p)] for p in self.palya}
            self.szektorhatar = d.get("szektorhatar", [None, None])
        except (OSError, ValueError):
            self.legjobb, self.palya, self.szektorhatar = None, None, [None, None]

    def _ment(self):
        try:
            with open(self._fajl() + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"legjobb": self.legjobb, "palya": self.palya, "szektorhatar": self.szektorhatar,
                           "palya_minta": {str(k): v for k, v in self.racs_minta.items()}}, f)
            os.replace(self._fajl() + ".tmp", self._fajl())
        except OSError:
            pass

    def _racs_minta(self, v, k):
        """Egy autó áthaladása a pálya k-adik 10 méteres szakaszán. Csak a tiszta áthaladás számít: legalább 60 km/h,
        nem forog (a haladási irány és az orr iránya közel egyezik), és egy autó egy körben egy szakaszt egyszer ad.
        A szakasz pontja a minták mediánja – egy pördülés, pályaelhagyás nem rontja el; ha valami mégis kilóg,
        a medián körül 6 méternél messzebbi minták kiesnek."""
        vx, vz = v.mLocalVel.x, v.mLocalVel.z
        seb = math.hypot(vx, vz)
        most = time.time()
        if seb == 0.0:
            # a játék nem adta a sebességet (pl. dedikált szerver): a helyváltozásból becsüljük (legalább 0,1 mp-en át)
            elozo = self.__dict__.setdefault("_poz_elozo", {}).get(v.mID)
            if not elozo or most - elozo[0] > 1.0:
                self._poz_elozo[v.mID] = (most, v.mPos.x, v.mPos.z)
                return
            if most - elozo[0] < 0.1:
                return
            self._poz_elozo[v.mID] = (most, v.mPos.x, v.mPos.z)
            seb, vx = math.hypot(v.mPos.x - elozo[1], v.mPos.z - elozo[2]) / (most - elozo[0]), 0.0
        if seb < 16.7 or abs(vx) > 0.35 * seb:          # lassú, vagy oldalazva / keresztben csúszik
            return
        lat = self.racs_latott.setdefault(k, set())
        par = (v.mID, v.mTotalLaps)
        if par in lat:
            return
        lat.add(par)
        if len(lat) > 60:
            lat.clear()
        m = self.racs_minta.setdefault(k, [])
        if len(m) >= PALYA_MINTA_MAX:
            return                                       # ez a szakasz már elég pontos
        m.append([round(v.mPos.x, 1), round(v.mPos.z, 1), round(v.mLapDist, 1)])
        uj = palya_median(m)
        if uj != self.racs.get(k):
            self.racs[k] = uj
            if self.palya:
                self.palya_valtozott = self.palya_valtozott or time.time()

    def palya_ujra(self):
        """A pályarajz újrakezdése (a gépen, gombbal): a mentett rajz és minták törlődnek, a következő körökből újra épül."""
        self.palya, self.racs, self.racs_minta, self.racs_latott = None, {}, {}, {}
        self.palya_valtozott = 0.0
        self._ment()

    def serules_friss(self, en, autok):
        """A box elhagyása nem igazolja a javítást. A mért értékeket megőrizzük."""
        self.utolso_boxban = any(a.get("me") and a.get("inPit") for a in autok)
        return self.serules_rest

    def szarny_figyel(self, w, en):
        """Letört-e a hátsó szárny. A játék 18 alkatrészjelzőjéből a hatodik a hátsó szárny (élőben igazolva, 2026-12-23):
        igaz, amíg megvan. Van autó, amelyiken alapból hamis, ezért csak akkor letört, ha ebben a menetben már láttuk a helyén."""
        r = (w or {}).get("body") if isinstance(w, dict) else None
        r = r.get("detachableParts") if isinstance(r, dict) else None
        if not isinstance(r, list) or len(r) < 6:
            return w
        kulcs = (self.serules_menet, (en or {}).get("carName"))
        if getattr(self, "_szarny", None) is None or self._szarny[0] != kulcs:
            self._szarny = [kulcs, False]
        if r[5] is True:
            self._szarny[1] = True
        return dict(w, szarnyLetort=bool(self._szarny[1] and r[5] is False and ((en or {}).get("damage") or {}).get("detached")))

    def beall_serules(self):
        """A REST sérülés-lekérdezés kikapcsolható (beallitasok.json: serules_rest = false), ha a pit-menü villogna."""
        try:
            return bool(MERNOK.beall.get("serules_rest", True))
        except Exception:
            return True

    def fek_c(self, ertek, levego):
        """Féktárcsa-hőmérséklet °C-ban. Az rF2 Celsiusban adja, az LMU (az 1.4-es fékhő-átdolgozás óta) Kelvinben:
        a játék 24 °C-ot mutatott, a program 297-et. Az egységet a hideg féken döntjük el (a levegő hőmérsékletéhez
        közel van: ha ehhez +273 kell, Kelvin), és a döntést megjegyezzük."""
        if (self.beall.get("jatek") or "lmu") != "lmu":
            return ertek if ertek > 0 else 0.0               # az iRacing és a GT7 olvasója Celsiust ad, vagy semmit
        if ertek <= 0:
            return 0.0                                       # nincs adat: ne legyen belőle −273 °C
        mod = self.beall.get("fek_kelvin")
        if mod is None and ertek > 0:
            if abs(ertek - (levego + 273.15)) < 40:
                mod = True
            elif abs(ertek - levego) < 40:
                mod = False
            if mod is not None:
                self.beall["fek_kelvin"] = mod
                try:
                    beallitas_ment(self.beall)
                except Exception:
                    pass
        if mod is None:
            mod = ertek > 1100                 # 1100 °C fölötti féktárcsa nincs: ez Kelvin
        return ertek - 273.15 if mod else ertek

    def rajtig(self, si):
        """Hány másodperc van a felvezető körig (vagy álló rajtnál a rajtig). A játék csak a helyi felületén adja meg."""
        self.rajt_var = si.mSession >= 10 and si.mGamePhase == 0 and not getattr(self, "demo", False)
        r = getattr(self, "rajt_ido", None)
        if not self.rajt_var or not r or r[0] != getattr(self, "serules_menet", None) or time.monotonic() - r[1] > 12:
            return None
        return r[2] - time.monotonic()

    def fenyszoro_adat(self, t, sc, n, jv):
        """Fényszórók: a saját autóé (telemetria), a többi autóé (állás) és a játék fényereje (REST, 0–1).
        A versenyirányítás sötétedéskor szól, hogy kapcsold fel a lámpákat – ezt a mérnök is jelzi."""
        masok = [bool(sc.mVehicles[i].mHeadlights) for i in range(n)
                 if sc.mVehicles[i].mID != jv.mID and not sc.mVehicles[i].mInPits]
        cw = ((self.garazs_rest or {}).get("/rest/garage/UIScreen/CarSetupOverview") or {}).get("currentWeather") or {}
        feny = cw.get("lightLevel")
        stamp = getattr(self,"light_sample",None)
        if stamp and stamp[3] is not cw:
            stamp=None
        age = time.monotonic()-stamp[0] if stamp else None
        if not stamp or age<0 or age>stamp[2] or not lmu_live.number(feny,0,1):
            feny=None
        game_time=(((self.garazs_rest or {}).get("/rest/garage/UIScreen/CarSetupOverview") or {}).get("sessionTime") or {}).get("timeOfDay")
        return {"gameTime":game_time if stamp and lmu_live.number(game_time,0,86400) else None,
                "sampleTime":stamp[1] if stamp else None,
                "age":round(age,2) if age is not None else None,
                "en": bool(t.mHeadlights) if t is not None else None,
                "masok": round(sum(masok) / len(masok), 2) if masok else None, "masokDb": len(masok),
                "feny": round(float(feny), 6) if isinstance(feny, (int, float)) else None}

    def spotter_adat(self, tel, t, sc, n, jv):
        """A közeli autók helyzete a saját autóhoz képest (méter): x = balra +, z = hátra + (rF2 helyi koordináták)."""
        if tel is None or t is None:
            return None
        o = t.mOri
        bent = {sc.mVehicles[i].mID: bool(sc.mVehicles[i].mInPits) for i in range(n)}
        szam = {sc.mVehicles[i].mID: szoveg(sc.mVehicles[i].mVehicleName) for i in range(n)}
        kozel = []
        for i in range(max(0, min(tel.mNumVehicles, 128))):
            v = tel.mVehicles[i]
            if v.mID == jv.mID or bent.get(v.mID):
                continue
            dx, dy, dz = v.mPos.x - t.mPos.x, v.mPos.y - t.mPos.y, v.mPos.z - t.mPos.z
            if dx * dx + dz * dz > 60 * 60:
                continue
            lx = o[0].x * dx + o[1].x * dy + o[2].x * dz
            lz = o[0].z * dx + o[1].z * dy + o[2].z * dz
            vsp = math.sqrt(v.mLocalVel.x ** 2 + v.mLocalVel.z ** 2) * 3.6
            kozel.append({"id": v.mID, "x": round(lx, 2), "z": round(lz, 2), "spd": round(vsp, 1)})
        felulet = [int(t.mWheels[k].mSurfaceType) for k in range(4)]
        return {"cars": kozel, "spd": round(math.sqrt(t.mLocalVel.x ** 2 + t.mLocalVel.z ** 2) * 3.6, 1),
                "yaw": round(t.mLocalRot.y, 3), "surf": felulet, "t": round(t.mElapsedTime, 2)}

    def rest_szam(self, vid, nev, grid=None):
        """Futamhoz rendelt szám, névütközésnél az egyező slot dönt."""
        # elsőként név szerint (biztos egyezés); slot szerint csak akkor, ha a név nem mond ellent
        grid = self.allas_rest if grid is None else grid
        a = grid.get(("nev", nev))
        if a is None:
            a = grid.get(("slot", str(vid))) or {}
            if a.get("nev") and nev and a["nev"] != nev:
                return ""
        return a.get("num", "")

    def verseny_szam(self, v, m):
        if getattr(self,"demo",False) or (self.beall.get("jatek") or "lmu") != "lmu":
            return rajtszam(m) or self.rest_szam(v.mID, szoveg(v.mDriverName))
        if v.mIsPlayer:
            # Festésen lévő szám eltérhet a szerver által kiosztott számtól.
            grid = self.allas_rest
            if "generation" in grid and grid["generation"] != self.grid_generation:
                return ""
            if "received" in grid and time.monotonic() - grid["received"] > 35:
                return ""
            player = grid.get(("player", True))
            if player and player["num"]:
                return player["num"]
            return self.rest_szam(v.mID, szoveg(v.mDriverName), grid)
        return self.rest_szam(v.mID, szoveg(v.mDriverName)) or rajtszam(m)

    def jatek_uzenetek(self, ext):
        """A játék saját üzenetei (a képernyő üzenetsávja és az üzenetnapló): csak az újak.
        Pl. "Stop/Go Penalty: Speeding In Pitlane", "Wrong Way", "Penalty Served"."""
        if ext is None:
            return []
        uj = []
        for ticks, mezo in (("mTicksStatusMessageUpdated", "mStatusMessage"), ("mTicksLastHistoryMessageUpdated", "mLastHistoryMessage")):
            t = int(getattr(ext, ticks))
            elozo = self.ext_ticks.get(ticks)
            self.ext_ticks[ticks] = t
            if elozo is None or t == elozo:
                continue                       # az első olvasáskor a régi üzenetet nem mondjuk be
            szov = szoveg(getattr(ext, mezo)).strip()
            if szov and szov not in uj:
                uj.append(szov)
        # Some plugins expose a separate display capture without update ticks.
        displayed=szoveg(getattr(ext,"mDisplayedMessageUpdateCapture",b"")).strip()
        old=self.ext_ticks.get("display")
        self.ext_ticks["display"]=displayed
        if old is not None and displayed!=old and displayed not in uj and ("headlight" in displayed.lower() or race_signal.parse(displayed)):
            uj.append(displayed)
        return uj

    def stream_sorok(self, szoveg_):
        """Az LMU eseménynaplójának új sorai (a játék csak az utolsó frissítés óta eltelt részt adja)."""
        if not szoveg_ or szoveg_ == self.utolso_stream:
            self.utolso_stream = szoveg_ if szoveg_ else self.utolso_stream
            return []
        self.utolso_stream = szoveg_
        ki = []
        for sor in szoveg_.splitlines():
            nyers = sor.strip()
            szov = re.sub(r"<[^>]*>", " ", nyers)          # XML-címkék nélkül
            szov = " ".join(szov.split())
            if szov:
                ki.append({"nyers": nyers[:400], "szoveg": szov[:300]})
        return ki[-20:]

    def rest_csapat(self, vid, nev, jarmu):
        """Csapatnév: a REST állásból (egyedi csapatnál a játékban megadott név), különben a járműnévből."""
        a = self.allas_rest.get(("nev", nev)) or {}
        if not a:
            b = self.allas_rest.get(("slot", str(vid))) or {}
            if not (b.get("nev") and nev and b["nev"] != nev):
                a = b
        t = (a.get("team") or "").strip()
        if t:
            return t[:40]
        m = re.match(r"(.*?)\s+(?:19|20)\d\d\b", jarmu or "")    # "Garage 59 2026 #10:LM" → "Garage 59"
        t = (m.group(1) if m else re.sub(r"#.*$", "", jarmu or "")).strip(" :·-")
        return "" if re.search(r"custom team", t, re.I) else t[:40]

    def feldolgoz(self, sc, tel, kuld_nyomvonal):
        si = sc.mScoringInfo
        n = max(0, min(si.mNumVehicles, 128))
        if n == 0:
            return {"waiting": "A játék fut, de még nincs autó a pályán. Menj ki a pályára."}
        hossz = si.mLapDist or 1.0
        jv = next((sc.mVehicles[i] for i in range(n) if sc.mVehicles[i].mIsPlayer), None)
        if jv is None:
            return {"waiting": "Nem találom a saját autódat (nézőként vagy?)."}
        kulcs = f"{szoveg(si.mTrackName)}__{szoveg(jv.mVehicleName)}"
        sequence = (self.beall.get("jatek") or "lmu", si.mSession, si.mCurrentET, jv.mTotalLaps)
        restart = boxfal.new_session(getattr(self,"_sequence",None), sequence)
        self._sequence = sequence
        if kulcs != self.kulcs or restart:
            self.kor_utolag = None
            self.allas_rest = {}
            self.grid_generation = getattr(self, "grid_generation", 0) + 1
            self.kulcs = kulcs
            if MUHOLD is not None:
                MUHOLD.palya(szoveg(si.mTrackName))   # pályaváltás: a régi műholdas illesztés ne maradjon meg
            self._betolt()
            if not self.palya:
                # ehhez az autóhoz még nincs rajz: a pálya vonalvezetése autótól független, ezért bármelyik
                # korábban mentett rajzát betöltjük (ha a pályahossz egyezik), így a térkép azonnal teljes
                try:
                    rajz = archiv_palyarajz(szoveg(si.mTrackName))
                    if rajz["track"] and abs(rajz["trackLen"] - hossz) <= max(60.0, 0.02 * hossz):
                        self.palya = [list(p) for p in rajz["track"]]
                        self.racs_minta = {int(p[2] // PALYA_RACS): [list(p)] for p in self.palya}
                except Exception:
                    pass
            self.kor_minta, self.palya_gyujt, self.akt_kor = [], [], None
            self.invalid_lap=False
            self.previous_invalid=False
            self.legjobb_jelolt = None
            self.kor_archiv = []
            self.racs, self.racs_latott = {}, {}
            if self.palya:
                self.racs = {int(p[2] // PALYA_RACS): list(p) for p in self.palya}
            self.fogyasztasok, self.uzema_kor_eleje, self.uzema_ref_d = [], None, 0.0

        autok = []
        rac = PALYA_RACS
        nracs = max(1, int(hossz // rac))
        for i in range(n):
            v = sc.mVehicles[i]
            vid = v.mID
            bent = bool(v.mInPits)
            if not bent and 0 <= v.mLapDist < hossz and (v.mPos.x or v.mPos.z):
                self._racs_minta(v, int(v.mLapDist // rac))
            if self.inpit.get(vid) and not bent:
                self.stint[vid] = v.mTotalLaps
            self.inpit[vid] = bent
            cls = osztaly(szoveg(v.mVehicleClass))
            self.__dict__.setdefault("osztalyok", {})[vid] = cls
            if v.mIsPlayer:
                self.sajat_osztaly = cls
            else:
                self._mas_profil(vid, v, hossz, bent)
            m = re.search(r"#\s*(\d+)", szoveg(v.mVehicleName))
            ls1 = v.mCurSector1 if v.mSector in (2, 0) and v.mCurSector1 > 0 else v.mLastSector1
            ls2 = (v.mCurSector2 - v.mCurSector1) if v.mSector == 0 and v.mCurSector2 > 0 and v.mCurSector1 > 0 \
                else (v.mLastSector2 - v.mLastSector1 if v.mLastSector2 > 0 and v.mLastSector1 > 0 else 0)
            ls3 = v.mLastLapTime - v.mLastSector2 if v.mLastLapTime > 0 and v.mLastSector2 > 0 else 0
            pit_state = getattr(v, "mPitState", None) if v.mIsPlayer else None
            if v.mIsPlayer:
                if pit_state == 1 and getattr(self, "_pit_state", None) != 1:
                    self.rest_check.set()
                self._pit_state = pit_state
            autok.append({
                "pitState": pit_state, "id": vid, "cls": cls, "num": self.verseny_szam(v, m),
                "name": szoveg(v.mDriverName),
                "team": self.rest_csapat(vid, szoveg(v.mDriverName), szoveg(v.mVehicleName)),
                "sector": {1:1,2:2,0:3}.get(int(v.mSector)), "me": bool(v.mIsPlayer), "pos": v.mPlace, "laps": v.mTotalLaps, "lapDist": v.mLapDist,
                "total": v.mTotalLaps * hossz + v.mLapDist, "x": v.mPos.x, "z": v.mPos.z,
                "last": v.mLastLapTime if v.mLastLapTime > 0 else 0, "best": v.mBestLapTime if v.mBestLapTime > 0 else 0,
                "ls1": ls1 if ls1 > 0 else 0, "ls2": ls2 if ls2 > 0 else 0, "ls3": ls3 if ls3 > 0 else 0,
                "bs1": v.mBestSector1 if v.mBestSector1 > 0 else 0,
                "bs2": v.mBestSector2 - v.mBestSector1 if v.mBestSector2 > 0 and v.mBestSector1 > 0 else 0,
                "bs3": v.mBestLapTime - v.mBestSector2 if v.mBestLapTime > 0 and v.mBestSector2 > 0 else 0,
                "gap": v.mTimeBehindLeader, "lapsBehind": v.mLapsBehindLeader,
                "int": v.mTimeBehindNext if v.mLapsBehindNext == 0 else 0,
                "penalties": max(0, int(v.mNumPenalties)), "finishStatus": int(v.mFinishStatus),
                "inPit": bent, "pits": v.mNumPitstops, "stintStart": self.stint.get(vid, 0),
            })
        autok.sort(key=lambda a: a["pos"] or 999)
        if si.mSession < 10:   # edzés / időmérő: a valódi időmérő képernyők a legjobb körök különbségét mutatják
            elso = next((a["best"] for a in autok if a["best"] > 0), 0)
            elozo = None
            for a in autok:
                a["lapsBehind"] = 0
                a["gap"] = a["best"] - elso if a["best"] > 0 and elso > 0 else 0
                a["int"] = a["best"] - elozo if a["best"] > 0 and elozo else 0
                if a["best"] > 0:
                    elozo = a["best"]
        kat = {}
        for a in autok:
            kat[a["cls"]] = kat.get(a["cls"], 0) + 1
            a["classPos"] = kat[a["cls"]]

        en = {}
        t = None
        if tel is not None:
            t = next((tel.mVehicles[i] for i in range(max(0, min(tel.mNumVehicles, 128)))
                      if tel.mVehicles[i].mID == jv.mID), None)
        delta = 0.0
        if t is not None:
            if (self.beall.get("jatek") or "lmu")=="lmu" and (
                    not lmu_live.number(t.mFuel,0,5000) or not lmu_live.number(t.mElapsedTime)
                    or not lmu_live.number(jv.mLapDist,-10000,100000)
                    or not all(math.isfinite(x) for x in (t.mLocalVel.x,t.mLocalVel.y,t.mLocalVel.z,
                                 t.mUnfilteredThrottle,t.mUnfilteredBrake,t.mUnfilteredSteering))):
                return {"waiting":"Érvénytelen telemetriaminta"}
            live=getattr(self,"lmu",None)
            if live and (live["slot"]!=t.mID or abs(live["elapsed"]-t.mElapsedTime)>.25 or live["lap"]!=t.mLapNumber):
                live=None
            self.lmu=live
            if (self.beall.get("jatek") or "lmu")=="lmu":
                now=time.monotonic()
                if getattr(self,"_stamp",None)!=(kulcs,si.mSession,t.mElapsedTime):
                    self._stamp=(kulcs,si.mSession,t.mElapsedTime)
                    self.rest_beat=now
                self.rest_box=bool(jv.mInPits)
                self.rest_has_ve=bool(live and live.get("ve") is not None)
                if now-self.rest_beat>3 and not self.rest_box:
                    return {"waiting":"LMU · Nincs friss telemetria / szünet"}
            sp = math.sqrt(t.mLocalVel.x ** 2 + t.mLocalVel.y ** 2 + t.mLocalVel.z ** 2) * 3.6
            d = jv.mLapDist
            kor_ido = t.mElapsedTime - t.mLapStartET
            # kör váltás
            if self.akt_kor is None:
                self.akt_kor = t.mLapNumber
                self.uzema_kor_eleje = t.mFuel
                self.uzema_ref_d = d          # innen mérjük a fogyasztást (lehet kör közben is)
            if t.mLapNumber != self.akt_kor:
                self._kor_vege(jv, t, hossz)
                self.akt_kor = t.mLapNumber
            self.legjobb_ellenoriz(jv)
            if jv.mInPits:
                self.box_volt = True
            # szektorhatárok tanulása
            if self.elozo_szektor == 1 and jv.mSector == 2:
                self.szektorhatar[0] = d
            if self.elozo_szektor == 2 and jv.mSector == 0:
                self.szektorhatar[1] = d
            self.elozo_szektor = jv.mSector
            # a pályán megtett utat a játék ritkábban (kb. 5–10 Hz) frissíti, mint a telemetriát: a két frissítés között
            # a sebességből számoljuk tovább, így a nyom (és a coach fékpontja) a sűrűbb mintavételből is pontos
            # (a játék köríve és a sebességből számolt út kicsit eltérhet: az arányt a frissítések között folyamatosan mérjük)
            horg = getattr(self, "_d_horgony", None)
            if horg is None or d != horg[0] or getattr(self, "_d_horgony_kor", None) != t.mLapNumber:
                if horg is not None and getattr(self, "_d_horgony_kor", None) == t.mLapNumber and sp > 30:
                    becsult = horg[2] / 3.6 * (t.mElapsedTime - horg[1])
                    if becsult > 1.0:
                        r = max(0.7, min(1.4, (d - horg[0]) / becsult))
                        self._d_arany = 0.8 * getattr(self, "_d_arany", 1.0) + 0.2 * r
                self._d_horgony, self._d_horgony_kor = (d, t.mElapsedTime, sp), t.mLapNumber
                d_minta = d
            else:
                d_minta = min(hossz - 0.1, d + getattr(self, "_d_arany", 1.0) * sp / 3.6 * max(0.0, t.mElapsedTime - horg[1]))
            minta = {"d": round(d_minta, 1), "t": round(kor_ido, 3), "spd": round(sp, 1),
                     "x": round(t.mPos.x, 2), "z": round(t.mPos.z, 2),
                     "thr": round(t.mUnfilteredThrottle * 100, 1), "brk": round(t.mUnfilteredBrake * 100, 1),
                     "str": round(t.mUnfilteredSteering, 3), "gear": t.mGear}
            lmu_live.trace(minta,t,live)
            if live and live.get("invalid"):
                self.invalid_lap=True
                if self.kor_minta:
                    self.kor_minta[0]["invalid"]=True
            if not jv.mInPits and (self.beall.get("jatek") or "lmu") == "lmu" and (
                    not self.kor_minta or getattr(self, "_last_edge", None) != (t.mLapNumber, d)):
                minta.update(atlasz.measurement(d, getattr(jv, "mTrackEdge", None),
                                               getattr(jv, "mPathLateral", None), hossz))
            # Kör elején a telemetria már új kört jelez, de a (ritkábban frissülő) állásadat egy pillanatig még az előző
            # kör végét mutatja (pl. 5440 m). Ha ez lenne az első minta, a kör többi mintája (0–5440 m) mind elveszne,
            # mert csak növekvő távot teszünk el: így veszett el korábban sok kör (és a legjobb kör sem frissült).
            uj_kor_eleje = not self.kor_minta and d_minta > hossz * 0.5
            if uj_kor_eleje:
                pass
            elif not self.kor_minta or d_minta > self.kor_minta[-1]["d"]:
                if self.legjobb:
                    delta = kor_ido - self._ido_tavnal(self.legjobb["minta"], d_minta)
                minta["dlt"] = round(delta, 3)
                if "edge" in minta:
                    self._last_edge = (t.mLapNumber, d)
                self.kor_minta.append(minta)
            elif self.kor_minta:
                delta = self.kor_minta[-1].get("dlt", 0.0)
            kerekek = []
            for k in range(4):
                w = t.mWheels[k]
                kerekek.append({"temps": [round(w.mTemperature[j] - 273.15, 1) if w.mTemperature[j] > 200 else None for j in range(3)],
                                "carcass": round(w.mTireCarcassTemperature - 273.15, 1) if w.mTireCarcassTemperature > 0 else None,
                                "inner": [round(w.mTireInnerLayerTemperature[j] - 273.15, 1) for j in range(3)] if w.mTireInnerLayerTemperature[1] > 0 else None,
                                "wear": round(w.mWear, 4), "press": round(w.mPressure, 1),
                                "brake": round(self.fek_c(w.mBrakeTemp, si.mAmbientTemp), 0),
                                "compound": szoveg(t.mFrontTireCompoundName if k < 2 else t.mRearTireCompoundName).upper()})
            fpk = self._fogyasztas(t.mFuel, d, hossz, jv.mInPits)
            sajat = next((a for a in autok if a["me"]), {})
            if not sajat.get("team"):      # tartalék: a garázs csapatadatai (teamInfo.teamName)
                try:
                    ti = ((self.garazs_rest or {}).get("/rest/garage/UIScreen/CarSetupOverview") or {}).get("teamInfo") or {}
                    if ti.get("teamName"):
                        sajat["team"] = str(ti["teamName"])[:40]
                except AttributeError:
                    pass
            jnev = re.sub(r"#\s*\d+", "", szoveg(t.mVehicleName)).strip(" :·-")
            # egyedi csapatnál a járműnév "BMW GT3 Custom Team 2026": a típus a "Custom Team" előtti rész
            tipus = re.sub(r"\s*custom team.*$", "", jnev, flags=re.I).strip() if re.search(r"custom team", jnev, re.I) else ""
            ve=live.get("ve") if live else None
            self.ve_source="LMU" if ve is not None else None
            if ve is None and (self.beall.get("jatek") or "lmu")=="lmu":
                session=(kulcs,int(si.mSession))
                if getattr(self,"ve_session",None)==session and time.monotonic()-self.poll.last.get("ve",-100)<3 and self.ve>=0:
                    ve,self.ve_source=self.ve,"REST"
                elif getattr(self,"ve_backup",None) and self.ve_backup[0]==session and time.monotonic()-self.ve_backup[1]<2:
                    ve,self.ve_source=self.ve_backup[2],"REST · box"
            en = {"num": sajat.get("num", ""), "team": sajat.get("team", ""), "model": tipus,
                  "identity": vehicle_identity(self.garazs_rest,szoveg(jv.mVehicleName),sajat.get("cls")),
                  "carName": ((sajat.get("team") + (" · " + tipus if tipus else "")) if sajat.get("team") else jnev)[:48],
                  "lap": jv.mTotalLaps + 1, "lapDist": d, "gear": t.mGear, "speed": sp, "rpm": t.mEngineRPM,
                  "pedal": {"thr": round(t.mUnfilteredThrottle * 100), "brk": round(t.mUnfilteredBrake * 100), "str": round(t.mUnfilteredSteering, 3)},
                  "maxRpm": t.mEngineMaxRPM or 9000, "delta": delta if abs(delta) < 30 and not jv.mInPits else None, "fuel": t.mFuel, "fuelCap": t.mFuelCapacity if math.isfinite(t.mFuelCapacity) and t.mFuelCapacity > 0 else None,
                  "fuelPerLap": fpk,
                  # virtuális energia: élőben az LMU saját memóriájából, ha nincs, a REST-ből
                  "systems":live, "previousInvalid":getattr(self,"previous_invalid",False),
                  "ve":ve if ve is not None else -1.0,
                  "liftCoast": (getattr(self, "lmu", None) or {}).get("lc"), "water": t.mEngineWaterTemp, "oil": t.mEngineOilTemp,
                  "lapStartET": jv.mLapStartET, "lastLap": jv.mLastLapTime if jv.mLastLapTime > 0 else 0,
                  "best": jv.mBestLapTime if jv.mBestLapTime > 0 else 0,
                  "lastS1": jv.mLastSector1 if jv.mLastSector1 > 0 else 0,
                  "lastS2": jv.mLastSector2 - jv.mLastSector1 if jv.mLastSector2 > 0 and jv.mLastSector1 > 0 else 0,
                  "tyres": kerekek,
                  # sérülések: 8 karosszéria-zóna (LMU sorrend: elöl-közép, bal-elöl, bal-közép, bal-hátul, hátul-közép, jobb-hátul, jobb-közép, jobb-elöl)
                  "damage": {"dent": [int(t.mDentSeverity[k]) for k in range(8)], "detached": bool(t.mDetached),
                             "overheat": bool(t.mOverheating), "impactMag": round(t.mLastImpactMagnitude, 1),
                             "impactAgo": round(t.mElapsedTime - t.mLastImpactET, 1) if t.mLastImpactET > 0 else None,
                             "wheels": [{"flat": bool(t.mWheels[k].mFlat), "detached": bool(t.mWheels[k].mDetached)} for k in range(4)]} if (self.beall.get("jatek") or "lmu") == "lmu" else None,     # más játék nem ad sérülésadatot: ne írjunk „ép”-et
                  "mech": {"brakeBiasF": round((1 - t.mRearBrakeBias) * 100, 1) if t.mRearBrakeBias > 0 else None,
                           "rideF": round(t.mFrontRideHeight * 1000, 1), "rideR": round(t.mRearRideHeight * 1000, 1),
                           "dfF": round(t.mFrontDownforce), "dfR": round(t.mRearDownforce), "drag": round(t.mDrag),
                           "wing": round(t.mFrontWingHeight * 1000, 1), "boost": round(t.mTurboBoostPressure / 100000, 2) if t.mTurboBoostPressure > 1000 else round(t.mTurboBoostPressure, 2),
                           "battery": round(t.mBatteryChargeFraction * 100, 1) if 0 < t.mBatteryChargeFraction <= 1.0001 else None,  # hibrid nélkül értelmetlen (pl. 206 %)
                           "gears": t.mMaxGears,
                           "wheels": [{"camber": round(math.degrees(t.mWheels[k].mCamber), 2),
                                       "toe": round(math.degrees(t.mWheels[k].mToe), 2),
                                       "ride": round(t.mWheels[k].mRideHeight * 1000, 1),
                                       "load": round(t.mWheels[k].mTireLoad),
                                       "slide": round(t.mWheels[k].mGripFract * 100, 1),
                                       "susp": round(t.mWheels[k].mSuspensionDeflection * 1000, 1)} for k in range(4)]}}

        ki = {
            "session": {"name": futam_nev(si.mSession), "elapsed": si.mCurrentET,
                        "timeLeft": max(0.0, si.mEndET - si.mCurrentET) if si.mEndET > 0 else -1,
                        "maxLaps": si.mMaxLaps if 0 < si.mMaxLaps < 10000 else None,
                        "track": szoveg(si.mTrackName), "air": si.mAmbientTemp, "trackTemp": si.mTrackTemp,
                        "rain": si.mRaining, "flag": zaszlo(si, sajat_szektor_sarga(si, jv)), "cloud": si.mDarkCloud,
                        "wetMin": si.mMinPathWetness, "wetAvg": si.mAvgPathWetness, "wetMax": si.mMaxPathWetness,
                        "windSpeed": round(math.sqrt(si.mWind.x ** 2 + si.mWind.y ** 2 + si.mWind.z ** 2), 1),
                        "windDir": round(math.degrees(math.atan2(si.mWind.x, si.mWind.z)) % 360) if (si.mWind.x or si.mWind.z) else None},
            "game": self.beall.get("jatek") or "lmu", "cars": autok, "trackLen": hossz,
            # boxveszteség: a pályán mért (a saját kiállásaidból), különben az alapérték
            "pitLoss": boxveszteseg_ertek(self.beall, szoveg(si.mTrackName)),
            "sectors": [s for s in self.szektorhatar if s],
            "me": en or None,
            "_extra": {"phase": si.mGamePhase,
                       "startLight": int(si.mStartLight), "redLights": int(si.mNumRedLights),
                       "finishStatus": int(jv.mFinishStatus), "demo": getattr(self,"demo",False),
                       "garageSignals": None if getattr(self,"demo",False) or (self.beall.get("jatek") or "lmu")!="lmu" else
                           (bool(si.mInRealtime),bool(jv.mInGarageStall)), "sectorFlags": [int(si.mSectorFlag[i]) for i in range(3)],
                       "startIn": self.rajtig(si), "limiter": bool(t is not None and t.mSpeedLimiter == 1),
                       "blue": bool(jv.mFlag == 6), "session": si.mSession, "spot": self.spotter_adat(tel, t, sc, n, jv),
                       "mySector": {1: 1, 2: 2, 0: 3}.get(int(jv.mSector), 0), "gameMsgs": self.jatek_uzenetek(self.ext),
                       # a játék saját döntése a te autódról: 10 = sárga zászló alatt vagy (ugyanúgy autónként, mint a kék)
                       "lights": self.fenyszoro_adat(t, sc, n, jv),
                       "myPhase": int(jv.mIndividualPhase), "myRawSector": int(jv.mSector), "yellowState": int(si.mYellowFlagState),
                       "lap": int(jv.mTotalLaps), "lapDist": round(float(jv.mLapDist), 1),
                       "streamMsgs": self.stream_sorok(self.stream)},
        }
        if self.palya and self.palya_valtozott and time.time() - self.palya_valtozott > 15:
            # a kész rajzot is pontosítjuk: az új tiszta áthaladások mediánja (15 mp-enként, mentéssel)
            self.palya = [self.racs[k] for k in sorted(self.racs)]
            self.palya_valtozott = 0.0
            self._ment()
        if kuld_nyomvonal:
            self.palya_most = (szoveg(si.mTrackName), round(hossz, 1))
            if len(self.racs) >= 10:
                self.terkep_pontok = (list(self.racs.values()), True)
            else:                    # még senki nem ment tiszta szakaszt: a boxban álló autók helye is jó közelítésnek
                self.terkep_pontok = ([[v.mPos.x, v.mPos.z, v.mLapDist] for v in (sc.mVehicles[i] for i in range(n))
                                       if 0 <= v.mLapDist < hossz and (v.mPos.x or v.mPos.z)], False)
        kesz = False
        if not self.palya and len(self.racs) >= 0.6 * nracs:
            ks = sorted(self.racs)
            maxres = max([b - a for a, b in zip(ks, ks[1:])] + [ks[0] + nracs - ks[-1]])
            kesz = len(self.racs) >= 0.97 * nracs or maxres <= 3
        if kesz:   # (majdnem) teljes -> kész, mentjük
            self.palya = [self.racs[k] for k in sorted(self.racs)]
            self.palya_valtozott = 0.0
            self._ment()
        szakasz = (szoveg(si.mTrackName), si.mSession)
        if szakasz != getattr(self, "szakasz", None):
            self.szakasz, self.idojaras = szakasz, []
        if not self.idojaras or si.mCurrentET - self.idojaras[-1]["t"] >= 15:
            self.idojaras.append({"t": round(si.mCurrentET), "air": round(si.mAmbientTemp, 1), "track": round(si.mTrackTemp, 1),
                                  "rain": round(si.mRaining, 3), "cloud": round(si.mDarkCloud, 3), "wet": round(si.mAvgPathWetness, 3)})
            self.idojaras = self.idojaras[-1500:]
        if en and hasattr(self, "serules_keres"):
            menet = (kulcs, int(si.mSession))
            dmg = en.get("damage") or {}
            self.serules_mem = dmg
            jel = (tuple(dmg.get("dent", [])), dmg.get("detached"), bool(jv.mInPits),
                   tuple((w["flat"], w["detached"]) for w in dmg.get("wheels", [])),
                   getattr(t, "mLastImpactET", 0) if dmg.get("impactMag", 0) >= 100 else 0)
            if menet != self.serules_menet:
                self.rest_pit=None
                self.setup_check.clear()
                self.setup_names=[]
                self.ve_backup=self.ve_session=None
                self.ve=-1.0
                self.garazs_rest=self.idojaras_rest=None
                self.allas_rest={}
                self.serules_menet = menet
                self.serules_rest = None
                self.serules_jel = None
            if jel != self.serules_jel:
                self.serules_jel = jel
                self.serules_keres.set()
        if en:
            pit=self.rest_pit
            if pit and pit[0]==self.serules_menet and time.monotonic()-pit[1]<75 and self.beall_serules():
                ki["_extra"]["pitRaw"]=pit[2]
            else:
                ki["_extra"]["pitRaw"]=None
        if kuld_nyomvonal:
            ki["weatherHist"] = self.idojaras
            ki["garageRest"] = self.garazs_rest
            ki["garageAge"] = round(time.time() - self.garazs_frissult) if getattr(self, "garazs_frissult", None) else None
            friss = (getattr(self, "serules_forras", None) == self.serules_menet and
                     time.monotonic() - getattr(self, "serules_ido", 0) < 75)
            ki["damageRest"] = self.szarny_figyel(self.serules_friss(en, autok), en) if friss else None
            ki["damageStamp"] = getattr(self, "serules_ido", 0) if friss else 0
            ki["sat"] = {"fit": MUHOLD.eredmeny, "state": MUHOLD.allapot} if MUHOLD is not None else None
            ki["weatherRest"] = self.idojaras_rest
            for nev, v, meddig in (("pitEstimate", self.box_becsles, 25), ("tyreStock", self.gumi_keszlet, 150)):
                ki[nev] = v[2] if v and v[0] == self.serules_menet and time.monotonic() - v[1] < meddig else None
            ki["trackPartial"] = False
            ki["trackGuide"] = None
            jt = self.jatek_terkep
            jt = jt[1] if jt and jt[0] == self.palya_most and not jt[1].rossz else None
            ki["pitLane"] = jt.adat["box"] if jt else []
            sajat = self.palya or (jt.palya if jt else None)   # a saját körökből mért rajz a pontosabb, addig a játéké
            if not sajat and jt:
                ki["trackGuide"] = [jt.korvonal]
            elif not sajat and MUHOLD is not None:
                # amíg a saját rajz nem kész: a teljes pálya körvonala az OpenStreetMap-ből, halványan alá
                try:
                    ki["trackGuide"] = MUHOLD.vezeto(szoveg(si.mTrackName), [self.racs[k] for k in sorted(self.racs)],
                                                     len(self.racs) / max(1, nracs))
                except Exception:
                    ki["trackGuide"] = None
            self.rajz_most = (szoveg(si.mTrackName), sajat)
            ki["placeNames"] = palyanevek.helyek(szoveg(si.mTrackName), sajat, hossz) if sajat else None
            if sajat:
                ki["track"] = sajat
                if MUHOLD is not None:
                    MUHOLD.frissit(szoveg(si.mTrackName), sajat)
            elif len(self.racs) > 5:
                # részleges rajz: ahol hiányzik egy szakasz, ott null -> a képernyő ott megszakítja a vonalat
                pts, elozo = [], None
                for k in sorted(self.racs):
                    if elozo is not None and k - elozo > 15:
                        pts.append(None)
                    pts.append(self.racs[k])
                    elozo = k
                ki["track"] = pts
                ki["trackPartial"] = True
            else:
                ki["track"] = None
            # a kijelzőkre ritkítva és pozíció nélkül megy (a sűrű, pozíciós nyom csak a gépen kell: archívum, coach)
            ki["lapTrace"] = [{k: v for k, v in m.items() if k not in ("x", "z")} for m in ritkit(self.kor_minta, 600)]
            ki["bestTrace"] = [{k: v for k, v in m.items() if k not in ("x", "z")} for m in ritkit(self.legjobb["minta"], 600)] if self.legjobb else []
        return ki

    @staticmethod
    def _ido_tavnal(minta, d):
        lo, hi = 0, len(minta) - 1
        if hi < 1:
            return 0.0
        if d <= minta[0]["d"]:
            return minta[0]["t"]
        if d >= minta[hi]["d"]:
            return minta[hi]["t"]
        while hi - lo > 1:
            m = (lo + hi) // 2
            if minta[m]["d"] <= d:
                lo = m
            else:
                hi = m
        a, b = minta[lo], minta[hi]
        f = (d - a["d"]) / max(1e-6, b["d"] - a["d"])
        return a["t"] + (b["t"] - a["t"]) * f

    def _mas_profil(self, vid, v, hossz, bent):
        """A többi autó sebességprofilja a pálya mentén (a játék pozíció-adataiból, kb. 5–10 Hz): a legjobb körükét
        megjegyezzük, hogy a coach kanyaronként össze tudjon vetni a leggyorsabbal (pedáladatot a játék nem ad róluk)."""
        P = self.__dict__.setdefault("mas_profilok", {})
        x = P.setdefault(vid, {"kor": v.mTotalLaps, "pontok": [], "box": bent, "legjobb": None, "legjobb_ido": 0.0})
        if v.mTotalLaps != x["kor"]:
            # kör vége: ha ez lett a legjobb köre, és a nyom teljes, eltesszük
            p = x["pontok"]
            teljes = len(p) > 40 and p[0][0] < hossz * 0.08 and p[-1][0] > hossz * 0.92 and not x["box"]
            if teljes and v.mLastLapTime > 0 and v.mBestLapTime > 0 and abs(v.mLastLapTime - v.mBestLapTime) < 0.05 \
                    and (not x["legjobb_ido"] or v.mBestLapTime < x["legjobb_ido"] - 0.001):
                x["legjobb"], x["legjobb_ido"] = p, v.mBestLapTime
            x["kor"], x["pontok"], x["box"] = v.mTotalLaps, [], bent
        x["box"] = x["box"] or bent
        d = v.mLapDist
        if 0 <= d < hossz and (not x["pontok"] or d > x["pontok"][-1][0] + 1):
            sp = math.sqrt(v.mLocalVel.x ** 2 + v.mLocalVel.y ** 2 + v.mLocalVel.z ** 2) * 3.6
            x["pontok"].append((round(d, 1), round(sp, 1)))

    def leggyorsabb_profil(self, osztaly_szerint, cls):
        """Az osztály leggyorsabb autójának legjobb köre (sebességprofil), a név / rajtszám / köridő mellé."""
        P = getattr(self, "mas_profilok", {})
        jelolt = [(x["legjobb_ido"], vid) for vid, x in P.items()
                  if x.get("legjobb") and (osztaly_szerint.get(vid) == cls)]
        if not jelolt:
            return None
        ido, vid = min(jelolt)
        return {"id": vid, "ido": ido, "pontok": P[vid]["legjobb"]}

    def legjobb_ellenoriz(self, jv):
        """A félretett kör akkor lehet új legjobb, ha a játék hivatalos köridejével egyezik (érvénytelen körnél a játék
        0-t ad, akkor nem). Legalább 1 mp-et várunk, hogy biztosan a friss hivatalos idő legyen előttünk."""
        u = getattr(self, "kor_utolag", None)
        if u and time.time() - u[1] >= 1.0:
            # a lezárt kör sorszáma a játék szerint (a körváltáskor az állásadat még a régi körszámot mutatta)
            if int(jv.mTotalLaps) > u[0]["n"]:
                u[0]["n"] = int(jv.mTotalLaps)
            self.kor_utolag = None
        j = getattr(self, "legjobb_jelolt", None)
        if not j:
            return
        eltelt = time.time() - j["ts"]
        if eltelt < 1.0:
            return
        hivatalos = float(jv.mLastLapTime)
        if hivatalos > 0 and abs(hivatalos - j["t"]) < 0.3:
            if not self.legjobb or hivatalos < self.legjobb["ido"] - 0.0005:
                self.legjobb = {"ido": hivatalos, "minta": j["minta"]}
                self._ment()
            self.legjobb_jelolt = None
        elif eltelt > 6.0:
            self.legjobb_jelolt = None          # érvénytelen kör, vagy nem egyezik az idő: nem legjobb

    def _fogyasztas(self, liter, tav, hossz, box):
        # Boxban az új tankolás után is együtt mozog a liter- és távolságreferencia.
        if box or self.uzema_kor_eleje is None or liter > self.uzema_kor_eleje:
            self.uzema_kor_eleje, self.uzema_ref_d = liter, tav
        if self.fogyasztasok:
            utolso = self.fogyasztasok[-3:]
            return sum(utolso) / len(utolso)
        megtett = tav - self.uzema_ref_d
        if not box and hossz > 0 and hossz * 0.3 < megtett <= hossz:
            return max(0, self.uzema_kor_eleje - liter) * hossz / megtett
        return 0

    def _kor_vege(self, jv, t, hossz):
        minta = self.kor_minta
        self.previous_invalid=bool(getattr(self,"invalid_lap",False))
        self.invalid_lap=False
        teljes = not self.previous_invalid and len(minta) > 50 and minta[0]["d"] < hossz * 0.05 and minta[-1]["d"] > hossz * 0.95
        korido = jv.mLastLapTime
        if teljes and not self.box_volt and not jv.mInPits:
            # a kör saját, mért ideje (a játék hivatalos ideje ilyenkor még az előző köré lehet)
            korido = minta[-1].get("t") or korido
            if self.uzema_kor_eleje is not None:
                fogy = self.uzema_kor_eleje - t.mFuel
                if 0 < fogy < 30:
                    self.fogyasztasok.append(fogy)
            # A játék hivatalos köridejét (és hogy érvényes-e) az állásadat csak a körváltás után néhány tized
            # másodperccel adja meg: addig itt még az előző köré látszik. Ezért a jelöltet félretesszük, és a
            # legjobb_ellenoriz() akkor dönt, amikor a hivatalos idő megérkezett és egyezik a kör mért idejével.
            if minta[-1].get("t", 0) > 5:
                self.legjobb_jelolt = {"t": minta[-1]["t"], "ts": time.time(),
                                       "minta": [{k: v for k, v in m.items() if k != "dlt"} for m in minta]}
        if len(minta) > 20:
            self.kor_archiv.append({"n": int(jv.mTotalLaps), "ido": round(korido, 3) if korido > 0 else None,
                                    "teljes": bool(teljes), "box": bool(self.box_volt),
                                    "ora": time.strftime("%H:%M"), "ts": time.time(),
                                    "minta": ritkit([{k: v for k, v in m.items() if k != "dlt"} for m in minta], 4000)})
            self.kor_archiv = self.kor_archiv[-80:]
            if len(self.kor_archiv) > 2:             # a régebbi körök tömörítve maradnak a memóriában
                threading.Thread(target=kor_tomorit, args=(self.kor_archiv[-3],), daemon=True).start()
            self.kor_utolag = (self.kor_archiv[-1], time.time())    # körszám a hivatalos adat megérkezése után
        self.palya_gyujt = []
        self.kor_minta = []
        self.box_volt = bool(jv.mInPits)
        self.uzema_kor_eleje = t.mFuel
        self.uzema_ref_d = 0.0


# ---------------------------------------------------------------------------
# Virtuális energia az LMU REST API-ból (ha elérhető). Legjobb igyekezet:
# a válaszban "virtual" + "energy" nevű 0..1 vagy 0..100 közti számot keres.
# ---------------------------------------------------------------------------
def ve_kereso(adat):
    talalt = []

    def jar(x, ut=""):
        if isinstance(x, dict):
            for k, v in x.items():
                jar(v, ut + "." + str(k))
        elif isinstance(x, list):
            for v in x[:50]:
                jar(v, ut)
        elif isinstance(x, (int, float)) and not isinstance(x, bool):
            u = ut.lower()
            field=re.sub("[^a-z]","",u.split(".")[-1])
            if field in ("virtualenergy","currentvirtualenergy","virtualenergyremaining","virtualenergypercent","virtualenergyfraction"):
                talalt.append(float(x))
    jar(adat)
    for v in talalt:
        if 0 <= v <= 1:
            return v
        if 1 < v <= 100:
            return v / 100
    return None


def rest_json(ut, idokorlat=1.5):
    with urllib.request.urlopen(REST_ALAP + ut, timeout=idokorlat) as r:
        nyers = r.read(400001)
    if len(nyers) > 400_000:
        return None
    return json.loads(nyers.decode("utf-8", errors="replace"),parse_constant=lambda v: None)


def _kulcs(d, *nevek):
    """Kis- és nagybetűtől független mezőkeresés egy REST-objektumban."""
    if not isinstance(d, dict):
        return None
    kisbetus = {str(k).lower(): v for k, v in d.items()}
    for n in nevek:
        if n.lower() in kisbetus and kisbetus[n.lower()] not in (None, ""):
            return kisbetus[n.lower()]
    return None


def allas_feldolgoz(v):
    """A /rest/watch/standings válaszából slot → rajtszám/csapat térkép. A 397 a játék helyőrzője, azt kihagyjuk."""
    sorok = v if isinstance(v, list) else (_kulcs(v, "standings", "vehicles", "entries") or [])
    ki = {}
    for e in sorok if isinstance(sorok, list) else []:
        szam = _kulcs(e, "carNumber", "vehicleNumber", "number")
        szam = str(szam).strip().lstrip("#") if szam is not None else ""
        if not re.fullmatch(r"\d{1,4}", szam) or szam == "397":
            szam = ""
        nev = _kulcs(e, "driverName", "name")
        adat = {"num": szam, "team": str(_kulcs(e, "fullTeamName", "teamName") or ""), "nev": str(nev or "")}
        slot = _kulcs(e, "slotID", "slotId", "id")
        if slot is not None:
            ki[("slot", str(slot))] = adat
        if nev:
            key = ("nev", str(nev))
            ki[key] = adat if key not in ki else None
        if str(_kulcs(e, "player", "isPlayer")).lower() in ("true", "1"):
            key = ("player", True)
            ki[key] = adat if key not in ki else None
    return ki


def garazs_kivonat(garazs):
    """A garázs-adatok rövid kivonata: aktív setup neve, mentetlen-e, és minden állítható érték (kulcs → szöveg)."""
    if not garazs:
        return None
    sm = garazs.get("/rest/garage/summary") or {}
    ov = ((garazs.get("/rest/garage/UIScreen/CarSetupOverview") or {}).get("carSetup") or {}).get("garageValues") or {}
    pg = garazs.get("/rest/garage/getPlayerGarageData") or {}
    ert = lambda d: {k: v.get("stringValue") for k, v in d.items() if isinstance(v, dict) and "stringValue" in v}
    return {"aktiv": sm.get("activeSetup") if isinstance(sm, dict) else None,
            "mentetlen": sm.get("unsavedChanges") if isinstance(sm, dict) else None,
            "attekintes": ert(ov), "jatekos": ert(pg)}


def garazs_valtozas(fd, garazs):
    """Ha a játék garázs-adatai megváltoztak, felírjuk (garazs_naplo.jsonl): így kiderül, mikor frissíti az LMU a
    beállítást (garázsban azonnal, kihajtáskor, vagy csak új szakasznál), és mi változott. A képernyő is megkapja,
    mikor frissült utoljára."""
    k = garazs_kivonat(garazs)
    if k is None:
        return
    lny = hashlib.sha1(json.dumps(k, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    elozo = getattr(fd, "garazs_kivonat", None)
    if lny == getattr(fd, "garazs_lenyomat", None):
        return
    fd.garazs_lenyomat = lny
    fd.garazs_frissult = time.time()
    valt = {}
    if elozo:
        for forras in ("attekintes", "jatekos"):
            for kulcs, v in (k.get(forras) or {}).items():
                if (elozo.get(forras) or {}).get(kulcs) != v:
                    valt[f"{forras}:{kulcs}"] = [(elozo.get(forras) or {}).get(kulcs), v]
    fd.garazs_kivonat = k
    try:
        bejegyzes = {"ido": time.strftime("%Y-%m-%d %H:%M:%S"), "aktiv": k["aktiv"], "mentetlen": k["mentetlen"],
                     "boxban": bool(getattr(fd, "utolso_boxban", None)), "palya_auto": fd.kulcs,
                     "valtozas": valt if elozo else "első minta", "ertekek": k["attekintes"] if not elozo else None}
        with open(os.path.join(adatmappa(), "garazs_naplo.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(bejegyzes, ensure_ascii=False) + "\n")
    except OSError:
        pass


def terkep_tick(fd,get):
    """A játék saját pályarajza és boxutcája: pályánként egyszer lekérjük, aztán az autók helyéhez igazítjuk."""
    most=fd.palya_most
    if not most or not most[0]:
        return
    if not fd.jatek_terkep or fd.jatek_terkep[0]!=most:
        if getattr(fd,"terkep_kert",None)!=most:
            fd.terkep_kert=most
            fd.terkep_proba=time.monotonic()+300
            for key in ("trackmap","tracklist","trackmap2"):
                fd.poll.due.pop(key,None)
                fd.poll.errors.pop(key,None)
        if time.monotonic()>fd.terkep_proba:   # 5 percen át nem jött használható rajz: marad a saját körökből tanult
            return
        adat=jatekterkep.elemez(get("trackmap","watch/trackmap",10),most[1])
        if not adat:                 # a futó menethez nem adta: a pályalistából, név és hossz alapján
            az=jatekterkep.valaszt(get("tracklist","race/track",30),*most)
            if az:
                adat=jatekterkep.elemez(get("trackmap2",f"race/track/{az}/trackmap",10,True),most[1])
        if adat and fd.palya_most==most:
            fd.jatek_terkep=(most,jatekterkep.Terkep(adat,most[1]))
            fd.terkep_ido=0
    if fd.jatek_terkep and fd.jatek_terkep[0]==most:
        terkep=fd.jatek_terkep[1]
        pontok,tiszta=fd.terkep_pontok
        if not terkep.biztos and not terkep.rossz and time.monotonic()-getattr(fd,"terkep_ido",0)>=3:
            fd.terkep_ido=time.monotonic()
            terkep.igazit(pontok,tiszta)


def rest_tick(fd):
    """Single writer for local HTTP snapshots. Never block the telemetry thread."""
    session=fd.serules_menet
    def active():
        return (session is not None and session==fd.serules_menet and
                (fd.beall.get("jatek") or "lmu")=="lmu" and time.monotonic()-fd.rest_beat<3)
    if not active():
        return
    if getattr(fd,"poll_session",None)!=session:
        fd.light_sample=None
        fd.poll_session=session
        fd.poll=lmu_live.Poll()
        fd.last_box=None
        fd.last_impact=-100
        fd.followup=None
    poll=fd.poll
    box=fd.rest_box
    if box!=fd.last_box:
        fd.last_box=box
        for key in ("overview","garage","summary"):
            poll.due.pop(key,None)
    def get(key,path,period,force=False):
        if not active():
            return
        result=poll.request(key,period,lambda:rest_json("/rest/"+path,1.2),force)
        if active():
            return result
    terkep_tick(fd,get)
    if getattr(fd,"rajt_var",False):                     # csak a rajt előtti percben kérdezzük
        info=get("start","watch/sessionInfo",3)
        if isinstance(info,dict):
            hatra=info.get("timeRemainingInGamePhase")
            fd.rajt_ido=((session,time.monotonic(),time.monotonic()+hatra)
                         if info.get("gamePhase")==0 and lmu_live.number(hatra,0,1800) else None)
    now=time.monotonic()
    if not fd.rest_has_ve:
        value=get("ve","strategy/usage",2)
        if value is not None:
            v=ve_kereso(value)
            fd.ve=v if lmu_live.number(v,0,1) else -1
            fd.ve_session=session
    if fd.beall_serules():
        force=(fd.serules_keres.is_set() or fd.rest_check.is_set()) and now-fd.last_impact>=2
        if force:
            if fd.serules_keres.is_set():
                fd.followup=now+1.5
            fd.serules_keres.clear()
            fd.rest_check.clear()
            fd.last_impact=now
        if fd.followup is not None and now>=fd.followup:
            force=True
            fd.followup=None
        raw=get("service","garage/UIScreen/RepairAndRefuel",60,force)
        if isinstance(raw,dict):
            stamp=poll.last["service"]
            fd.rest_pit=(session,stamp,raw)
            info=raw.get("fuelInfo")
            if isinstance(info,dict) and lmu_live.number(info.get("maxVirtualEnergy"),1) and lmu_live.number(info.get("currentVirtualEnergy"),0,info["maxVirtualEnergy"]):
                fd.ve_backup=(session,stamp,info["currentVirtualEnergy"]/info["maxVirtualEnergy"])
            w=raw.get("wearables")
            if isinstance(w,dict):
                fd.serules_rest=w
                fd.serules_ido=stamp
                fd.serules_forras=session
                try:
                    if not getattr(fd,"serules_minta_mentve",False):
                        with open(os.path.join(adatmappa(),"serules_minta.json"),"w",encoding="utf-8") as f:
                            json.dump(raw,f,ensure_ascii=False,indent=1)
                        fd.serules_minta_mentve=True
                    # a 18-as alkatrészlista megfejtéséhez ugyanebben a pillanatban a játék 8 zónája és kerékleválás-jelzése is
                    mem=serules_pillanat(getattr(fd,"serules_mem",None))
                    lny=json.dumps([w,mem],sort_keys=True)
                    if lny!=getattr(fd,"serules_utolso",None):
                        fd.serules_utolso=lny
                        path=os.path.join(adatmappa(),"serules_naplo.jsonl")
                        if not os.path.exists(path) or os.path.getsize(path)<2000000:
                            with open(path,"a",encoding="utf8") as f:
                                f.write(json.dumps(dict(ido=time.strftime("%Y-%m-%d %H:%M:%S"),w=w,mem=mem))+"\n")
                except OSError:
                    pass
    for nev,key,path,period,alakit in (("box_becsles","estimate","strategy/pitstop-estimate",2 if box else 10,boxadat.becsles),
                                       ("gumi_keszlet","tyres","garage/UIScreen/TireManagement",5 if box else 60,boxadat.gumik)):
        value=get(key,path,period)
        if value is not None:
            adat=alakit(value)
            setattr(fd,nev,(session,time.monotonic(),adat) if adat else None)
    if not active():
        return
    garage=dict(fd.garazs_rest or {})
    changed=False
    overview="/rest/garage/UIScreen/CarSetupOverview"
    previous=((garage.get(overview) or {}).get("currentWeather") or {}).get("lightLevel")
    fast=box or lmu_live.number(previous,0,.65)
    for name,path,period in (("overview","garage/UIScreen/CarSetupOverview",1 if fast else 12),
                             ("garage","garage/getPlayerGarageData",5 if box else 60),
                             ("summary","garage/summary",5 if box else 60)):
        value=get(name,path,period)
        if isinstance(value,dict):
            if name=="overview":
                level=(value.get("currentWeather") or {}).get("lightLevel")
                dusk=lmu_live.number(level,0,.65)
                fd.light_sample=(time.monotonic(),round(time.time(),3),4 if dusk or box else 16,value.get("currentWeather"))
                if dusk and not fast and poll.ms<=500:
                    poll.due[name]=time.monotonic()+1
            garage["/rest/"+path]=value
            changed=True
        elif time.monotonic()-poll.last.get(name,-1000)>max(30,period*2):
            changed=garage.pop("/rest/"+path,None) is not None or changed
    if changed and active():
        fd.garazs_rest=garage
        garazs_valtozas(fd,garage)
    if fd.setup_check.is_set():
        fd.setup_check.clear()
        saved=get("setups","garage/setup",5)
        if isinstance(saved,list):
            fd.setup_names=[r["name"][:100] for r in saved if isinstance(r,dict) and isinstance(r.get("name"),str)][:100]
    weather=get("weather","sessions/weather",30)
    if weather or time.monotonic()-poll.last.get("weather",-1000)>70:
        fd.idojaras_rest=weather
    generation = getattr(fd, "grid_generation", 0)
    if getattr(poll, "grid_generation", None) != generation:
        poll.grid_generation = generation
        poll.due.pop("grid", None)
    grid=get("grid","watch/standings",30)
    if generation != getattr(fd, "grid_generation", 0) or not active():
        return
    if now - poll.last.get("grid", -100) > 35:
        fd.allas_rest = {}
    if grid:
        fd.allas_rest=dict(allas_feldolgoz(grid), generation=generation, received=time.monotonic())
        fd.allas_minta=[{k:e.get(k) for k in ("slotID","carNumber","driverName","fullTeamName","vehicleName","vehicleFilename","player")}
                        for e in grid if isinstance(e,dict)] if isinstance(grid,list) else grid
    if active() and garage and grid and getattr(fd,"minta_mentve",None)!=session:
        with open(os.path.join(adatmappa(),"rest_minta.json"),"w",encoding="utf8") as f:
            json.dump(dict(palya_auto=fd.kulcs,garazs=garage,idojaras=fd.idojaras_rest,allas=fd.allas_minta),f,ensure_ascii=False,indent=1)
        fd.minta_mentve=session


def rest_szal(fd):
    while True:
        try:
            rest_tick(fd)
        except Exception as exc:
            fd.poll.failed+=1
            fd.poll.last_error=type(exc).__name__
        time.sleep(.25)


# ---------------------------------------------------------------------------
# Web + WebSocket szerver (csak a Python saját könyvtáraival)
# ---------------------------------------------------------------------------
class Allapot:
    def __init__(self):
        self.lock = threading.Lock()
        self.uzenet = json.dumps({"waiting": "Indulás…"})
        self.teljes = self.uzenet
        self.sorszam = 0


ALLAPOT = Allapot()


def ws_keret(adat: bytes) -> bytes:
    n = len(adat)
    if n < 126:
        fej = struct.pack("!BB", 0x81, n)
    elif n < 65536:
        fej = struct.pack("!BBH", 0x81, 126, n)
    else:
        fej = struct.pack("!BBQ", 0x81, 127, n)
    return fej + adat


class Kezelo(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _kuld(self, kod, tipus, adat):
        self.send_response(kod)
        self.send_header("Content-Type", tipus)
        self.send_header("Content-Length", str(len(adat)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","frame-ancestors 'none'; base-uri 'self'")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.end_headers()
        self.wfile.write(adat)

    def do_GET(self):
        if self._idegen_oldal():return self.send_error(403)
        ut = self.path.split("?", 1)[0]
        if ut == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            return self._websocket()
        if ut in ("/favicon.ico", "/rd.ico", "/rd.png"):
            png = ut.endswith(".png")
            with open(eroforras(os.path.join("web", "rd.png" if png else "rd.ico")), "rb") as f:
                return self._kuld(200, "image/png" if png else "image/x-icon", f.read())
        if ut == "/radio/library" and self._helyi() and MERNOK:
            if self.headers.get("Sec-Fetch-Site","same-origin") not in ("same-origin","none"):
                return self._kuld(403,"text/plain",b"local")
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            cursor = q.get("before",[""])[0]
            before = int(cursor) if re.fullmatch(r"[0-9]{1,18}",cursor) else 0
            result = MERNOK.library.snapshot(before,q.get("find",[""])[0][:80])
            result["locked"] = bool(os.environ.get("RACEDESK_PREVIEW"))
            result["knowledge"]=getattr(MERNOK,"kb_size",0)
            result["claudeReady"]=bool(MERNOK.api_kulcs())
            result["voiceReady"]=bool(HANG and HANG.kulcs() and HANG.aktiv())
            result["offline"] = bool(MERNOK.beall.get("radio_offline"))
            result["lapPack"]=lap_pack(HANG,MERNOK.nyelv) if HANG else None
            result["demo"]=bool(getattr(FD,"demo",True))
            result["safetyPack"] = safety_pack(HANG,MERNOK.nyelv) if HANG else None
            return self._kuld(200,"application/json",json.dumps(result).encode())
        if ut == "/edzo/history" and self._helyi() and MERNOK:
            q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            sid=q.get("sid",[""])[0]
            if not sid:
                result=edzo.sessions(MERNOK.archiv)
            elif sid.isascii() and sid.isdigit() and len(sid)<12:
                result=edzo.review(MERNOK.archiv,int(sid),q.get("lap",[""])[0])
            else:
                result={}
            return self._kuld(200,"application/json",json.dumps(result,ensure_ascii=False,allow_nan=False).encode())
        if ut == "/edzo" and self._helyi():
            with open(eroforras(os.path.join("web","edzo.html")),"rb") as f:
                return self._kuld(200, "text/html; charset=utf-8", f.read())
        if ut in ("/edzo.json","/edzo/iv.json") and self._helyi():
            trainer = getattr(MERNOK, "trainer", None)
            result = {}
            if trainer:
                if ut == "/edzo/iv.json":
                    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    result=trainer.select(q.get("lap",[""])[0])
                else:
                    result=dict(trainer.summary,strategyError=getattr(MERNOK,"strategy_error",None),safety=getattr(MERNOK,"_veszely",{}))
            return self._kuld(200, "application/json", json.dumps(result,ensure_ascii=False).encode())
        if ut == "/ping":
            return self._kuld(200, "text/plain; charset=utf-8", f"PITWALL {VERZIO} {socket.gethostname()}".encode())
        if ut.startswith("/archiv/") and MERNOK is not None and self._helyi():
            # archívum: keresés és visszanézés (csak olvasás, minden eszközről)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            A = MERNOK.archiv
            try:
                if ut == "/archiv/szurok":
                    ki = A.szurok()
                elif ut == "/archiv/lista":
                    ki = {"szakaszok": A.lista(q.get("palya", ""), q.get("auto", ""), q.get("szakasz", ""), q.get("q", ""),
                                               q.get("tol", ""), q.get("ig", ""))}
                elif ut == "/archiv/szakasz":
                    ki = A.szakasz_adat(int(q.get("id", 0))) or {}
                elif ut == "/archiv/nyom":
                    sz = (A.szakasz_adat(int(q.get("id", 0))) or {}).get("szakasz") or {}
                    ki = {"minta": A.nyom_olvas(int(q.get("id", 0)), int(q.get("kor", 0))), "palya": sz.get("palya")}
                elif ut == "/archiv/palya":
                    # az archív kör pályájának rajza (ha más pályán jársz most, mint ahol a kört mentetted)
                    sid = int(q.get("id", 0))
                    sz = (A.szakasz_adat(sid) or {}).get("szakasz") or {}
                    ki = archiv_palyarajz(sz.get("palya") or "", A.nyom_olvas(sid, int(q.get("kor", 0) or 0)) if q.get("kor") else None)
                else:
                    return self._kuld(404, "text/plain", b"nincs")
            except (ValueError, TypeError):
                return self._kuld(400, "application/json", b'{"ok":false}')
            return self._kuld(200, "application/json", json.dumps(ki, ensure_ascii=False, separators=(",", ":")).encode())
        if ut == "/tele/korok":
            # a Telemetria fül kör- és referencia-választója
            fd = FD
            ki = {"korok": [], "legjobb": None}
            if fd is not None:
                ki["korok"] = [{k: v for k, v in a.items() if k not in ("minta", "csomag")} for a in list(fd.kor_archiv)]
                if fd.legjobb:
                    ki["legjobb"] = {"ido": fd.legjobb["ido"]}
            return self._kuld(200, "application/json", json.dumps(ki).encode())
        if ut == "/tele/kor":
            fd = FD
            n = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("n") or [""])[0]
            minta = None
            if fd is not None:
                if n == "best" and fd.legjobb:
                    minta = ritkit(fd.legjobb["minta"], 2500)
                else:
                    minta = next((kor_minta(a) for a in reversed(fd.kor_archiv) if str(a["n"]) == n), None)
            if minta is None:
                return self._kuld(404, "application/json", b'{"minta":null}')
            return self._kuld(200, "application/json", json.dumps({"minta": minta}, separators=(",", ":")).encode())
        if ut == "/allapot.json":
            with ALLAPOT.lock:
                adat = ALLAPOT.teljes.encode()
            return self._kuld(200, "application/json; charset=utf-8", adat)
        if re.fullmatch(r"/auto_[a-z0-9_]+\.png", ut):          # beépített autóképek (sérülés-ábra)
            f = eroforras(os.path.join("web", ut[1:]))
            if os.path.exists(f):
                with open(f, "rb") as fh:
                    return self._kuld(200, "image/png", fh.read())
        if ut == "/auto3d.js":          # forgatható 3D-s autó
            with open(eroforras(os.path.join("web", "auto3d.js")), "rb") as f:
                return self._kuld(200, "text/javascript; charset=utf-8", f.read())
        if ut in ("/", "/index.html"):
            with open(eroforras(os.path.join("web", "index.html")), "rb") as f:
                return self._kuld(200, "text/html; charset=utf-8", f.read())
        if ut == "/tts" and HANG is not None and MERNOK is not None and self._helyi():
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            ny = "en" if q.get("l", ["hu"])[0] == "en" else "hu"
            szoveg, hang, m = None, None, None
            if q.get("proba"):
                szoveg = "Radio check. Loud and clear." if ny == "en" else "Rádiópróba. Tisztán hallak."
                v = q.get("v", [""])[0]
                if v and any(h["id"] == v for h in HANG.hangok):      # csak a fiók saját hangjai
                    hang = v
            else:
                try:
                    mid = int(q.get("id", ["-1"])[0])
                except ValueError:
                    mid = -1
                m = next((u for u in MERNOK.uzenetek if u["id"] == mid), None)   # csak létező rádióüzenetet mondunk ki
                if m:
                    szoveg = radio_hang(m, ny)
                    hang = HANG.hang_id("spotter" if m.get("kind") == "spot" else "mernok")
            varj = 12
            if m and m["kind"] in ("traffic", "spot", "flag") and not m.get("liveFlag"):
                ttl=4 if m.get("code")=="sp_spin" else {"traffic": 1, "spot": 1.5, "flag": 5}[m["kind"]]
                varj=min(varj,m["t"]+ttl-time.time())
            if q.get("clips") and m and ny=="hu" and HANG.ket_hang():
                # versenyigazgató / versenymérnök kész felvételekből: azonnal szól, kulcs és internet nélkül is
                # ami nincs a csomagban (pl. „7 másodperces időbüntetés”), azt a beszélő hangján élőben pótoljuk
                try:
                    darabok = HANG.csomag.darabok(m, getattr(MERNOK,"_my_number",""), szoveg)
                    hang = HANG.hang_id(HANG.csomag.szerep(m))
                except Exception:
                    darabok = []
                hatar = time.monotonic()+varj
                audio, effekt = [], []
                for szerep, resz, _, kesz in darabok:
                    effekt.append(kesz is None)          # az élőben készült darabra a lejátszó teszi rá a rádióeffektet
                    if kesz is None:
                        marad = hatar-time.monotonic()
                        f = HANG.fajl(resz, ny, HANG.hang_id(szerep), marad, m.get("priority",2)) if marad>0 else None
                        if not f:
                            break
                        with open(f,"rb") as fajl_:
                            kesz = fajl_.read()
                    audio.append(base64.b64encode(kesz).decode("ascii"))
                if audio and len(audio)==len(darabok):
                    return self._kuld(200,"application/json",json.dumps(dict(audio=audio,gaps=[d[2] for d in darabok],fx=effekt)).encode())
            if q.get("clips") and m:
                if ny=="hu" and m.get("code") in ("lap","pb") and hang:
                    import korhang, radiotar
                    text=m.get("hu") or szoveg
                    choices=[korhang.compose(text,m["code"])]
                    if HANG.beall.get("radio_offline"):
                        old=radiotar.fragments(m,ny)
                        choices.extend([[(word,260) for word in old],[(text,0)]])
                        choices.extend(korhang.reserve(text,m["code"]))
                    for pieces in choices:
                        paths=[HANG._kulcs_fajl(word,ny,hang) for word,_ in pieces]
                        if not paths or not all(os.path.isfile(f) and os.path.getsize(f)>500 for f in paths):
                            continue
                        audio,effekt=[],[]
                        for path in paths:
                            with open(path,"rb") as f:
                                adat=f.read()
                            audio.append(base64.b64encode(adat).decode("ascii"))
                            effekt.append(not HANG.kesz_felvetel(adat))
                        payload=dict(audio=audio,gaps=[gap for _,gap in pieces],fx=effekt)
                        return self._kuld(200,"application/json",json.dumps(payload).encode())
                if m.get("code")=="multi_yellow":
                    # Use already available sector clips. No delay waiting for a new combination.
                    m = dict(m,groupAudio=[getattr(MERNOK.T("sector_yellow",s=i),ny) for i in m["sectors"]])
                # Prefer a matching cached urgent message, including the previous full recording.
                paths = cached_alert(HANG,m,ny,hang,szoveg) if varj>0 else []
                if not paths:
                    paths = HANG.clips(m,szoveg,ny,hang,varj)
                if len(paths)>1:
                    clips,effekt = [],[]
                    for path in paths:
                        with open(path,"rb") as f:
                            adat = f.read()
                        clips.append(base64.b64encode(adat).decode("ascii"))
                        effekt.append(not HANG.kesz_felvetel(adat))
                    return self._kuld(200,"application/json",json.dumps(dict(audio=clips,fx=effekt)).encode())
                fajl = paths[0] if paths else None
            else:
                fajl = HANG.fajl(szoveg, ny, hang, varj, (m or {}).get("priority", 2)) if szoveg and varj > 0 else None
            if not fajl:
                return self._kuld(503, "text/plain", b"nincs hang")
            with open(fajl, "rb") as f:
                adat = f.read()
            if q.get("fx") and not HANG.kesz_felvetel(adat):
                return self._kuld(200, "application/json", json.dumps(dict(audio=[base64.b64encode(adat).decode("ascii")], gaps=[0], fx=[True])).encode())
            return self._kuld(200, "audio/mpeg", adat)
        if (ut.startswith("/muhold/") or ut.startswith("/terkep/")) and MUHOLD is not None:
            try:
                fajta = "terkep" if ut.startswith("/terkep/") else "muhold"
                z, x, y = (int(v) for v in ut[len("/muhold/"):].replace(".jpg", "").split("/"))
                adat = MUHOLD.csempe(z, x, y, fajta)
            except Exception:
                adat = None
            if not adat:
                return self._kuld(404, "text/plain", b"nincs")
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(adat)))
            self.send_header("Cache-Control", "max-age=604800")
            self.end_headers()
            self.wfile.write(adat)
            return
        if ut == "/tts/hangok" and HANG is not None:
            if not self._helyi():
                return self._kuld(403, "text/plain", b"csak a gepen")
            # újraindítás után a lista üres (csak kulcsmentéskor töltődött): ha van kulcs, most lekérjük
            if not HANG.hangok and HANG.kulcs() and not HANG.beall.get("radio_offline") \
                    and time.monotonic() - getattr(HANG, "_lista_kert", -99) > 20:
                HANG._lista_kert = time.monotonic()
                HANG.hangok_frissit()
            return self._kuld(200, "application/json", json.dumps({"voices": HANG.hangok, "voice": HANG.hang_id("mernok"),
                                                                   "spotter": HANG.hang_id("spotter"), "igazgato": HANG.hang_id("igazgato"),
                                                                   "elo": HANG.elo(), "err": HANG.hiba}, ensure_ascii=False).encode())
        if ut == "/lmutele/lista":
            # az LMU saját telemetriafájljai (menetenként egy .duckdb) – csak a gépen
            if not self._helyi():
                return self._kuld(403, "text/plain", b"csak a gepen")
            try:
                ki = lmu_telemetria.lista(adat_beall())
            except Exception as e:
                ki = {"ok": False, "err": "hiba", "reszlet": str(e)[:200]}
            return self._kuld(200, "application/json", json.dumps(ki, ensure_ascii=False).encode())
        if ut == "/frissites/allapot" and FRISSITO is not None:
            if not self._helyi():
                return self._kuld(403, "text/plain", b"csak a gepen")
            return self._kuld(200, "application/json", json.dumps(FRISSITO.adatok()).encode())
        if ut == "/helyi":   # ez a gép-e a kérő (csak itt lehet API-kulcsot beírni)
            ki = {"helyi": self._helyi()}
            if ki["helyi"] and MERNOK is not None:      # a játékválasztó jelenlegi értéke (csak a gépnek)
                ki["lights_ocr"] = MERNOK.beall.get("lights_ocr",True)
                ki["jatek"] = MERNOK.beall.get("jatek") or "lmu"
                ki["gt7_ip"] = MERNOK.beall.get("gt7_ip") or ""
                ki["kulcs_anthropic"] = bool(MERNOK.api_kulcs())   # csak az, hogy van-e
                ki["kulcs_eleven"] = bool(HANG and HANG.kulcs())
                ki["udvozles_kesz"] = bool(MERNOK.beall.get("udvozles_kesz"))
                ki["verzio"] = VERZIO
                ki["demo"]=bool(getattr(FD,"demo",True))
                ki["preview"]=bool(os.environ.get("RACEDESK_PREVIEW"))
            return self._kuld(200, "application/json", json.dumps(ki).encode())
        if ut == "/favicon.ico":
            return self._kuld(204, "image/x-icon", b"")
        self._kuld(404, "text/plain", b"nincs ilyen")

    def _idegen_oldal(self):
        """Igaz, ha a kérést egy másik weboldal küldi a pilóta böngészőjéből (a saját felület és az appok nem ilyenek)."""
        host=self.headers.get("Host","").lower()
        port=self.server.server_port
        if host not in (f"127.0.0.1:{port}",f"localhost:{port}"):return True
        origin=self.headers.get("Origin")
        site=self.headers.get("Sec-Fetch-Site")
        if self.headers.get("Upgrade","").lower()=="websocket" and not origin and site:return True
        return (origin is not None and origin.lower()!="http://"+host) or site not in (None,"same-origin","none")

    def do_POST(self):
        ut = self.path.split("?", 1)[0]
        if self._idegen_oldal():
            self.close_connection = True
            return self._kuld(403, "application/json", b'{"ok":false}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 8_000_000:   # hibás vagy túl nagy kérés: ne olvassunk a kapcsolatból
            self.close_connection = True
            return self._kuld(400, "application/json", b'{"ok":false}')
        if ut=="/live-pair":
            import live_panel
            return live_panel.handle(self,n)
        if ut=="/hud" and self.client_address[0] in ("127.0.0.1","::1","::ffff:127.0.0.1"):
            if self.headers.get("Sec-Fetch-Site")!="same-origin" or not 0<n<=512 or self.headers.get_content_type()!="application/json":
                return self._kuld(400,"application/json",b'{"ok":false}')
            try:
                data=json.loads(self.rfile.read(n))
                action=data.get("action")
                ok=True
                if action=="anchor":
                    ok=hud_anchor(str(data.get("token")),int(data.get("chrome",0)))
                elif action in ("hud_left","hud_right") and RADIO and RADIO.joy and not RADIO.felvesz:
                    RADIO.hud_info=""
                    RADIO.tanit(cel=action)
                elif action=="reset" and RADIO:
                    RADIO.tanit_eddig=0
                    RADIO.beall.pop("hud_left",None)
                    RADIO.beall.pop("hud_right",None)
                    ok=beallitas_ment(RADIO.beall)
                    RADIO.hud_info=""
                else:
                    ok=False
            except (ValueError,TypeError,AttributeError,OSError):
                ok=False
            return self._kuld(200,"application/json",json.dumps(dict(ok=ok)).encode())
        if ut in ("/radio/prepare","/lights/mark","/edzo/stops","/edzo/turns","/edzo/service","/edzo/setups") and (self.headers.get("Sec-Fetch-Site","same-origin")!="same-origin" or not 0<n<=131072 or self.headers.get_content_type()!="application/json"):
            return self._kuld(400,"application/json",b'{"ok":false}')
        if ut == "/mernok/hang" and self._helyi():
            # rádió gombnyomásra: a felvett hang → szöveg (ElevenLabs) → üzenet a mérnöknek
            if n <= 0 or n > 8_000_000:
                return self._kuld(400, "application/json", b'{"ok":false,"err":"meret"}')
            nyers = self.rfile.read(n)
            nyelv = "en" if "l=en" in (self.path.split("?", 1) + [""])[1] else "hu"
            try:
                if HANG is None:
                    raise RuntimeError("nincs hangmodul")
                szoveg_ = HANG.atir(nyers, self.headers.get("Content-Type", ""), nyelv)
            except Exception as e:
                return self._kuld(200, "application/json", json.dumps({"ok": False, "err": str(e)[:200]}, ensure_ascii=False).encode())
            if szoveg_ and MERNOK is not None:
                MERNOK.pilota_uzenet(szoveg_, "radio")
            return self._kuld(200, "application/json", json.dumps({"ok": bool(szoveg_), "szoveg": szoveg_}, ensure_ascii=False).encode())
        try:
            adat = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
        except (ValueError, RecursionError):
            adat = {}
        if not isinstance(adat, dict):   # minden végpont objektumot vár; a lista/null eddig megszakította a kapcsolatot
            adat = {}
        if ut=="/radio/prepare" and self._helyi() and MERNOK and HANG:
            if (self.headers.get("Sec-Fetch-Site")!="same-origin" or not isinstance(adat,dict)
                    or getattr(FD,"demo",True) or MERNOK.beall.get("radio_offline")
                    or not HANG.kulcs() or not HANG.aktiv()):
                return self._kuld(403,"application/json",b'{"ok":false}')
            lang=MERNOK.nyelv
            voice=HANG.hang_id()
            laps=adat.get("kind")=="laps"
            if laps and (adat.get("voice")!=voice or os.environ.get("RACEDESK_PREVIEW")):
                return self._kuld(409,"application/json",b'{"ok":false}')
            pack=lap_pack(HANG,lang) if laps else safety_pack(HANG,lang)
            if not pack or not pack["missing"] or adat.get("approved")!=pack["missing"]:
                return self._kuld(409,"application/json",b'{"ok":false}')
            HANG.elore([(line,lang) for line in pack["missing"]],voice)
            return self._kuld(200,"application/json",b'{"ok":true}')
        if ut=="/lights/mark" and self._helyi() and MERNOK:
            ok=MERNOK.mark_light()
            return self._kuld(200,"application/json",json.dumps({"ok":ok}).encode())
        if ut in ("/edzo/service","/edzo/setups") and self._helyi() and FD and MERNOK and isinstance(adat,dict):
            trainer=getattr(MERNOK,"trainer",None)
            if trainer and trainer.sid==adat.get("session") and (ut=="/edzo/setups" or FD.beall_serules()) and time.monotonic()-FD.rest_beat<3 and not getattr(FD,"demo",False):
                (FD.setup_check if ut=="/edzo/setups" else FD.rest_check).set()
                return self._kuld(200,"application/json",b'{"ok":true}')
            return self._kuld(400,"application/json",b'{"ok":false}')
        if ut == "/edzo/turns" and self._helyi() and MERNOK and isinstance(adat, dict):
            trainer = getattr(MERNOK, "trainer", None)
            valid = trainer and trainer.sid==adat.get("session") and trainer.import_turns(adat.get("data"))
            return self._kuld(200 if valid else 400, "application/json", b'{"ok":true}' if valid else b'{"ok":false}')
        if ut == "/edzo/stops" and self._helyi() and MERNOK and isinstance(adat, dict):
            required = adat.get("remaining")
            if ("remaining" not in adat or not getattr(MERNOK,"trainer",None) or MERNOK.trainer.mode != "race"
                    or adat.get("session") != MERNOK.trainer.sid
                    or (required is not None and (type(required) is not int or not 0 <= required <= 20))):
                return self._kuld(400, "application/json", b'{"ok":false}')
            MERNOK.required_stops = required
            MERNOK.strat = None
            MERNOK._terv_ido = 0
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/radio/naplo" and self._helyi() and MERNOK and isinstance(adat, dict):
            status = adat.get("status")
            if status in ("muted", "ready", "requested", "playing", "ended", "expired", "obsolete", "paused", "resumed",
                          "interrupted", "cancelled", "timeout", "error", "unavailable", "duplicate", "superseded"):
                m = next((x for x in MERNOK.uzenetek if x["id"] == adat.get("id")), None)
                if m:
                    MERNOK.radio_naplo(m, status)
            return self._kuld(200, "application/json", b'{}')
        if ut == "/radio/tanit" and self._helyi() and RADIO is not None:
            # a következő megnyomott kormánygomb lesz a rádiógomb (15 mp-ig vár)
            if RADIO.joy is None:
                return self._kuld(200, "application/json", json.dumps({"ok": False, "err": RADIO.hiba}, ensure_ascii=False).encode())
            RADIO.tanit(cel="hang_gomb" if adat.get("cel") == "hang" else "radio_gomb")
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/radio/torol" and self._helyi() and RADIO is not None:
            RADIO.beall.pop("hang_gomb" if adat.get("cel") == "hang" else "radio_gomb", None)
            if adat.get("cel") == "hang":
                RADIO.nemit = False                          # gomb nélkül ne maradjon némítva
            beallitas_ment(RADIO.beall)
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/palya/rajz_ujra" and self._helyi() and FD is not None:
            # a pályarajz újrakezdése (csak a gépről): a következő tiszta körökből újra épül
            FD.palya_ujra()
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/palya/kanyarnev" and self._helyi() and MERNOK is not None:
            # kanyar elnevezése a gépen (a pálya mentén a helyéhez kötve; üres név törli)
            st = getattr(MERNOK, "utolso_allapot", None)
            hossz = (st or {}).get("trackLen") or (MERNOK.palya_info or {}).get("hossz") or 0
            palya = (MERNOK.palya_info or {}).get("palya") or ((st or {}).get("session") or {}).get("track")
            try:
                d = float(adat.get("d"))
            except (TypeError, ValueError):
                return self._kuld(400, "application/json", b'{"ok":false}')
            if not palya or not hossz:
                return self._kuld(409, "application/json", b'{"ok":false}')
            MERNOK.knev.kezi(palya, d, str(adat.get("nev", "")), hossz)
            if st:
                MERNOK.palya_frissit(st, True)
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/frissites/ellenoriz" and FRISSITO is not None and self._helyi():
            try:
                if os.environ.get("RACEDESK_PREVIEW") and not getattr(FD,"demo",True) and "-rc." in VERZIO:
                    import rc9
                    ki=rc9.check_release(VERZIO)
                else:
                    ki = FRISSITO.ellenoriz()
            except Exception as e:
                ki = dict(FRISSITO.adatok(), hiba=f"Nem sikerült ellenőrizni: {e}"[:200])
            return self._kuld(200, "application/json", json.dumps(ki).encode())
        if ut == "/leallit" and self._helyi():
            # egy újabb (frissített) példány kéri, hogy ez a régi adja át a helyét
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/frissites/indit" and FRISSITO is not None and self._helyi():
            # a megváltozott fájlok letöltése (háttérben), utána a program újraindul az új változattal
            threading.Thread(target=FRISSITO.frissit, daemon=True).start()
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/hang/gazda" and MERNOK is not None and self._helyi():
            # a gépen egyszerre csak egy ablak beszél: amelyik utoljára kattintást / billentyűt kapott (vagy épp megnyílt)
            MERNOK.hang_gazda = str(adat.get("id") or "")[:40]
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/radio/nemit" and RADIO is not None and self._helyi():
            # a kormánygombbal elnémított hang visszakapcsolása (csak a gépről)
            RADIO.nemit = bool(adat.get("nemit"))
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/mernok/uzenet" and self._helyi():
            # írásos üzenet a mérnöknek (csak a gépről)
            szoveg_ = str(adat.get("szoveg", "")).strip()[:500]
            if not szoveg_ or MERNOK is None:
                return self._kuld(400, "application/json", b'{"ok":false}')
            MERNOK.pilota_uzenet(szoveg_, "irasos")
            return self._kuld(200, "application/json", b'{"ok":true}')
        if ut == "/telemetria/ment" and self._helyi():
            # a legjobb kör telemetriája CSV-be és JSON-ba (csak a PC-ről): RaceDesk_adatok/telemetria
            fd = FD
            if fd is None or not fd.legjobb or not fd.legjobb.get("minta"):
                return self._kuld(200, "application/json", json.dumps({"ok": False, "err": "nincs"}).encode())
            mappa = os.path.join(adatmappa(), "telemetria")
            os.makedirs(mappa, exist_ok=True)
            ido = fd.legjobb["ido"]
            nev = f"{time.strftime('%Y-%m-%d_%H%M')}_{re.sub(r'[^\w\-]+', '_', fd.kulcs or 'palya')[:60]}_{int(ido // 60)}-{ido % 60:06.3f}".replace(".", "_")
            minta = fd.legjobb["minta"]
            oszlopok = sorted({k for m in minta for k in m}, key=lambda k: (k != "d", k))
            with open(os.path.join(mappa, nev + ".csv"), "w", encoding="utf-8", newline="") as f:
                f.write(";".join(oszlopok) + "\n")
                for m in minta:
                    f.write(";".join("" if m.get(k) is None else str(m.get(k)) for k in oszlopok) + "\n")
            with open(os.path.join(mappa, nev + ".json"), "w", encoding="utf-8") as f:
                json.dump({"palya_auto": fd.kulcs, "korido_s": ido, "mentve": time.strftime("%Y-%m-%d %H:%M:%S"), "minta": minta}, f, ensure_ascii=False)
            return self._kuld(200, "application/json", json.dumps({"ok": True, "fajl": nev + ".csv", "mappa": mappa}, ensure_ascii=False).encode())
        if ut == "/lmutele/export" and self._helyi():
            # a kiválasztott LMU-menet becsomagolása .zip-be (Letöltések\RaceDesk telemetria), majd a Fájlkezelő megnyitása
            try:
                ki = lmu_telemetria.export(str(adat.get("nev") or ""), adat_beall())
                if ki.get("ok") and adat.get("mutat", True):
                    lmu_telemetria.mutat(ki["fajl"])
            except Exception as e:
                ki = {"ok": False, "err": "hiba", "reszlet": str(e)[:200]}
            return self._kuld(200, "application/json", json.dumps(ki, ensure_ascii=False).encode())
        if ut == "/mernok/elemzes" and MERNOK is not None:
            ok = MERNOK.kiertekeles_kerese("kérés")
            return self._kuld(200, "application/json", json.dumps({"ok": ok, "err": MERNOK.kiertekeles.get("err")}).encode())
        if ut == "/beallitas" and MERNOK is not None:
            if not isinstance(adat,dict) or self.headers.get("Sec-Fetch-Site","same-origin") not in ("same-origin","none"):
                return self._kuld(403,"application/json",b'{"ok":false}')
            b = dict(MERNOK.beall)
            if os.environ.get("RACEDESK_PREVIEW"):
                for key in ("radio_offline", "elevenlabs_api_kulcs", "anthropic_api_kulcs"):
                    adat.pop(key,None)
            if self._helyi() and isinstance(adat.get("radio_offline"),bool) and self.headers.get("Sec-Fetch-Site","same-origin")=="same-origin":
                b["radio_offline"] = adat["radio_offline"]
            if self._helyi() and self.headers.get("Sec-Fetch-Site")=="same-origin" and isinstance(adat.get("lights_ocr"),bool):
                b["lights_ocr"]=adat["lights_ocr"]
            if adat.get("nyelv") in ("hu", "en"):
                b["nyelv"] = adat["nyelv"]
            if "mernok_hang" in adat:
                b["mernok_hang"] = bool(adat["mernok_hang"])
            # API-kulcsot csak erről a gépről lehet beállítani
            if self._helyi() and "elevenlabs_hang_spotter" in adat:
                b["elevenlabs_hang_spotter"] = str(adat["elevenlabs_hang_spotter"]).strip()
            if self._helyi() and "elevenlabs_hang_igazgato" in adat:
                b["elevenlabs_hang_igazgato"] = str(adat["elevenlabs_hang_igazgato"]).strip()
            if self._helyi() and isinstance(adat.get("elo_hang"),bool):
                b["elo_hang"] = adat["elo_hang"]

            if self._helyi() and ("elevenlabs_api_kulcs" in adat or "elevenlabs_hang" in adat):
                if "elevenlabs_api_kulcs" in adat:
                    b["elevenlabs_api_kulcs"] = str(adat["elevenlabs_api_kulcs"]).strip()
                if "elevenlabs_hang" in adat:
                    b["elevenlabs_hang"] = str(adat["elevenlabs_hang"]).strip()
            if "udvozles_kesz" in adat and self._helyi():
                b["udvozles_kesz"] = bool(adat["udvozles_kesz"])
            if "jatek" in adat and self._helyi() and adat["jatek"] in JATEKOK:     # játékválasztás csak a gépről
                b["jatek"] = adat["jatek"]
            if "gt7_ip" in adat and self._helyi():
                ip = str(adat["gt7_ip"]).strip()
                if ip == "" or re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
                    b["gt7_ip"] = ip
            if "anthropic_api_kulcs" in adat and self._helyi():
                b["anthropic_api_kulcs"] = str(adat["anthropic_api_kulcs"]).strip()
            if not beallitas_ment(b):
                return self._kuld(500,"application/json",b'{"ok":false}')
            MERNOK.beall.update(b)
            if not getattr(FD,"demo",True) and self._helyi() and self.headers.get("Sec-Fetch-Site")=="same-origin":
                if adat.get("prepare_laps") is True and b.get("elevenlabs_api_kulcs") and not b.get("radio_offline"):
                    threading.Thread(target=hang_elokeszit,args=(True,),daemon=True).start()
                elif b.get("hang_elotoltes") and ("elevenlabs_api_kulcs" in adat or "elevenlabs_hang" in adat):
                    threading.Thread(target=hang_elokeszit,daemon=True).start()
            return self._kuld(200, "application/json", json.dumps({"ok": True}).encode())
        self._kuld(404, "text/plain", b"nincs ilyen")

    def _helyi(self):
        ip = self.client_address[0]
        if ip.startswith("::ffff:"):
            ip = ip[7:]
        return ip in (["127.0.0.1", "::1"] + helyi_ipk())

    def _websocket(self):
        kulcs = self.headers.get("Sec-WebSocket-Key", "")
        valasz = base64.b64encode(hashlib.sha1((kulcs + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", valasz)
        self.end_headers()
        self.wfile.flush()
        self.connection.settimeout(10)
        utolso = -1
        elso = True
        helyi = self._helyi()
        if helyi:
            GEP_ABLAK.be()
        irt = time.time()
        try:
            while True:
                with ALLAPOT.lock:
                    sz = ALLAPOT.sorszam
                    adat = (ALLAPOT.teljes if elso else ALLAPOT.uzenet).encode()
                if sz != utolso:
                    self.wfile.write(ws_keret(adat))
                    self.wfile.flush()
                    utolso, elso, irt = sz, False, time.time()
                elif time.time() - irt > 4:          # ping: így derül ki, ha az ablakot bezárták
                    self.wfile.write(b"\x89\x00")
                    self.wfile.flush()
                    irt = time.time()
                time.sleep(0.03)
        except (OSError, ValueError):
            pass
        finally:
            if helyi:
                GEP_ABLAK.ki()
        self.close_connection = True


class GepAblak:
    """A telepített változat ablak nélkül (fekete konzol nélkül) fut: akkor lép ki, ha a gépen megnyitott boxfal-ablakot
    bezárják. Ha volt már a gépről kapcsolódó ablak, és 20 másodpercig egy sincs (újratöltésnél csak egy pillanatra
    szakad meg), a program leáll."""
    def __init__(self):
        self.lock = threading.Lock()
        self.db = 0
        self.volt = False
        self.utoljara = time.time()

    def be(self):
        with self.lock:
            self.db += 1
            self.volt = True

    def ki(self):
        with self.lock:
            self.db = max(0, self.db - 1)
            self.utoljara = time.time()

    def figyel(self, varakozas=20.0):
        while True:
            time.sleep(2)
            with self.lock:
                if self.db > 0:
                    self.utoljara = time.time()
                    continue
                lejart = self.volt and time.time() - self.utoljara > varakozas
            if lejart:
                print("  A boxfal ablakát bezárták – a program leáll.")
                try:
                    if MERNOK is not None and hasattr(MERNOK, "leall"):
                        MERNOK.leall()
                except Exception:
                    pass
                os._exit(0)


GEP_ABLAK = GepAblak()


def helyi_ipk():
    ipk = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.0.1", 9))
        ipk.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ipk.add(i[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ipk if not ip.startswith("127."))


# ---------------------------------------------------------------------------
# Fő ciklus
# ---------------------------------------------------------------------------
MERNOK = None
FRISSITO = None
HANG = None
MUHOLD = None
RADIO = None       # kormány rádiógomb (KormanyRadio)
FD = None          # a futó Feldolgozo (a legjobb kör mentéséhez)


FORGALOM = {"hu": "Gyorsabb autó közeledik mögötted.", "en": "Faster car approaching from behind."}


def vehicle_identity(garage,vehicle,category):
    """Match the player's car before using a potentially stale REST snapshot."""
    out=dict(category=category,model="",maker="",fixed=None)
    summary=(garage or {}).get("/rest/garage/summary") or {}
    if not isinstance(summary,dict):
        return out
    car=summary.get("car") or {}
    if not isinstance(car,dict):
        return out
    props=car.get("displayProperties") or {}
    if not isinstance(props,dict) or not vehicle or str(props.get("displayName") or "").strip()!=vehicle.strip():
        return out
    path=str(props.get("fullTreePath") or car.get("fullPathTree") or "")
    model=path.split(",")[-1].strip()
    maker=str(car.get("manufacturer") or "").strip()
    setup=str(summary.get("activeSetup") or "").strip()
    out.update(model=model[:80] if model and model!=vehicle else "",maker=maker[:36],
               fixed=setup.casefold() in ("<fixed setup>","fixed setup") if setup else None)
    return out


def radio_hang(m, ny):
    # A változó időrés és távolság csak a kijelzőn marad.
    if m.get("kind") == "traffic":
        return FORGALOM[ny]
    if ny=="hu" and m.get("code")=="track_limits":
        decision=(m.get("rc") or "").lower()
        if decision=="no further action":
            return "Nincs büntetés."
        if "invalid" in decision or "lap deleted" in decision:
            return "Érvénytelen kör."
    if ny=="hu" and m.get("code")=="sp_spin":
        return "Megpördültél. Óvatosan!"
    if ny=="hu" and m.get("code")=="impact":
        return "Ütközés!"
    if m.get("code")=="sector_yellow_here" and m.get("sector") in (1,2,3):
        # Reuse the short, already cached sector announcement. Full instruction stays on screen.
        s=m["sector"]
        return MERNOK_SZOVEG[ny]["sector_yellow"].format(s=s,nevelo="az" if s==1 else "a")
    kod = {"slow_ahead": "sp_slow", "stopped_ahead": "sp_slow", "yellow_car": "game_yellow_0"}.get(m.get("code"))
    return MERNOK_SZOVEG[ny][kod] if kod else m.get(ny) or m["text"]


def cached_alert(engine,message,lang,voice,spoken):
    if not voice or not engine.aktiv():
        return []
    code=message.get("code")
    if code not in ("sp_spin","impact","sector_yellow_here","sector_yellow_most","game_yellow","yellow_car","fenyszoro","lights_required"):
        return []
    choices=[spoken,message.get(lang)]
    if code in ("sp_spin","impact"):
        choices.append(MERNOK_SZOVEG[lang][code])
    if code in ("sector_yellow_here","sector_yellow_most","game_yellow","yellow_car"):
        choices.append(MERNOK_SZOVEG[lang]["game_yellow_0"])
    for phrase in filter(None,choices):
        path=engine._kulcs_fajl(phrase,lang,voice)
        if os.path.isfile(path) and os.path.getsize(path)>0:
            return [path]
    return []


def lap_pack(engine,lang):
    import korhang
    voice=engine.hang_id()
    if lang!="hu" or not voice:
        return None
    words=korhang.inventory()
    missing=[w for w in words if not os.path.isfile(engine._kulcs_fajl(w,lang,voice))]
    return dict(total=len(words),missing=missing,voice=voice,busy=bool(engine.folyamatban),error=engine.hiba)

def safety_pack(engine,lang):
    """Check the selected voice locally without triggering synthesis."""
    if lang not in ("hu","en"):
        return None
    voice=engine.hang_id()
    if not voice:
        return None
    catalog=MERNOK_SZOVEG[lang]
    alerts=[(code,catalog[code]) for code in ("sp_left","sp_right","sp_three","sp_off","sp_spin",
             "impact","sp_slow","game_yellow_0","red","blue","fcy","fenyszoro")]
    for sector in range(1,4):
        alerts.append(("sector_yellow",catalog["sector_yellow"].format(s=sector,nevelo="az" if sector==1 else "a")))
    if lang=="hu":
        alerts.extend([("lights_required","Kapcsold fel a fényszórót!"),("track_limits","Érvénytelen kör.")])
    missing=[]
    for code,phrase in alerts:
        message=dict(code=code,text=phrase,rc="Lap deleted")
        standard=radio_hang(message,lang)
        if not any(os.path.isfile(engine._kulcs_fajl(t,lang,voice)) for t in (standard,phrase)):
            missing.append(standard)
    return dict(total=len(alerts),missing=missing)


def hang_elokeszit(laps=False):
    if os.environ.get("RACEDESK_PREVIEW"):
        return
    """Csak az aktív nyelv és mérnökhang hiányzó felvételeit készítjük el."""
    if not HANG or not HANG.aktiv() or not MERNOK:
        return
    if HANG.beall.get("radio_offline") is True or not HANG.elo():
        return
    HANG.hangok_frissit()
    ny = MERNOK.nyelv
    lista = [(v, ny) for k, v in MERNOK_SZOVEG[ny].items()
             if k.startswith("sp_") or k in ("fcy", "green", "red", "blue", "game_yellow_0", "yellow_passed", "fuel_box")]
    lista.append((FORGALOM[ny], ny))
    for k in ("critical", "engine_hot", "impact", "suspension_left", "suspension_right",
              "left_wheels", "right_wheels", "susp_damage", "aero_damage"):
        lista.append((MERNOK_SZOVEG[ny][k], ny))
    for k in ("sector_yellow", "sector_yellow_here", "sector_clear", "game_yellow"):
        lista.extend((getattr(MERNOK.T(k, s=i), ny), ny) for i in (1, 2, 3))
    lista.append((MERNOK_SZOVEG[ny]["fenyszoro"],ny))
    if ny=="hu":
        lista.extend((line,ny) for line in ("Érvénytelen kör.","Kapcsold fel a fényszórót!","Megpördültél. Óvatosan!","Ütközés!"))
    if laps and ny=="hu":
        import korhang
        lista.extend((w,ny) for w in korhang.inventory())
    HANG.elore(lista, HANG.hang_id())


def fo_ciklus(mem, fd, hz, minta_hz=30):
    """A játék adatait minta_hz-cel olvassuk (a telemetria-nyom és a coach pontossága miatt), a kijelzőknek és a
    mérnöknek viszont csak hz-cel küldünk tovább (a képernyő terhelése ne nőjön)."""
    minta_hz = max(hz, min(60,int(minta_hz or hz)))
    per = max(1, round(minta_hz / hz))
    lepes = 1.0 / minta_hz
    samples=0
    frame=None
    el=False                    # láttunk-e már változó adatot: a játék bezárása után ott maradt, álló adatból nem dolgozunk
    measured=0
    since=time.monotonic()
    elapsed=[]
    i = 0
    nincs_jatek_ota = 0
    while True:
        t0 = time.time()
        uzenet = None
        if not mem.csatlakozas():
            fd.rest_beat=-100
            frame,el=None,False
            nincs_jatek_ota += 1
            uzenet = {"waiting": mem.varakozas() if hasattr(mem, "varakozas") else
                      "Nem fut a Le Mans Ultimate, vagy nincs bekapcsolva az rF2 Shared Memory plugin."}
            time.sleep(1.0)
        else:
            sc = mem.olvas("allas")
            tel = mem.olvas("telemetria")
            try:
                fd.lmu=mem.lmu_jatekos() if hasattr(mem,"lmu_jatekos") else None
            except (OSError,ValueError):
                fd.lmu=None
            if i % per == 0:                    # a kiegészítő adatok elég a kimenő ütemben
                fd.ext = mem.olvas("kiegeszito")
                try:
                    fd.stream = mem.lmu_stream() if hasattr(mem, "lmu_stream") else None
                except (OSError, ValueError):
                    fd.stream = None
            try:
                kimeno = (i % per == 0)
                kuld = kimeno and ((i // per) % max(1, hz // 2) == 0)
                if sc is None or tel is None:
                    # Skip a transient torn frame instead of clearing the dashboard.
                    if time.monotonic()-fd.rest_beat<.25:
                        time.sleep(lepes)
                        continue
                    uzenet={"waiting":"Nincs ellenőrzött futamadat."}
                else:
                    uzenet=fd.feldolgoz(sc,tel,kuld)
                if "waiting" not in uzenet:
                    stamp=getattr(fd,"_stamp",None)
                    if stamp!=frame:
                        el=frame is not None and stamp is not None or el
                        frame=stamp
                        samples+=1
                    elapsed.append((time.time()-t0)*1000)
                if time.monotonic()-since>=2:
                    measured=round(samples/(time.monotonic()-since),1)
                    since=time.monotonic()
                    samples=0
                    fd.p95=round(sorted(elapsed)[int(.95*len(elapsed))],2) if elapsed else None
                    elapsed=[]
                if not kimeno and "waiting" not in uzenet:
                    i += 1                     # csak mintavétel: a nyom bővült, továbbküldés nincs
                    time.sleep(max(0.0, lepes - (time.time() - t0)))
                    continue
                extra = uzenet.pop("_extra", None)
                if extra and extra.get("spot") is not None:
                    uzenet["radar"] = [{"x":c["x"],"z":c["z"]} for c in extra["spot"]["cars"]
                                       if abs(c["x"])<=18 and abs(c["z"])<=18]
                if MERNOK is not None and extra is not None and "waiting" not in uzenet:
                    diag=fd.poll.stats()
                    diag["source"]=getattr(fd,"ve_source",None)
                    extra["setups"]=fd.setup_names
                    diag["demo"]=getattr(fd,"demo",False)
                    if not diag["demo"] and uzenet.get("game")=="lmu":
                        diag["sampleAge"]=round(max(0,time.monotonic()-fd.rest_beat),1)
                        uzenet["paused"]=diag["sampleAge"]>=3
                    diag.update(hz=minta_hz,frames=measured,p95=getattr(fd,"p95",None),rejects=getattr(getattr(mem,"forras",mem),"rejects",0),
                                elapsedMs=round((time.time()-t0)*1000,2))
                    if kuld and time.monotonic()-getattr(fd,"_perf", -100)>30:
                        fd._perf=time.monotonic()
                        try:
                            path=os.path.join(adatmappa(),"performance.jsonl")
                            if not os.path.exists(path) or os.path.getsize(path)<2000000:
                                with open(path,"a",encoding="utf8") as log:
                                    log.write(json.dumps(dict(diag,t=time.time()))+"\n")
                        except OSError:
                            pass
                    uzenet["diagnostics"]=diag
                    teljes_allapot = dict(getattr(MERNOK, "utolso_allapot", None) or {})
                    teljes_allapot.update({k: v for k, v in uzenet.items()})
                    MERNOK.utolso_allapot = teljes_allapot
                    try:
                        if el or (fd.beall.get("jatek") or "lmu")!="lmu":
                            MERNOK.lepes(teljes_allapot, extra)
                        uzenet["lights"]=teljes_allapot.get("lights")
                        box=(getattr(MERNOK,"terv",None) or {}).get("box") or {}
                        if box.get("target") and box.get("now") and box["target"]<=box["now"]+1:
                            tag=(fd.serules_menet,box["now"])
                            if tag!=getattr(fd,"last_plan",None):
                                fd.last_plan=tag
                                fd.rest_check.set()
                    except Exception as e:  # a mérnök hibája soha ne állítsa le az adatküldést
                        MERNOK.llm_allapot = f"szabály-hiba: {e}"[:120]
                if MERNOK is not None:
                    uzenet["engineer"] = MERNOK.allapot()
                    uzenet["ver"] = VERZIO
                    uzenet["jatek"] = getattr(mem, "jatek", None) or "lmu"
                    uzenet["now"] = time.time()      # a gép órája: a túl régi rádióüzenetet a kijelzők már nem mondják be
                    if HANG is not None:
                        uzenet["engineer"].update(HANG.allapot())
                    if RADIO is not None:
                        uzenet["engineer"]["kormany"] = RADIO.allapot()
                if "waiting" not in uzenet and kuld:
                    teljes = json.dumps(uzenet, separators=(",", ":"))
                    with ALLAPOT.lock:
                        ALLAPOT.teljes = teljes
            except Exception as e:  # sose álljon le a küldés
                uzenet = {"waiting": f"Feldolgozási hiba: {e}"}
        if "waiting" in uzenet:
            uzenet["jatek"] = getattr(mem, "jatek", None) or "lmu"     # a várakozó képernyő ebből tudja, melyik játékra vár
            uzenet["ver"] = VERZIO
            # játék nélkül is menjen a mérnök/kormány állapota, különben a Beállítások (gombtanítás, kulcsok) nem frissül
            try:
                if MERNOK is not None:
                    eng = MERNOK.allapot()
                    if HANG is not None:
                        eng.update(HANG.allapot())
                    if RADIO is not None:
                        eng["kormany"] = RADIO.allapot()
                    eng["radio"] = []                         # várakozás közben ne jöjjön rádióüzenet
                    uzenet["engineer"] = eng
            except Exception:
                pass
        szoveg_ = json.dumps(uzenet, separators=(",", ":"))
        with ALLAPOT.lock:
            ALLAPOT.uzenet = szoveg_
            if "waiting" in uzenet:
                ALLAPOT.teljes = szoveg_
            ALLAPOT.sorszam += 1
        i += 1
        time.sleep(max(0.0, lepes - (time.time() - t0)))


class CsendesSzerver(ThreadingHTTPServer):
    """Ha egy ablak menet közben bontja a kapcsolatot (bezárás, újratöltés),
    az ártalmatlan: nem írunk ki miatta hibaüzenetet a konzolra.
    Windowson a SO_REUSEADDR (amit a HTTPServer alapból bekapcsol) engedi, hogy két program ugyanazt a portot
    foglalja: így futhatott két példány egyszerre. Ezért ott kizárólagos foglalást kérünk (SO_EXCLUSIVEADDRUSE)."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
    def handle_error(self, request, client_address):
        hiba = sys.exc_info()[1]
        if isinstance(hiba, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def mar_fut(port):
    """Fut-e már egy RaceDesk Engineer ezen a gépen ezen a porton: None, ha nem; különben a verziója ("" ha régi)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/helyi", timeout=1.5) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
            return str(j.get("verzio") or "") if "helyi" in j else None
    except Exception:
        return None


def verzio_szam(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def regit_leallit(port):
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/leallit", data=b"{}",
                                                      headers={"Content-Type": "application/json"}), timeout=2).read()
        return True
    except Exception:
        return False


def szerver_inditas(port, args, beall):
    """A webszerver elindítása. Ha a port foglalt, mert már fut a program, nem indul második példány: csak a
    meglévő boxfal ablakát nyitjuk meg. Frissítés utáni újraindításnál megvárjuk, amíg a régi elengedi a portot."""
    hatarido = time.time() + (20 if os.environ.get("RACEDESK_FRISSITVE") else 0)
    while True:
        try:
            srv = CsendesSzerver(("127.0.0.1", port), Kezelo)      # csak ezen a gépen érhető el
            srv.daemon_threads = True
            return srv
        except OSError as e:
            if time.time() < hatarido:
                time.sleep(0.5)
                continue
            fut = mar_fut(port)
            if not os.environ.get("RACEDESK_PREVIEW") and fut is not None and (os.environ.get("RACEDESK_FRISSITVE") or verzio_szam(fut) < verzio_szam(VERZIO)) \
                    and not getattr(szerver_inditas, "leallitva", False):
                # egy régebbi példány fut (pl. frissítés előtt indított): átadja a helyét ennek az újnak
                szerver_inditas.leallitva = True
                print(f"  Fut egy régebbi példány ({fut or 'ismeretlen verzió'}) – leállítom, és ez veszi át.")
                regit_leallit(port)
                hatarido = time.time() + 15
                continue
            if fut is not None:
                print(f"  A RaceDesk Engineer már fut ezen a gépen – a meglévő ablakot nyitom meg.")
                if not args.nincs_ablak and beall.get("webapp_ablak", True):
                    webapp_ablak(port)
                return None
            if not getattr(szerver_inditas, "vart", False):   # épp leálló példány: még egyszer 10 mp-et várunk
                szerver_inditas.vart = True
                hatarido = time.time() + 10
                continue
            raise RuntimeError(f"A {port}-es port foglalt (egy másik program használja): {e}")


def adat_beall():
    try:
        return MERNOK.beall if MERNOK is not None else beallitasok()
    except Exception:
        return {}


def hud_anchor(token, chrome):
    """Csak az egyszeri címmel megjelölt saját HUD-ablak kerüljön előtérbe."""
    if os.name!="nt" or not re.fullmatch("[a-f0-9]{24}",token):
        return False
    u=ctypes.windll.user32
    ptr=ctypes.c_void_p
    title="RaceDesk HUD "+token
    found=[]
    @ctypes.WINFUNCTYPE(ctypes.c_int,ptr,ptr)
    def visit(handle,_):
        h=ptr(handle)
        buf=ctypes.create_unicode_buffer(256)
        if u.IsWindowVisible(h) and u.GetClassNameW(h,buf,256) and buf.value.startswith("Chrome_WidgetWin"):
            u.GetWindowTextW(h,buf,256)
            if buf.value.startswith(title):
                found.append(h)
                return 0
        return 1
    u.EnumWindows(visit,0)
    if not found:
        return False
    h=found[0]
    rect=(ctypes.c_long*4)()
    work=(ctypes.c_long*10)()
    work[0]=ctypes.sizeof(work)
    u.MonitorFromWindow.restype=ptr
    if not u.GetWindowRect(h,rect) or not u.GetMonitorInfoW(ptr(u.MonitorFromWindow(h,2)),work):
        return False
    w,height=rect[2]-rect[0],rect[3]-rect[1]
    if not u.SetWindowPos(h,ptr(-1),work[5]+20,work[8]-height-20,0,0,0x11):
        return False
    if 0 < chrome < min(200,height//2):
        g=ctypes.windll.gdi32
        g.CreateRectRgn.restype=ptr
        region=ptr(g.CreateRectRgn(0,chrome,w,height))
        if region and not u.SetWindowRgn(h,region,1):
            g.DeleteObject(region)
    return True


def ablak_ikon(process):
    """Use our icon on the dedicated browser app window, never on normal tabs."""
    u = ctypes.windll.user32
    ptr = ctypes.c_void_p
    u.LoadImageW.restype = ptr
    path = eroforras(os.path.join("web", "rd.ico"))
    icons = [ptr(u.LoadImageW(None, path, 1, size, size, 0x10)) for size in (16, 32)]
    if not all(icons):
        return
    @ctypes.WINFUNCTYPE(ctypes.c_int, ptr, ptr)
    def visit(handle, _):
        h = ptr(handle)
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == process.pid and u.IsWindowVisible(h):
            title = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(h, title, 256)
            if title.value.startswith(("RACEDESK ENGINEER", "RaceDesk HUD")):
                for kind, icon in enumerate(icons):
                    u.SendMessageTimeoutW(h, 0x80, kind, icon, 2, 300, None)
        return 1
    for delay in (1, 2, 4):
        time.sleep(delay)
        if process.poll() is not None:
            return
        u.EnumWindows(visit, 0)


def webapp_ablak(port):
    """Indításkor a boxfal saját ablakban nyílik meg (webapp: címsor és fülek nélkül) – Edge vagy Chrome
    „--app” módjával; ha egyik sincs, az alapértelmezett böngészőben. Kikapcsolható: beallitasok.json → webapp_ablak: false."""
    if os.name != "nt":
        return
    time.sleep(1.0)
    url = f"http://localhost:{port}/"
    if os.name == "nt":
        pf = [os.environ.get(k, "") for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        jeloltek = [os.path.join(b, r"Microsoft\Edge\Application\msedge.exe") for b in pf if b] + \
                   [os.path.join(b, r"Google\Chrome\Application\chrome.exe") for b in pf if b]
        for exe in jeloltek:
            if os.path.exists(exe):
                try:
                    profil = os.path.join(adatmappa(), "webapp_profil")   # külön profil: saját ablak, megjegyzi a méretet
                    teljes = ["--start-fullscreen"] if adat_beall().get("teljes_kepernyo", True) else []
                    browser = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profil}", "--start-maximized", *teljes,
                                      "--autoplay-policy=no-user-gesture-required", "--no-first-run",
                                      # játék közben az ablak a háttérben / a teljes képernyős játék mögött van: a böngésző
                                      # ilyenkor percenként egyszer engedné futni az oldalt, és a mérnök hangja „lemaradna”
                                      "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                                      "--disable-backgrounding-occluded-windows",
                                      "--disable-features=IntensiveWakeUpThrottling,CalculateNativeWinOcclusion"])
                    threading.Thread(target=ablak_ikon, args=(browser,), daemon=True).start()
                    return
                except OSError:
                    continue
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass


def main():
    for f in (sys.stdout, sys.stderr):  # magyar ékezetek bármilyen konzolon
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="RaceDesk Engineer adatküldő a Le Mans Ultimate-hez")
    ap.add_argument("--demo", action="store_true", help="kitalált adatokkal, játék nélkül")
    ap.add_argument("--gyorsitas", type=float, default=1.0, help="demó: az idő gyorsítása (teszthez)")
    ap.add_argument("--port", type=int)
    ap.add_argument("--nincs-ablak", action="store_true", help="ne nyissa meg a boxfalat webapp-ablakban")
    args = ap.parse_args()
    if not args.demo:
        gyari_adatok()
    beall = beallitasok()
    if os.environ.get("RACEDESK_PREVIEW") and not args.demo and os.environ.get("RACEDESK_SNAPSHOT"):
        import proba
        beall.update(proba.snapshot(os.environ.pop("RACEDESK_SNAPSHOT"),adatmappa()))
        beall.update(elevenlabs=True,mernok_hang=True,jatek="lmu")
    ai_key,voice_key=preview_ai(beall,args.demo) if os.environ.get("RACEDESK_PREVIEW") else ("","")
    port = args.port or int(beall.get("port", ALAP_PORT))
    if args.demo:
        mem = DemoMemoria(args.gyorsitas)
    else:
        # játékválasztó: LMU / iRacing / GT7 (a beállításokban, menet közben is átváltható)
        def lmu_gyar():
            if os.name != "nt":
                raise RuntimeError("a Le Mans Ultimate adatai csak Windowson érhetők el")
            return MegosztottMemoria()
        mem = JatekValaszto(beall, lmu_gyar)
    global FD, RADIO
    fd = FD = Feldolgozo(beall)
    fd.demo=args.demo
    global MERNOK, FRISSITO
    FRISSITO = Frissito(VERZIO)
    MERNOK = Mernok(beall, adatmappa())
    MERNOK._live_key=ai_key
    MERNOK.ment_cb = lambda: beallitas_ment(beall)     # a kitanult beállítások (pl. szektorjelző-sorrend) mentése
    MERNOK.archiv.nyom_forras = lambda: fd.kor_archiv[-1] if fd.kor_archiv else None
    MERNOK.knev.rajz_forras = lambda: getattr(fd, "rajz_most", (None, None))
    MERNOK.gyorsabb_forras = lambda: fd.leggyorsabb_profil(getattr(fd, "osztalyok", {}), getattr(fd, "sajat_osztaly", None))
    global HANG
    HANG = Hang(beall, adatmappa())
    HANG._live_key=voice_key
    del ai_key,voice_key
    HANG.library = MERNOK.library
    if HANG.kulcs() and HANG.elo():         # hogy induláskor is tudjuk, mely hangok vannak meg a fiókban
        threading.Thread(target=HANG.hangok_frissit,daemon=True).start()
    global MUHOLD
    MUHOLD = Muhold(adatmappa())
    def radio_kuld(wav):
        nyelv = MERNOK.nyelv if MERNOK is not None else "hu"
        szov = HANG.atir(wav, "audio/wav", nyelv)
        if szov and MERNOK is not None:
            MERNOK.pilota_uzenet(szov, "radio")
        return szov

    RADIO = KormanyRadio(beall, lambda: beallitas_ment(beall), radio_kuld)
    if os.name == "nt" and args.demo:
        # Probe the packaged audio dependency without opening an input stream or polling buttons.
        try:
            from kormany_radio import SoundDeviceMikrofon
            RADIO.mik = SoundDeviceMikrofon()
        except Exception as exc:
            RADIO.hiba = f"mikrofon nem érhető el: {exc}"
    elif os.name == "nt":
        RADIO.indit()
    else:
        RADIO.hiba = "a kormánygomb csak Windowson érhető el"
    srv = szerver_inditas(port, args, beall)      # előbb a port: ha már fut egy példány, ez nem indul el mellette
    if srv is None:
        return
    if os.name=="nt" and not args.demo and (beall.get("jatek") or "lmu")=="lmu":
        try:
            import live_panel
            live_panel.start(port)
        except Exception as exc:
            print("Live:",type(exc).__name__)
    if os.name=="nt" and not args.demo:
        import lmu_ocr
        MERNOK.ocr_reader=lmu_ocr.Reader(beall)
        MERNOK.ocr_reader.start()
    if beall.get("hang_elotoltes",False) and not args.demo:
        threading.Thread(target=hang_elokeszit, daemon=True).start()
    if not args.demo:
        threading.Thread(target=rest_szal, args=(fd,), daemon=True).start()
    threading.Thread(target=fo_ciklus, args=(mem, fd, int(beall.get("frissites_hz", 10)), int(beall.get("mintavetel_hz", 30))),
                     daemon=True).start()
    print("=" * 56)
    print(f"  RACEDESK ENGINEER {VERZIO}  –  {'DEMÓ mód' if args.demo else JATEKOK.get(beall.get('jatek'), 'Le Mans Ultimate')}")
    print("=" * 56)
    print("  Böngészőből is megnyitható:")
    print(f"     http://127.0.0.1:{port}/")
    print(f"  Beállítások: {os.path.join(adatmappa(), 'beallitasok.json')}")
    print("  Kilépés: zárd be a boxfal ablakát." if os.environ.get("RACEDESK_TELEPITES") else "  Kilépés: zárd be ezt az ablakot.")
    print("=" * 56)
    try:
        if not args.nincs_ablak and beall.get("webapp_ablak", True):
            threading.Thread(target=webapp_ablak, args=(port,), daemon=True).start()
        if os.environ.get("RACEDESK_TELEPITES"):     # telepített (konzol nélküli) változat: az ablak bezárása = kilépés
            threading.Thread(target=GEP_ABLAK.figyel, daemon=True).start()
        if "_inditas_kesz" in globals():
            _inditas_kesz()
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
