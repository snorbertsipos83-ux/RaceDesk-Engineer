"""Rádió a kormányról: egy kiválasztott kormánygomb nyomva tartása alatt a gép mikrofonja felveszi a hangodat,
felengedéskor szöveggé alakítja (ElevenLabs), és elküldi a versenymérnöknek – mint a valóságban a rádiógomb.

* A gombot a Windows saját játékvezérlő-felülete (winmm) olvassa: a játék futása közben, háttérben is működik,
  minden kormányt, gombdobozt látja (eszközönként az első 32 gombot).
* A mikrofon a Windows alapértelmezett felvevő eszköze (sounddevice).
* A beállított gombot név szerint is megjegyzi, így ha a Windows átszámozza az eszközöket, újra megtalálja."""
import ctypes
import io
import threading
import time
import wave

JOY_RETURNALL = 0xFF
MAX_ESZKOZ = 16


class JOYINFOEX(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32), ("dwXpos", ctypes.c_uint32), ("dwYpos", ctypes.c_uint32),
                ("dwZpos", ctypes.c_uint32), ("dwRpos", ctypes.c_uint32), ("dwUpos", ctypes.c_uint32), ("dwVpos", ctypes.c_uint32),
                ("dwButtons", ctypes.c_uint32), ("dwButtonNumber", ctypes.c_uint32), ("dwPOV", ctypes.c_uint32),
                ("dwReserved1", ctypes.c_uint32), ("dwReserved2", ctypes.c_uint32)]


class JOYCAPSW(ctypes.Structure):
    _fields_ = [("wMid", ctypes.c_uint16), ("wPid", ctypes.c_uint16), ("szPname", ctypes.c_wchar * 32)] + \
               [(f"x{i}", ctypes.c_uint32) for i in range(19)] + [("szRegKey", ctypes.c_wchar * 32), ("szOEMVxD", ctypes.c_wchar * 260)]


class WinmmJoy:
    """Kormány / gombdoboz gombjai a Windows winmm felületén."""

    def __init__(self):
        self.w = ctypes.WinDLL("winmm")
        self.w.joyGetPosEx.argtypes = [ctypes.c_uint, ctypes.POINTER(JOYINFOEX)]
        self.w.joyGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(JOYCAPSW), ctypes.c_uint]

    def nev(self, i):
        c = JOYCAPSW()
        return c.szPname.strip() if self.w.joyGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c)) == 0 else ""

    def gombok(self):
        """{eszköz: gomb-bitmaszk} a csatlakoztatott eszközökre."""
        ki = {}
        self.hats = {}
        for i in range(MAX_ESZKOZ):
            j = JOYINFOEX(dwSize=ctypes.sizeof(JOYINFOEX), dwFlags=JOY_RETURNALL)
            if self.w.joyGetPosEx(i, ctypes.byref(j)) == 0:
                ki[i] = j.dwButtons
                if not hasattr(self, "_caps"):
                    self._caps = {}
                if i not in self._caps:
                    c = JOYCAPSW()
                    if not self.w.joyGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c)):
                        self._caps[i] = (c.wMid, c.wPid, bool(c.x15 & 16))
                mid, pid, pov = self._caps.get(i, (0, 0, False))
                self.hats[i] = (mid, pid, j.dwPOV if pov and j.dwPOV < 36000 else None)
            elif hasattr(self, "_caps"):
                self._caps.pop(i, None)
        return ki


class SoundDeviceMikrofon:
    def __init__(self, mintavetel=16000):
        import sounddevice  # noqa: F401 – csak ellenőrzés, hogy elérhető
        self.sr = mintavetel
        self.adat = []
        self.stream = None

    def start(self):
        import sounddevice as sd
        self.adat = []
        self.stream = sd.RawInputStream(samplerate=self.sr, channels=1, dtype="int16",
                                        callback=lambda d, n, t, s: self.adat.append(bytes(d)))
        self.stream.start()

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            finally:
                self.stream = None
        return b"".join(self.adat)


