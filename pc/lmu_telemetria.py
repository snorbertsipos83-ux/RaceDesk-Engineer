"""Az LMU saját telemetriafájljainak (.duckdb) exportálása, hogy el lehessen küldeni másnak.

A Le Mans Ultimate (1.2-től), ha a játékban be van kapcsolva a telemetria-felvétel, minden menet végén egy
.duckdb fájlt ír a  ...\\Le Mans Ultimate\\UserData\\Telemetry  mappába. Ez a modul:
  - megkeresi ezt a mappát (Steam-könyvtárak alapján, vagy a beállításban megadott útvonalon),
  - kilistázza a meneteket (pálya, edzés/időmérő/verseny, időpont, méret),
  - a kiválasztott menetet egy .zip fájlba csomagolja a Letöltések\\RaceDesk telemetria mappába.

A játék mappájához SOHA nem nyúl: csak olvas belőle (a fájlokat lemásolja), semmit nem ír, nem töröl, nem módosít.
Ha egy menet még tart (a fájl az elmúlt fél percben változott), nem exportálja, mert a fájl félkész lenne."""
import calendar
import os
import re
import shutil
import subprocess
import time

LMU_ALMAPPA = os.path.join("steamapps", "common", "Le Mans Ultimate")
FAJLNEV = re.compile(r"^(?P<palya>.+)_(?P<tip>[A-Z]{1,3})_(?P<ido>\d{4}-\d\d-\d\dT\d\d_\d\d_\d\dZ)\.duckdb$")
TIPUS = {"P": ("Edzés", "Practice"), "Q": ("Időmérő", "Qualifying"), "R": ("Verseny", "Race"),
         "W": ("Bemelegítés", "Warm-up"), "T": ("Tesztnap", "Test day")}
FUT_MP = 30          # ha a fájl ennyi másodpercen belül változott, a menet valószínűleg még tart


