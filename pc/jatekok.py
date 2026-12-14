"""Játékválasztó: Le Mans Ultimate / iRacing / Gran Turismo 7.

A program feldolgozó része az rFactor 2 / LMU megosztott memóriájának szerkezeteit (rF2Scoring, rF2Telemetry) várja.
Az iRacing és a GT7 adatait ezért ugyanilyen szerkezetekbe töltjük, így az egész program (boxfal, mérnök, coach,
archívum, pályarajz) változtatás nélkül működik mindhárom játékkal – annyi adattal, amennyit az adott játék ad.

iRacing: a játék saját memóriatérképe (Local\\IRSDKMemMapFileName) a pyirsdk csomaggal. Minden autó köre, helyezése,
köridői, boxban léte, a pálya és a futam adatai, a zászlók; a saját autó teljes telemetriája. Világkoordinátát az
iRacing élőben nem ad: a pályarajzot a saját autó sebességéből és irányából számoljuk (körönként lezárva).

GT7: a PlayStation titkosított UDP csomagja (Salsa20). Csak a saját autó adatai: sebesség, fordulat, fokozat, gáz,
fék, üzemanyag, gumihő, körök, köridők, helyzet. Más autók, pálya neve, zászlók, gumikopás a GT7-ben nincsenek.
"""
import ctypes
import math
import re
import socket
import struct
import threading
import time

from rf2_structs import rF2Scoring, rF2Telemetry

JATEKOK = {"lmu": "Le Mans Ultimate", "iracing": "iRacing", "gt7": "Gran Turismo 7"}


def _b(s, n=None):
    return str(s or "").encode("utf-8", "replace")[: (n or 64) - 1]


# ---------------------------------------------------------------------------------------------------------------
# GT7: Salsa20 (tiszta Python, külön csomag nélkül) – a csomagok 296–344 bájtosak, ez 60 Hz-en is bőven elég gyors
# ---------------------------------------------------------------------------------------------------------------
def _rotl(v, c):
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _salsa20_blokk(kulcs32, nonce8, szamlalo):
    k = struct.unpack("<8I", kulcs32)
    n = struct.unpack("<2I", nonce8)
    c = (0x61707865, 0x3320646E, 0x79622D32, 0x6B206574)
    x = [c[0], k[0], k[1], k[2], k[3], c[1], n[0], n[1],
         szamlalo & 0xFFFFFFFF, szamlalo >> 32, c[2], k[4], k[5], k[6], k[7], c[3]]
    z = list(x)
    for _ in range(10):
        for a, b, cc, d in ((0, 4, 8, 12), (5, 9, 13, 1), (10, 14, 2, 6), (15, 3, 7, 11),
                            (0, 1, 2, 3), (5, 6, 7, 4), (10, 11, 8, 9), (15, 12, 13, 14)):
            z[b] ^= _rotl((z[a] + z[d]) & 0xFFFFFFFF, 7)
            z[cc] ^= _rotl((z[b] + z[a]) & 0xFFFFFFFF, 9)
            z[d] ^= _rotl((z[cc] + z[b]) & 0xFFFFFFFF, 13)
            z[a] ^= _rotl((z[d] + z[cc]) & 0xFFFFFFFF, 18)
    return struct.pack("<16I", *((z[i] + x[i]) & 0xFFFFFFFF for i in range(16)))