def wav_bajtok(pcm, mintavetel=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(mintavetel)
        w.writeframes(pcm)
    return b.getvalue()


def _sipolas(magas=True):
    """Rövid rádió-kattanás a gépen (Windows), hogy halld: él a rádió / elküldve."""
    try:
        import winsound
        threading.Thread(target=winsound.Beep, args=(1400 if magas else 900, 70), daemon=True).start()
    except Exception:
        pass


class KormanyRadio:
    def __init__(self, beall, ment, kuld, joy=None, mikrofon=None):
        """beall: beállítások (radio_gomb), ment(): beállítás mentése, kuld(wav_bytes): a felvétel továbbítása."""
        self.beall, self.ment, self.kuld = beall, ment, kuld
        self.joy, self.mik = joy, mikrofon
        self.felvesz = False
        self.tanit_eddig = 0.0
        self.hiba = ""
        self.utolso = ""            # az utolsó elküldött szöveg (visszajelzés a képernyőn)
        self._elozo = {}
        self._kezd = 0.0
        self.tanit_cel = "radio_gomb"   # melyik gombot tanítjuk: radio_gomb vagy hang_gomb
        self.nemit = False              # a hang ki/be gombbal elnémítva (minden eszközön)
        self._hang_nyomva = False
        self.hud_steps = 0
        self.hud_prev = None
        self.hud_info = ""
        self.hud_connected = False

    def indit(self):
        if self.joy is None:
            try:
                self.joy = WinmmJoy()
            except Exception as e:
                self.hiba = f"játékvezérlő nem érhető el: {e}"
                return
        if self.mik is None:
            try:
                self.mik = SoundDeviceMikrofon()
            except Exception as e:
                self.hiba = f"mikrofon nem érhető el: {e}"
        threading.Thread(target=self._fut, daemon=True).start()

    # ---------- beállítás: a következő megnyomott gomb lesz a rádiógomb ----------
    def tanit(self, mp=15, cel="radio_gomb"):
        self.tanit_cel = cel if cel in ("radio_gomb", "hang_gomb", "hud_left", "hud_right") else "radio_gomb"
        self.tanit_eddig = time.time() + mp
        self._elozo = self.joy.gombok() if self.joy else {}

    @staticmethod
    def _gombnev(g):
        return f"{g.get('nev') or 'eszköz ' + str(g.get('eszkoz'))} · {g.get('gomb')}. gomb" if g else ""

    def allapot(self):
        tanit = time.time() < self.tanit_eddig
        return {"hudSteps": self.hud_steps, "hudInfo": self.hud_info,
                "hudWait": self.tanit_cel if tanit and self.tanit_cel.startswith("hud_") else "",
                "hudConnected": self.hud_connected,
                "hudLabels": [self.beall.get(k, {}).get("label", "Fanatec ◀" if k=="hud_left" else "Fanatec ▶")
                              for k in ("hud_left","hud_right")],
                "gomb": self._gombnev(self.beall.get("radio_gomb") or {}), "hangGomb": self._gombnev(self.beall.get("hang_gomb") or {}),
                "tanit": tanit and self.tanit_cel == "radio_gomb", "tanitHang": tanit and self.tanit_cel == "hang_gomb",
                "nemit": self.nemit, "felvesz": self.felvesz, "hiba": self.hiba, "utolso": self.utolso,
                "mikrofon": self.mik is not None}

    def _nyomva(self, g, gombok):
        i = self._eszkoz(g, gombok)
        return bool(gombok.get(i, 0) & (1 << (int(g["gomb"]) - 1)))

    def _eszkoz(self, g, gombok):
        """A beállított eszköz mostani sorszáma (név szerint keresve, ha a Windows átszámozta)."""
        i = g.get("eszkoz")
        if g.get("nev") and self.joy and (i not in gombok or self.joy.nev(i) != g["nev"]):
            for k in gombok:
                if self.joy.nev(k) == g["nev"]:
                    return k
        return i

    def hud_input(self, buttons, learning):
        # A POV irányok századfokban jönnek. A ferde irányokat kihagyjuk.
        hats = getattr(self.joy, "hats", {})
        self.hud_connected = any(v[0]==0x0eb7 for v in hats.values())
        down = set()
        for i, mask in buttons.items():
            mid, pid, angle = hats.get(i, (0, 0, None))
            device = (i, mid, pid)
            if angle in (0,9000,18000,27000):
                down.add((*device, "pov", angle))
            while mask:
                bit = mask & -mask
                down.add((*device, "button", bit.bit_length()))
                mask ^= bit
        prev, self.hud_prev = self.hud_prev, down
        if prev is None:
            return
        edges = down - prev
        keys = ("hud_left","hud_right")
        if learning:
            if self.tanit_cel in keys and len(edges)==1:
                i, mid, pid, kind, value = edges.pop()
                label = ("POV " + "↑→↓←"[value//9000]) if kind=="pov" else f"Gomb {value}"
                bind = dict(eszkoz=i, mid=mid, pid=pid, kind=kind, value=value, label=f"#{i+1} · {label}")
                other = keys[1-keys.index(self.tanit_cel)]
                busy = kind=="button" and any(g and g.get("gomb")==value and self._eszkoz(g,buttons)==i
                                             for g in (self.beall.get("radio_gomb"),self.beall.get("hang_gomb")))
                if busy or self.hud_match(other, (i,mid,pid,kind,value)):
                    self.hud_info = "Foglalt gomb"
                else:
                    self.beall[self.tanit_cel] = bind
                    self.hud_info = "Mentve" if self.ment() is not False else "Sikertelen mentés"
                self.tanit_eddig = 0
            return
        for edge in edges:
            for key, step in zip(keys, (-1,1)):
                if self.hud_match(key,edge):
                    self.hud_steps += step
                    return

    def hud_match(self, key, edge):
        i, mid, pid, kind, value = edge
        b = self.beall.get(key)
        if not b:
            return mid==0x0eb7 and kind=="pov" and value==(27000 if key=="hud_left" else 9000)
        return (b.get("mid"),b.get("pid"),b.get("kind"),b.get("value"))==(mid,pid,kind,value) and (
            b.get("eszkoz")==i or sum(x[:2]==(mid,pid) for x in getattr(self.joy,"hats",{}).values())==1)

    def lepes(self):
        gombok = self.joy.gombok()
        most = time.time()
        learning = most < self.tanit_eddig
        self.hud_input(gombok, learning)
        if learning and self.tanit_cel.startswith("hud_"):
            self._elozo = gombok
            return
        if learning:
            for i, maszk in gombok.items():
                uj = maszk & ~self._elozo.get(i, 0)
                if uj:
                    b = (uj & -uj).bit_length()             # a legelső újonnan lenyomott gomb (1-től számozva)
                    uj_g = {"eszkoz": i, "gomb": b, "nev": self.joy.nev(i)}
                    masik = self.beall.get("hang_gomb" if self.tanit_cel == "radio_gomb" else "radio_gomb")
                    if any(self.beall.get(k,{}).get("eszkoz")==i and self.beall[k].get("kind")=="button" and self.beall[k].get("value")==b for k in ("hud_left","hud_right")):
                        self.hiba = "ez a gomb már a HUD lapozója"
                    elif masik and masik.get("gomb") == b and (masik.get("nev") or masik.get("eszkoz")) == (uj_g["nev"] or i):
                        self.hiba = "ez a gomb már foglalt (a rádió és a hang ki/be gomb nem lehet ugyanaz)"
                    else:
                        self.beall[self.tanit_cel] = uj_g
                        self.ment()
                        self.hiba = ""
                        if self.tanit_cel == "hang_gomb":
                            self._hang_nyomva = True            # a tanító gombnyomás ne kapcsolja ki rögtön a hangot
                    self.tanit_eddig = 0.0
                    _sipolas(True)
                    break
            self._elozo = gombok
            hg = self.beall.get("hang_gomb")
            if hg:                                          # tanítás alatt a hang gomb állapotát csak követjük (nem vált)
                self._hang_nyomva = self._hang_nyomva or self._nyomva(hg, gombok)
            return
        hg = self.beall.get("hang_gomb")
        if hg:
            hn = self._nyomva(hg, gombok)
            if hn and not self._hang_nyomva:                     # lenyomáskor vált (nyomva tartás nem ismétel)
                self.nemit = not self.nemit
                _sipolas(not self.nemit)
            self._hang_nyomva = hn
        g = self.beall.get("radio_gomb")
        if not g or self.mik is None:
            return
        nyomva = self._nyomva(g, gombok)
        if nyomva and not self.felvesz:
            try:
                self.mik.start()
                self.felvesz, self._kezd = True, most
                self.hiba = ""
                _sipolas(True)
            except Exception as e:
                self.hiba = f"mikrofon: {e}"
        elif not nyomva and self.felvesz:
            self.felvesz = False
            pcm = self.mik.stop()
            _sipolas(False)
            if most - self._kezd < 0.4 or len(pcm) < 16000 * 2 * 0.3:
                return                                      # véletlen koppintás
            wav = wav_bajtok(pcm, getattr(self.mik, "sr", 16000))
            threading.Thread(target=self._kuldes, args=(wav,), daemon=True).start()

    def _kuldes(self, wav):
        try:
            self.utolso = self.kuld(wav) or ""
        except Exception as e:
            self.hiba = f"beszédfelismerés: {e}"[:200]

    def _fut(self):
        while True:
            try:
                self.lepes()
            except Exception as e:
                self.hiba = f"{e}"[:200]
                time.sleep(1.0)
            time.sleep(0.02)