def _steam_konyvtarak():
    """A Steam telepítési helye és az összes Steam-könyvtár (libraryfolders.vdf) – csak Windowson."""
    gyokerek = []
    if os.name == "nt":
        try:
            import winreg
            for kulcs, ut, ertek in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                     (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                                     (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
                try:
                    with winreg.OpenKey(kulcs, ut) as k:
                        gyokerek.append(os.path.normpath(winreg.QueryValueEx(k, ertek)[0]))
                except OSError:
                    pass
        except ImportError:
            pass
        for v in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(v):
                gyokerek.append(os.path.join(os.environ[v], "Steam"))
    konyvtarak = []
    for g in gyokerek:
        if g not in konyvtarak:
            konyvtarak.append(g)
        try:
            with open(os.path.join(g, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                    k = os.path.normpath(m.group(1).replace("\\\\", "\\"))
                    if k not in konyvtarak:
                        konyvtarak.append(k)
        except OSError:
            pass
    return konyvtarak


def lmu_mappa(beall=None):
    """A Le Mans Ultimate telepítési mappája, vagy None. A beállításban megadott útvonal (lmu_mappa) az első."""
    sajat = (beall or {}).get("lmu_mappa")
    jeloltek = ([sajat] if sajat else []) + [os.path.join(k, LMU_ALMAPPA) for k in _steam_konyvtarak()]
    for j in jeloltek:
        if j and os.path.isdir(os.path.join(j, "UserData")):
            return j
    return None


def telemetria_mappa(beall=None):
    m = lmu_mappa(beall)
    return os.path.join(m, "UserData", "Telemetry") if m else None


def felvetel_bekapcsolva(beall=None):
    """A játék beállításában be van-e kapcsolva az automatikus telemetria-felvétel (csak olvassuk).
    True / False, vagy None, ha nem tudjuk eldönteni (a felvétel billentyűvel is indítható)."""
    m = lmu_mappa(beall)
    if not m:
        return None
    try:
        with open(os.path.join(m, "UserData", "player", "Settings.JSON"), encoding="utf-8", errors="replace") as f:
            t = f.read()
    except OSError:
        return None
    k = re.search(r'"Automatically Record Telemetry"\s*:\s*(true|false|1|0)', t, re.I)
    return None if not k else k.group(1).lower() in ("true", "1")


def _menet(nev, mappa, most):
    m = FAJLNEV.match(nev)
    if not m:
        return None
    ut = os.path.join(mappa, nev)
    try:
        st = os.stat(ut)
    except OSError:
        return None
    meret, utolso = st.st_size, st.st_mtime
    wal = ut + ".wal"
    van_wal = os.path.exists(wal)
    if van_wal:
        try:
            ws = os.stat(wal)
            meret += ws.st_size
            utolso = max(utolso, ws.st_mtime)
        except OSError:
            pass
    try:
        utc = calendar.timegm(time.strptime(m.group("ido"), "%Y-%m-%dT%H_%M_%SZ"))
    except ValueError:
        utc = st.st_mtime
    tip = TIPUS.get(m.group("tip"), (m.group("tip"), m.group("tip")))
    return {"nev": nev, "palya": m.group("palya"), "tipus": tip[0], "tipus_en": tip[1], "kezdet": utc,
            "ido": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(utc)), "meret": meret, "wal": van_wal,
            "fut": most - utolso < FUT_MP}


def lista(beall=None, korlat=300):
    """A menetek listája, a legújabb elöl. Ha nincs meg a mappa: {"ok": False, "err": "nincs_mappa"}."""
    mappa = telemetria_mappa(beall)
    if not mappa or not os.path.isdir(mappa):
        return {"ok": False, "err": "nincs_mappa", "felvetel": felvetel_bekapcsolva(beall)}
    most = time.time()
    try:
        nevek = os.listdir(mappa)
    except OSError:
        return {"ok": False, "err": "nincs_mappa", "felvetel": felvetel_bekapcsolva(beall)}
    menetek = [x for x in (_menet(n, mappa, most) for n in nevek) if x]
    menetek.sort(key=lambda x: x["kezdet"], reverse=True)
    return {"ok": True, "mappa": mappa, "felvetel": felvetel_bekapcsolva(beall), "menetek": menetek[:korlat]}


def cel_mappa():
    """Ide kerül az export: Letöltések\\RaceDesk telemetria (ha nincs Letöltések, akkor az Asztal)."""
    alap = os.path.expanduser("~")
    for al in ("Downloads", "Desktop"):
        if os.path.isdir(os.path.join(alap, al)):
            alap = os.path.join(alap, al)
            break
    m = os.path.join(alap, "RaceDesk telemetria")
    os.makedirs(m, exist_ok=True)
    return m


def _biztos_nev(s):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", s).strip(" .") or "telemetria"


def export(nev, beall=None, cel=None):
    """A kiválasztott menet becsomagolása. Visszaad: {"ok": True, "fajl": teljes út, "meret": bájt} vagy hibát."""
    mappa = telemetria_mappa(beall)
    if not mappa or os.path.basename(nev or "") != nev or not FAJLNEV.match(nev or ""):
        return {"ok": False, "err": "hibas_nev"}
    adat = _menet(nev, mappa, time.time())
    if not adat:
        return {"ok": False, "err": "nincs_fajl"}
    if adat["fut"]:
        return {"ok": False, "err": "fut"}
    ido = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(adat["kezdet"]))
    alap = _biztos_nev(f"{adat['palya']} - {adat['tipus']} - {ido}")
    forrasok = [nev] + ([nev + ".wal"] if adat["wal"] else [])
    try:
        import zipfile
    except ImportError:           # régebbi indító, amibe nincs csomagolva: mappába másolunk
        zipfile = None
    ideig = None
    try:
        cel = cel or cel_mappa()
        if zipfile is not None:
            ideig = os.path.join(cel, os.urandom(16).hex() + ".zip.resz")
            with zipfile.ZipFile(ideig, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for f in forrasok:
                    z.write(os.path.join(mappa, f), f)
        # A névfoglalás párhuzamos exportoknál sem írhat felül korábbi mentést.
        sorszam = 1
        while True:
            nevresz = alap if sorszam == 1 else f"{alap} ({sorszam})"
            kesz = os.path.join(cel, nevresz + (".zip" if zipfile else ""))
            try:
                if zipfile is None:
                    os.mkdir(kesz)
                elif os.name == "nt":
                    os.rename(ideig, kesz)  # Windowson meglévő célnál hibát ad
                    ideig = None
                else:
                    os.link(ideig, kesz)
                break
            except FileExistsError:
                sorszam += 1
        if zipfile is None:
            for f in forrasok:
                shutil.copyfile(os.path.join(mappa, f), os.path.join(kesz, f))
    except PermissionError:
        return {"ok": False, "err": "hasznalatban"}
    except OSError as e:
        return {"ok": False, "err": "iras", "reszlet": str(e)[:200]}
    finally:
        try:
            if ideig is not None:
                os.remove(ideig)
        except OSError:
            pass
    meret = os.path.getsize(kesz) if os.path.isfile(kesz) else sum(
        os.path.getsize(os.path.join(kesz, f)) for f in os.listdir(kesz))
    return {"ok": True, "fajl": kesz, "nev": os.path.basename(kesz), "mappa": cel, "meret": meret}


def mutat(ut):
    """A Fájlkezelő megnyitása, a kész fájl kijelölésével (csak Windowson)."""
    if os.name != "nt" or not ut:
        return False
    try:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(ut)}"')     # a kész fájl kijelölve
        return True
    except OSError:
        return False