def salsa20_xor(kulcs32, nonce8, adat):
    ki = bytearray(len(adat))
    for i in range(0, len(adat), 64):
        blokk = _salsa20_blokk(kulcs32, nonce8, i // 64)
        for j in range(min(64, len(adat) - i)):
            ki[i + j] = adat[i + j] ^ blokk[j]
    return bytes(ki)


GT7_KULCS = b"Simulator Interface Packet GT7 ver 0.0"[:32]
GT7_MAGIC = 0x47375330
GT7_XOR = (0xDEADBEAF, 0xDEADBEEF, 0x55FABB4F)     # csomagtípusonként (A, B, ~) más; mindhármat kipróbáljuk
GT7_KULD_PORT, GT7_FOGAD_PORT = 33739, 33740


def gt7_visszafejt(adat):
    """A csomag visszafejtése; None, ha nem GT7-csomag."""
    if len(adat) < 296:
        return None
    iv1 = struct.unpack_from("<I", adat, 0x40)[0]
    for x in GT7_XOR:
        nonce = struct.pack("<II", iv1 ^ x, iv1)
        d = salsa20_xor(GT7_KULCS, nonce, adat)
        if struct.unpack_from("<I", d, 0)[0] == GT7_MAGIC:
            return d
    return None


def gt7_bont(d):
    """A visszafejtett csomag mezői (Nenkai/PDTools SimulatorPacket szerint)."""
    f = lambda o: struct.unpack_from("<f", d, o)[0]
    i32 = lambda o: struct.unpack_from("<i", d, o)[0]
    i16 = lambda o: struct.unpack_from("<h", d, o)[0]
    p = {"pos": (f(4), f(8), f(12)), "vel": (f(16), f(20), f(24)), "rot": (f(28), f(32), f(36), f(40)),
         "rpm": f(60), "fuel": f(68), "fuel_cap": f(72), "speed": f(76), "boost": f(80),
         "water": f(88), "oil": f(92), "tyre_t": (f(96), f(100), f(104), f(108)), "packet": i32(112),
         "lap": i16(116), "laps_race": i16(118), "best_ms": i32(120), "last_ms": i32(124),
         "pre_pos": i16(132), "cars_pre": i16(134), "rpm_alert": i16(138), "flags": i16(142) & 0xFFFF,
         "gear": d[144] & 0x0F, "gear_sugg": d[144] >> 4, "thr": d[145] / 255.0, "brk": d[146] / 255.0,
         "susp": (f(196), f(200), f(204), f(208)), "car": i32(292), "kormany": None}
    if len(d) >= 316:
        p["kormany"] = f(296)          # a "B" csomagtól: a kormány elfordulása (radián)
    return p


class GT7Memoria:
    """A PlayStation GT7-csomagjait fogadja (a 33740-es porton), és szívverést küld neki (33739), különben a
    konzol leáll a küldéssel. A PS IP-címe a beállításokban (gt7_ip); ha nincs megadva, szórással próbálkozunk."""

    def __init__(self, beall):
        self.beall = beall
        self.csomag = None
        self.utolso = 0.0
        self.lock = threading.Lock()
        self.fut = True
        self.hiba = ""
        self.sock = None
        self.t_indul = time.time()
        self._allapot_nullaz()
        threading.Thread(target=self._fogad, daemon=True).start()

    def _allapot_nullaz(self):
        self.kor = None
        self.kor_tav = 0.0
        self.kor_ido0 = time.time()
        self.t_elozo = None
        self.korhosszak = []
        self.legjobb = 0.0
        self.utolso_kor = 0.0
        self.palya_nev = None

    def leall(self):
        self.fut = False
        try:
            self.sock and self.sock.close()
        except OSError:
            pass

    def _cel(self):
        ip = str(self.beall.get("gt7_ip") or "").strip()
        return ip if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) else "255.255.255.255"

    def _fogad(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind(("0.0.0.0", GT7_FOGAD_PORT))
            s.settimeout(1.0)
            self.sock = s
        except OSError as e:
            self.hiba = f"a {GT7_FOGAD_PORT}-es port foglalt: {e}"
            return
        utolso_sziv = 0.0
        while self.fut:
            if time.time() - utolso_sziv > 1.5:          # szívverés: "B" = a bővebb csomag (kormányszöggel)
                try:
                    s.sendto(b"B", (self._cel(), GT7_KULD_PORT))
                except OSError as e:
                    self.hiba = str(e)
                utolso_sziv = time.time()
            try:
                adat, _ = s.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                if not self.fut:
                    return
                time.sleep(0.5)
                continue
            d = gt7_visszafejt(adat)
            if d is None:
                continue
            p = gt7_bont(d)
            with self.lock:
                self._feldolgoz(p)
                self.csomag = p
                self.utolso = time.time()

    def _feldolgoz(self, p):
        """Körön belüli távolság: a GT7 nem adja, a sebességből összegezzük; körváltáskor nullázunk."""
        most = time.time()
        szunet = bool(p["flags"] & 0x2) or bool(p["flags"] & 0x4)
        if self.t_elozo is not None and not szunet:
            self.kor_tav += max(0.0, p["speed"]) * min(0.2, most - self.t_elozo) * self._menetirany(p)
            self.kor_tav = max(0.0, self.kor_tav)
        self.t_elozo = most
        if self.kor is None:
            self.kor = p["lap"]
        elif p["lap"] != self.kor:
            if p["lap"] == self.kor + 1 and self.kor >= 1 and self.kor_tav > 500:
                self.korhosszak = (self.korhosszak + [self.kor_tav])[-5:]
            self.kor = p["lap"]
            self.kor_tav = 0.0
            self.kor_ido0 = most

    def _menetirany(self, p):
        """+1 előre, -1 ha az autó hátrafelé halad (megpördülés után szembe a pályával): a sebesség iránya és az
        autó orra (kvaternióból) ellentétes. Az előjel-konvenciót menet közben tanuljuk (gyors, egyenes haladásból),
        így a GT7 koordináta-rendszerének iránya nem számít."""
        vx, _, vz = p["vel"]
        qx, qy, qz, qw = p["rot"]
        fx, fz = 2 * (qx * qz + qw * qy), 1 - 2 * (qx * qx + qy * qy)
        v, f = math.hypot(vx, vz), math.hypot(fx, fz)
        if v < 1.0 or f < 0.3:
            return 1.0
        cos = (vx * fx + vz * fz) / (v * f)
        if v > 15 and abs(cos) > 0.7:
            self.irany_ref = 0.995 * getattr(self, "irany_ref", 0.0) + 0.005 * (1 if cos > 0 else -1)
        ref = getattr(self, "irany_ref", 0.0)
        if abs(ref) > 0.5 and cos * ref < -0.5:
            return -1.0
        return 1.0

    def hossz(self):
        if not self.korhosszak:
            return 0.0
        h = sorted(self.korhosszak)
        return h[len(h) // 2]

    def csatlakozas(self):
        return self.csomag is not None and time.time() - self.utolso < 3.0

    def varakozas(self):
        if self.hiba:
            return f"GT7: {self.hiba}"
        return (f"Várom a Gran Turismo 7 adatait ({self._cel()}). A PlayStation és ez a gép legyen ugyanazon a "
                "hálózaton; a PS IP-címét a beállításokban add meg.")

    def olvas(self, nev):
        with self.lock:
            p = self.csomag
            tav, ido0 = self.kor_tav, self.kor_ido0
        if p is None or nev not in ("allas", "telemetria"):
            return None
        hossz = self.hossz()
        most = time.time()
        if nev == "allas":
            sc = rF2Scoring()
            si = sc.mScoringInfo
            if hossz and not getattr(self, "palya_nev", None):   # egyszer rögzítjük, ne ugráljon (pályarajz-kulcs)
                self.palya_nev = f"Gran Turismo 7 ~{hossz / 1000:.1f} km"
            si.mTrackName = _b(getattr(self, "palya_nev", None) or "Gran Turismo 7")
            verseny = p["laps_race"] > 0
            si.mSession = 10 if verseny else 1
            si.mMaxLaps = p["laps_race"] if verseny else 0
            si.mCurrentET = most - self.t_indul
            si.mEndET = 0
            si.mLapDist = hossz or max(tav, 1.0)
            si.mNumVehicles = 1
            si.mGamePhase = 5
            for i in range(3):
                si.mSectorFlag[i] = 11
            v = sc.mVehicles[0]
            v.mID = 0
            v.mDriverName = _b("Én", 32)
            v.mVehicleName = _b(f"GT7 autó {p['car']}")
            v.mVehicleClass = _b("GT7", 32)
            v.mTotalLaps = max(0, p["lap"] - 1)
            v.mLapDist = min(tav, hossz) if hossz else tav
            v.mPlace = p["pre_pos"] if p["pre_pos"] > 0 else 1
            v.mIsPlayer = True
            v.mBestLapTime = p["best_ms"] / 1000 if p["best_ms"] > 0 else 0
            v.mLastLapTime = p["last_ms"] / 1000 if p["last_ms"] > 0 else 0
            frac = (tav / hossz) if hossz else 0
            v.mSector = 1 if frac < 1 / 3 else (2 if frac < 2 / 3 else 0)
            v.mPos.x, v.mPos.y, v.mPos.z = p["pos"]
            return sc
        tel = rF2Telemetry()
        tel.mNumVehicles = 1
        v = tel.mVehicles[0]
        v.mID = 0
        v.mLapNumber = p["lap"]
        v.mElapsedTime = most - self.t_indul
        v.mLapStartET = ido0 - self.t_indul
        v.mPos.x, v.mPos.y, v.mPos.z = p["pos"]
        v.mLocalVel.z = -p["speed"]
        g = p["gear"]
        v.mGear = -1 if g == 15 else g
        v.mEngineRPM = p["rpm"]
        v.mEngineMaxRPM = max(p["rpm_alert"], 1)
        v.mEngineWaterTemp, v.mEngineOilTemp = p["water"], p["oil"]
        v.mFuel, v.mFuelCapacity = p["fuel"], p["fuel_cap"]
        v.mTurboBoostPressure = p["boost"]
        v.mUnfilteredThrottle, v.mUnfilteredBrake = p["thr"], p["brk"]
        if p["kormany"] is not None:
            v.mUnfilteredSteering = max(-1.0, min(1.0, p["kormany"] / math.pi))
        v.mVehicleName = _b(f"GT7 autó {p['car']}")
        # orientáció a kvaternióból (a pálya-nyílhoz / a megpördülés felismeréséhez)
        qx, qy, qz, qw = p["rot"]
        yaw = math.atan2(2 * (qw * qy + qx * qz), 1 - 2 * (qy * qy + qz * qz))
        v.mOri[0].x, v.mOri[0].z = math.cos(yaw), -math.sin(yaw)
        v.mOri[2].x, v.mOri[2].z = math.sin(yaw), math.cos(yaw)
        for k in range(4):
            w = v.mWheels[k]
            for j in range(3):
                w.mTemperature[j] = 273.15 + p["tyre_t"][k]
            w.mTireCarcassTemperature = 273.15 + p["tyre_t"][k]
            w.mWear = 1.0          # a GT7 nem adja a kopást
            w.mRideHeight = p["susp"][k]
        return tel


# ---------------------------------------------------------------------------------------------------------------
# iRacing
# ---------------------------------------------------------------------------------------------------------------
IR_SZAKASZ = {"race": 10, "heat race": 10, "warmup": 9, "practice": 1, "open practice": 1, "lone practice": 1,
              "qualify": 5, "open qualify": 5, "lone qualify": 5, "testing": 0, "offline testing": 0}


def ir_szakasz(tipus):
    t = str(tipus or "").lower()
    if t in IR_SZAKASZ:
        return IR_SZAKASZ[t]
    if "race" in t:
        return 10
    if "qual" in t:
        return 5
    if "warm" in t:
        return 9
    return 1


def ir_hossz(s):
    m = re.search(r"([\d.]+)\s*(km|mi)", str(s or ""))
    if not m:
        return 0.0
    return float(m.group(1)) * (1609.344 if m.group(2) == "mi" else 1000.0)


class IRacingMemoria:
    """Az iRacing élő adatai a pyirsdk-val. A forrás (ir) tesztben kicserélhető bármilyen szótárszerű objektumra."""

    def __init__(self, beall, ir=None):
        self.beall = beall
        self.ir = ir
        self.kulso = ir is not None
        self.hiba = ""
        self.info = {}
        self.info_ver = None
        self.ut = [None] * 1000              # a pálya alakja: körszázalék -> (x, z), körönként lezárva
        self.uj = {}
        self.x = self.z = 0.0
        self.t_elozo = None
        self.kor_elozo = None
        self.pit_elozo = {}
        self.boxkiallas = {}

    def leall(self):
        if self.ir is not None and not self.kulso:
            try:
                self.ir.shutdown()
            except Exception:
                pass

    def varakozas(self):
        return f"Nem fut az iRacing (vagy nem vagy még autóban). {self.hiba}".strip()

    def _g(self, nev, alap=None):
        try:
            v = self.ir[nev]
        except Exception:
            return alap
        return alap if v is None else v

    def csatlakozas(self):
        if self.ir is None:
            try:
                import irsdk
            except ImportError:
                self.hiba = "Hiányzik a pyirsdk csomag."
                return False
            self.ir = irsdk.IRSDK()
        if not self.kulso:
            try:
                if not (getattr(self.ir, "is_initialized", False) and self.ir.is_connected):
                    self.ir.shutdown()
                    if not self.ir.startup():
                        return False
                self.ir.freeze_var_buffer_latest()
            except Exception as e:
                self.hiba = str(e)[:80]
                return False
        ver = self._g("__info_ver__", None) if self.kulso else getattr(self.ir, "last_session_info_update", None)
        if ver is None or ver != self.info_ver or not self.info:
            self.info = {k: self._g(k, {}) for k in ("WeekendInfo", "SessionInfo", "DriverInfo")}
            self.info_ver = ver
        self._helyzet()
        return True

    def _helyzet(self):
        """A saját autó helyzete sebességből és irányból (az iRacing élőben nem ad világkoordinátát)."""
        t = self._g("SessionTime", 0.0)
        pct = self._g("LapDistPct", 0.0) or 0.0
        if self.t_elozo is not None and 0 < t - self.t_elozo < 0.5:
            dt = t - self.t_elozo
            v = self._g("Speed", 0.0)
            irany = self._g("Yaw", 0.0) + math.atan2(self._g("VelocityY", 0.0), max(0.5, abs(self._g("VelocityX", 0.0))))
            self.x += v * math.cos(irany) * dt
            self.z += v * math.sin(irany) * dt
        self.t_elozo = t
        if self._g("PlayerTrackSurface", 3) != 3 or self._g("OnPitRoad", False):
            return
        if self.kor_elozo is not None and pct < 0.05 and self.kor_elozo > 0.95 and len(self.uj) > 600:
            self._kor_lezar()
        elif self.kor_elozo is not None and abs(pct - self.kor_elozo) > 0.2:
            self.uj = {}                      # ugrás (visszatekerés, box): ez a kör nem jó a rajzhoz
        self.kor_elozo = pct
        self.uj[int(pct * 1000) % 1000] = (self.x, self.z)

    def _kor_lezar(self):
        """Kör vége: a halmozódó irányhibát (a kör eleje és vége nem esik egybe) arányosan visszaosztjuk."""
        kulcsok = sorted(self.uj)
        x0, z0 = self.uj[kulcsok[0]]
        dx, dz = self.x - x0, self.z - z0
        ut = [None] * 1000
        for k in kulcsok:
            x, z = self.uj[k]
            ut[k] = (x - dx * k / 1000 - x0, z - dz * k / 1000 - z0)
        utolso = None                         # a hiányzó helyek kitöltése a szomszéddal
        for i in list(range(1000)) * 2:
            if ut[i] is None and utolso is not None:
                ut[i] = utolso
            utolso = ut[i] or utolso
        self.ut = ut
        self.uj = {}
        self.x, self.z = 0.0, 0.0

    def _pont(self, pct):
        p = self.ut[int((pct or 0) * 1000) % 1000]
        return p if p else (None if self.ut[0] is None else self.ut[0])

    def _versenyzok(self):
        return {d.get("CarIdx"): d for d in (self.info.get("DriverInfo") or {}).get("Drivers") or []
                if not d.get("IsSpectator") and not d.get("CarIsPaceCar")}

    def olvas(self, nev):
        if nev == "allas":
            return self._allas()
        if nev == "telemetria":
            return self._tele()
        return None

    def _allas(self):
        sc = rF2Scoring()
        si = sc.mScoringInfo
        wi = self.info.get("WeekendInfo") or {}
        si.mTrackName = _b(wi.get("TrackDisplayName") or wi.get("TrackName") or "iRacing")
        hossz = ir_hossz(wi.get("TrackLength"))
        si.mLapDist = hossz
        snum = self._g("SessionNum", 0)
        ses = next((s for s in (self.info.get("SessionInfo") or {}).get("Sessions") or []
                    if s.get("SessionNum") == snum), {})
        si.mSession = ir_szakasz(ses.get("SessionType"))
        t = self._g("SessionTime", 0.0)
        si.mCurrentET = t
        maradt = self._g("SessionTimeRemain", -1)
        si.mEndET = t + maradt if 0 < maradt < 604800 else 0
        osszkor = self._g("SessionLapsTotal", 32767)
        si.mMaxLaps = osszkor if 0 < osszkor < 32767 else 0
        allapot, zaszlo = self._g("SessionState", 0), self._g("SessionFlags", 0)
        if zaszlo & 0x10:
            fazis = 7
        elif allapot in (5, 6) or zaszlo & 0x1:
            fazis = 8
        elif allapot == 3:
            fazis = 3
        elif zaszlo & (0x4000 | 0x8000):
            fazis = 6
        elif allapot == 4:
            fazis = 5
        else:
            fazis = 0
        si.mGamePhase = fazis
        si.mYellowFlagState = 1 if fazis == 6 else 0
        si.mAmbientTemp = _szam(wi.get("TrackAirTemp"), self._g("AirTemp", 20.0))
        si.mTrackTemp = self._g("TrackTempCrew", self._g("TrackTemp", _szam(wi.get("TrackSurfaceTemp"), 25.0)))
        nedv = self._g("TrackWetness", 1)           # 1 = száraz … 7 = nagyon vizes
        si.mAvgPathWetness = si.mMinPathWetness = si.mMaxPathWetness = max(0.0, (nedv - 1) / 6.0)
        si.mRaining = 1.0 if self._g("WeatherDeclaredWet", False) else 0.0
        en = self._g("PlayerCarIdx", 0)
        korok = self._g("CarIdxLapCompleted", []) or []
        pcts = self._g("CarIdxLapDistPct", []) or []
        hely = self._g("CarIdxPosition", []) or []
        boxban = self._g("CarIdxOnPitRoad", []) or []
        felulet = self._g("CarIdxTrackSurface", []) or []
        legjobb = self._g("CarIdxBestLapTime", []) or []
        utolso = self._g("CarIdxLastLapTime", []) or []
        f2 = self._g("CarIdxF2Time", []) or []
        sav = lambda L, i, a=0: L[i] if i < len(L) and L[i] is not None else a
        autok = []
        for idx, d in self._versenyzok().items():
            if idx is None or (sav(felulet, idx, -1) == -1 and sav(hely, idx) <= 0):
                continue
            autok.append((idx, d))
        # helyezés: az iRacing-é, ha van; különben a megtett táv szerint
        rend = sorted(autok, key=lambda a: (sav(hely, a[0]) if sav(hely, a[0]) > 0 else 999,
                                            -(sav(korok, a[0]) + sav(pcts, a[0]))))
        sorrend = {a[0]: n for n, a in enumerate(rend, 1)}
        si.mNumVehicles = min(len(autok), len(sc.mVehicles))
        vezeto_kor = max([sav(korok, a[0]) + sav(pcts, a[0]) for a in autok] or [0])
        elozo_f2 = {}
        for idx, _ in rend:
            elozo_f2[idx] = sav(f2, idx)
        rend_idx = [a[0] for a in rend]
        for n, (idx, d) in enumerate(autok[: len(sc.mVehicles)]):
            v = sc.mVehicles[n]
            v.mID = idx
            v.mDriverName = _b(d.get("UserName"), 32)
            v.mVehicleName = _b(f"#{d.get('CarNumber', '')} {d.get('CarScreenNameShort') or d.get('CarScreenName') or ''}")
            v.mVehicleClass = _b(d.get("CarClassShortName") or d.get("CarScreenNameShort") or "", 32)
            v.mTotalLaps = max(0, sav(korok, idx))
            pct = max(0.0, sav(pcts, idx))
            v.mLapDist = pct * hossz
            v.mPlace = sorrend[idx]
            v.mIsPlayer = idx == en
            pit = bool(sav(boxban, idx, False))
            if pit and not self.pit_elozo.get(idx):
                self.boxkiallas[idx] = self.boxkiallas.get(idx, 0) + 1
            self.pit_elozo[idx] = pit
            v.mInPits = pit
            v.mNumPitstops = self.boxkiallas.get(idx, 0)
            v.mBestLapTime = max(0.0, sav(legjobb, idx))
            v.mLastLapTime = max(0.0, sav(utolso, idx))
            v.mSector = 1 if pct < 1 / 3 else (2 if pct < 2 / 3 else 0)
            v.mLapsBehindLeader = int(vezeto_kor - (sav(korok, idx) + pct))
            v.mTimeBehindLeader = max(0.0, sav(f2, idx))
            i = rend_idx.index(idx)
            if i > 0:
                v.mTimeBehindNext = max(0.0, sav(f2, idx) - elozo_f2[rend_idx[i - 1]])
                v.mLapsBehindNext = int((sav(korok, rend_idx[i - 1]) + sav(pcts, rend_idx[i - 1])) - (sav(korok, idx) + pct))
            p = self._pont(pct)
            if idx == en and p is None:
                p = (self.x, self.z)
            if p:
                v.mPos.x, v.mPos.z = p
            v.mFlag = 6 if (idx == en and self._g("SessionFlags", 0) & 0x20) else 0
        # helyi sárga (nem teljes pályás): a saját szektorra tesszük, mint az LMU szektorzászlóit
        for i in range(3):
            si.mSectorFlag[i] = 11
        if zaszlo & (0x8 | 0x100) and fazis == 5:
            sajat = next((sc.mVehicles[k] for k in range(si.mNumVehicles) if sc.mVehicles[k].mIsPlayer), None)
            if sajat is not None:
                si.mSectorFlag[(sajat.mSector - 1) % 3] = 1     # nyers szektor: 1=S1, 2=S2, 0=S3
        return sc

    def _tele(self):
        tel = rF2Telemetry()
        tel.mNumVehicles = 1
        v = tel.mVehicles[0]
        en = self._g("PlayerCarIdx", 0)
        di = self.info.get("DriverInfo") or {}
        d = self._versenyzok().get(en, {})
        t = self._g("SessionTime", 0.0)
        v.mID = en
        v.mLapNumber = self._g("Lap", 0)
        v.mElapsedTime = t
        v.mLapStartET = t - max(0.0, self._g("LapCurrentLapTime", 0.0))
        p = self._pont(self._g("LapDistPct", 0.0)) or (self.x, self.z)
        v.mPos.x, v.mPos.z = p
        v.mLocalVel.z = -self._g("Speed", 0.0)
        v.mLocalVel.x = -self._g("VelocityY", 0.0)
        v.mLocalRot.y = self._g("YawRate", 0.0)
        yaw = self._g("Yaw", 0.0)
        v.mOri[0].x, v.mOri[0].z = math.cos(yaw), -math.sin(yaw)
        v.mOri[2].x, v.mOri[2].z = math.sin(yaw), math.cos(yaw)
        v.mGear = self._g("Gear", 0)
        v.mEngineRPM = self._g("RPM", 0.0)
        v.mEngineMaxRPM = _szam(di.get("DriverCarRedLine"), 8000.0)
        v.mEngineWaterTemp = self._g("WaterTemp", 0.0)
        v.mEngineOilTemp = self._g("OilTemp", 0.0)
        v.mFuel = self._g("FuelLevel", 0.0)
        v.mFuelCapacity = _szam(di.get("DriverCarFuelMaxLtr"), 0.0) * _szam(di.get("DriverCarMaxFuelPct"), 1.0) or 100.0
        v.mUnfilteredThrottle = self._g("ThrottleRaw", self._g("Throttle", 0.0))
        v.mUnfilteredBrake = self._g("BrakeRaw", self._g("Brake", 0.0))
        v.mUnfilteredClutch = 1.0 - self._g("Clutch", 1.0)
        szog, maxszog = self._g("SteeringWheelAngle", 0.0), self._g("SteeringWheelAngleMax", 0.0)
        if maxszog:
            v.mUnfilteredSteering = max(-1.0, min(1.0, -szog / maxszog))
        v.mVehicleName = _b(f"#{d.get('CarNumber', '')} {d.get('CarScreenNameShort') or ''}")
        v.mMaxGears = int(_szam(di.get("DriverCarGearNumForward"), 6))
        for k, pre in enumerate(("LF", "RF", "LR", "RR")):
            w = v.mWheels[k]
            hok = [self._g(pre + s, None) for s in ("tempCL", "tempCM", "tempCR")]
            for j, h in enumerate(hok):
                if h is not None:
                    w.mTemperature[j] = 273.15 + h
            if hok[1] is not None:
                w.mTireCarcassTemperature = 273.15 + hok[1]
            kop = [self._g(pre + s, None) for s in ("wearL", "wearM", "wearR")]
            kop = [x for x in kop if x is not None]
            w.mWear = sum(kop) / len(kop) if kop else 1.0
            nyomas = self._g(pre + "press", None)
            if nyomas is None:
                nyomas = self._g(pre + "coldPressure", 0.0)
            w.mPressure = nyomas
            w.mRideHeight = self._g(pre + "rideHeight", 0.0)
        bb = self._g("dcBrakeBias", None)
        if bb:
            v.mRearBrakeBias = 1.0 - (bb / 100.0 if bb > 1 else bb)
        return tel


def _szam(s, alap):
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"-?[\d.]+", str(s or ""))
    try:
        return float(m.group(0)) if m else alap
    except ValueError:
        return alap


# ---------------------------------------------------------------------------------------------------------------
# A választó: a beállítás ("jatek") szerint a megfelelő forrás; menet közben is átváltható
# ---------------------------------------------------------------------------------------------------------------
class JatekValaszto:
    def __init__(self, beall, lmu_gyar):
        self.beall = beall
        self.lmu_gyar = lmu_gyar
        self.jatek = None
        self.forras = None

    def aktualis(self):
        j = self.beall.get("jatek") if self.beall.get("jatek") in JATEKOK else "lmu"
        if j != self.jatek:
            if self.forras is not None and hasattr(self.forras, "leall"):
                try:
                    self.forras.leall()
                except Exception:
                    pass
            self.forras = None
            self.jatek = j
            try:
                self.forras = (self.lmu_gyar() if j == "lmu" else
                               IRacingMemoria(self.beall) if j == "iracing" else GT7Memoria(self.beall))
            except Exception as e:      # pl. az LMU-olvasó csak Windowson indul
                self.forras = None
                self.hiba = str(e)
        return self.forras

    def csatlakozas(self):
        f = self.aktualis()
        return bool(f and f.csatlakozas())

    def varakozas(self):
        f = self.forras
        if f is not None and hasattr(f, "varakozas"):
            return f.varakozas()
        if self.jatek == "lmu":
            return "Nem fut a Le Mans Ultimate, vagy nincs bekapcsolva az rF2 Shared Memory plugin."
        return f"{JATEKOK.get(self.jatek, '')}: {getattr(self, 'hiba', '')}"

    def olvas(self, nev):
        f = self.forras
        return f.olvas(nev) if f is not None else None

    def lmu_stream(self):
        f = self.forras
        return f.lmu_stream() if self.jatek == "lmu" and hasattr(f, "lmu_stream") else None

    def lmu_jatekos(self):
        f = self.forras
        return f.lmu_jatekos() if self.jatek == "lmu" and hasattr(f, "lmu_jatekos") else None
