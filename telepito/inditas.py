"""RaceDesk Engineer – indító (a telepített változat belépési pontja).

A telepítő ezt a kis indítót teszi fel a Python-futtatókörnyezettel és a külső csomagokkal együtt; maga a program
(pitwall.py, mernok.py, a tudástár, a webes felület) sima fájlokként az "app" mappába kerül mellé. Így egy
frissítéshez csak a megváltozott fájlokat kell letölteni (néhány KB), nem az egész programot.

Indításkor:
  1. ha egy letöltött frissítés vár (frissites_var/kesz.json), azt alkalmazza (hiba esetén visszaállítja a régit);
  2. a felhasználó adatai a %APPDATA%\\RaceDesk-Engineer mappába kerülnek (a programmappa írható marad frissítéshez);
  3. elindítja az app/pitwall.py-t.
"""
import json
import os
import runpy
import shutil
import sys
import time
import traceback

INDITO_VERZIO = 4      # növelni kell, ha a futtatókörnyezet / külső csomagok változnak (akkor teljes telepítő kell)

import _fuggosegek  # noqa: F401,E402  – a PyInstaller ebből tudja, mely csomagokat kell becsomagolni


def telepites_mappa():
    return os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))


def adat_mappa():
    alap = os.environ.get("APPDATA") or os.path.expanduser("~")
    m = os.path.join(alap, "RaceDesk-Engineer")
    os.makedirs(m, exist_ok=True)
    return m


def regi_adatok_atvetele(cel):
    """Első induláskor, ha még üres az adatmappa: a korábbi, telepítő nélküli változat adatai (archívum, pályarajzok,
    beállítások) átkerülnek, hogy semmi ne vesszen el. Csak másolás – a régi mappa érintetlen marad."""
    if set(os.listdir(cel)) - {"naplo.txt"}:
        return
    jeloltek = [os.path.join(os.path.expanduser("~"), "Downloads", "RaceDesk-Engineer", "RaceDesk_adatok"),
                os.path.join(os.path.expanduser("~"), "Letöltések", "RaceDesk-Engineer", "RaceDesk_adatok")]
    if os.environ.get("RACEDESK_PREVIEW"):
        return
    for forras in jeloltek:
        if os.path.isdir(forras) and os.listdir(forras):
            for nev in os.listdir(forras):
                if nev == "naplo.txt":
                    continue
                f, c = os.path.join(forras, nev), os.path.join(cel, nev)
                try:
                    if os.path.isdir(f):
                        shutil.copytree(f, c, dirs_exist_ok=True)
                    else:
                        shutil.copy2(f, c)
                except OSError:
                    pass
            print(f"  A korábbi adatok átkerültek ide: {cel}")
            return


def frissites_alkalmaz(telep, inditasig=None):
    """A letöltött (és ellenőrzött) fájlok áthelyezése az app mappába. Előbb a régieket félreteszi; ha bármi
    elromlik, mindent visszaállít, így a program sosem marad félig frissítve."""
    var = os.path.join(telep, "frissites_var")
    jel = os.path.join(var, "kesz.json")
    app = os.path.join(telep, "app")
    tartalek = os.path.join(telep, "frissites_regi")
    # Ha az előző fájlcsere közben leállt a gép, előbb mindent visszateszünk, hogy sose keveredjen a régi és az új.
    folyt = os.path.join(telep, "frissites_csere.json")
    if os.path.isfile(folyt):
        try:
            with open(folyt, encoding="utf-8") as f:
                visszaallit(telep, json.load(f))
        except ValueError:
            pass                                        # a napló írása közben állt le: fájlcsere még nem történt
        os.remove(folyt)
        shutil.rmtree(var, ignore_errors=True)
    if not os.path.isfile(jel):
        if os.path.isdir(var):
            shutil.rmtree(var, ignore_errors=True)      # félbehagyott letöltés: eldobjuk
        return None
    try:
        with open(jel, encoding="utf-8") as f:
            terv = json.load(f)
        if not isinstance(terv, dict):
            raise ValueError
    except (OSError, ValueError):
        print("  A letöltött frissítés sérült, a korábbi változat fut tovább.")
        shutil.rmtree(var, ignore_errors=True)
        return None
    shutil.rmtree(tartalek, ignore_errors=True)
    elvegzett = []
    try:
        for rel in terv.get("fajlok", []) + terv.get("torol", []):
            cel = os.path.join(app, rel)
            if os.path.isfile(cel):
                hova = os.path.join(tartalek, rel)
                os.makedirs(os.path.dirname(hova), exist_ok=True)
                shutil.copy2(cel, hova)
        with open(folyt, "w", encoding="utf-8") as f:
            json.dump(terv.get("fajlok", []) + terv.get("torol", []), f)
            f.flush()
            os.fsync(f.fileno())
        for rel in terv.get("fajlok", []):
            cel = os.path.join(app, rel)
            os.makedirs(os.path.dirname(cel), exist_ok=True)
            os.replace(os.path.join(var, "fajlok", rel), cel)
            elvegzett.append(rel)
        for rel in terv.get("torol", []):
            cel = os.path.join(app, rel)
            if os.path.isfile(cel):
                os.remove(cel)
                elvegzett.append(rel)
    except Exception:
        traceback.print_exc()
        visszaallit(telep, elvegzett)
        if os.path.isfile(folyt):
            os.remove(folyt)
        print("  A frissítés nem sikerült, a korábbi változat fut tovább.")
        shutil.rmtree(var, ignore_errors=True)
        return None
    os.remove(folyt)
    shutil.rmtree(var, ignore_errors=True)
    if inditasig is not None:
        inditasig.extend(elvegzett)
    else:
        shutil.rmtree(tartalek, ignore_errors=True)
    for gyoker, _, fajlok in os.walk(app):             # régi, lefordított fájlok ne zavarjanak
        if os.path.basename(gyoker) == "__pycache__":
            shutil.rmtree(gyoker, ignore_errors=True)
    return terv.get("verzio")


def visszaallit(telep, modositott):
    for rel in modositott:
        regi = os.path.join(telep, "frissites_regi", rel)
        cel = os.path.join(telep, "app", rel)
        if os.path.isfile(regi):
            shutil.copy2(regi, cel)
        elif os.path.isfile(cel):
            os.remove(cel)


def naplo_beallit(adat):
    """Konzol nélküli (ablakos) indításnál nincs hová írni: a kiírások egy naplófájlba mennek (hibakereséshez)."""
    if sys.stdout is not None and sys.stderr is not None:
        os.environ["RACEDESK_KONZOL"] = "1"
        return
    os.environ["RACEDESK_KONZOL"] = "0"
    try:
        f = open(os.path.join(adat, "naplo.txt"), "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    except OSError:
        pass


def uzenet_ablak(szoveg):
    """Hiba esetén (konzol nélkül) Windows-üzenetablak; konzollal a szokásos kiírás."""
    print(szoveg)
    if os.environ.get("RACEDESK_KONZOL") == "1":
        try:
            input("Enter a kilépéshez…")
        except Exception:
            pass
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, szoveg, "RaceDesk Engineer", 0x10)
    except Exception:
        pass


def main():
    telep = telepites_mappa()
    os.environ["RACEDESK_TELEPITES"] = telep
    os.environ["RACEDESK_INDITO"] = str(INDITO_VERZIO)
    # az újraindításhoz: így kell ezt az indítót újra elindítani (exe, vagy fejlesztéskor python + ez a fájl)
    parancs = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
    os.environ["RACEDESK_INDITO_PARANCS"] = json.dumps(parancs)
    adat = adat_mappa()
    naplo_beallit(adat)
    os.environ["RACEDESK_ADAT"] = adat
    regi_adatok_atvetele(adat)
    modositott = []
    uj = frissites_alkalmaz(telep, modositott)
    if uj:
        print(f"  Frissítve: {uj}")
    if "--frissitve" in sys.argv:
        sys.argv.remove("--frissitve")
        os.environ["RACEDESK_FRISSITVE"] = "1"     # a program megvárja, amíg a régi példány elengedi a portot
        time.sleep(1.5)        # a régi példány közben elengedi a portot
    app = os.path.join(telep, "app")
    sys.path.insert(0, app)
    os.chdir(app)
    belepo = os.path.join(app, "pitwall.py")
    if not os.path.isfile(belepo):
        uzenet_ablak("Hiányzik a program (app\\pitwall.py). Telepítsd újra a RaceDesk Engineert.")
        return
    sys.argv[0] = belepo
    def kesz():
        if modositott:
            modositott.clear()
            shutil.rmtree(os.path.join(telep, "frissites_regi"), ignore_errors=True)

    try:
        runpy.run_path(belepo, run_name="__main__", init_globals={"_inditas_kesz": kesz})
    except BaseException:
        if modositott:
            visszaallit(telep, modositott)
        raise
    kesz()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        uzenet_ablak("Hiba történt a RaceDesk Engineer indításakor:\n\n" + traceback.format_exc()[-1500:])
