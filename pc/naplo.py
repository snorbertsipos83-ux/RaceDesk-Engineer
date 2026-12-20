"""Edzés- és futamnapló: minden szakasz (szabadedzés / időmérő / verseny) adatai dátum szerint,
pályánként és autónként a RaceDesk_adatok/naplo mappába. A mérnök a kiértékelésnél a korábbi
alkalmakat is megkapja ugyanarról a pályáról ugyanazzal az autóval."""
import json
import os
import re
import threading
import time


def _fajlnev(s):
    s = re.sub(r"[^\w\- ]+", "", str(s or "")).strip().replace(" ", "_")
    return s[:40] or "ismeretlen"


class Naplo:
    def __init__(self, adatmappa):
        self.mappa = os.path.join(adatmappa, "naplo")
        os.makedirs(self.mappa, exist_ok=True)
        self.lock = threading.Lock()
        self.akt = None          # az aktuális szakasz adatai
        self.fajl = None

    # ---------------- írás ----------------
    def szakasz(self, palya, szakasz, auto, *, restart=False):
        """Új szakasz kezdete, ha a pálya / szakasz / autó megváltozott. True, ha új kezdődött."""
        kulcs = (palya or "", szakasz or "", auto or "")
        if not restart and self.akt and tuple(self.akt["kulcs"]) == kulcs:
            return False
        most = time.localtime()
        self.akt = {"kulcs": list(kulcs), "palya": palya, "szakasz": szakasz, "auto": auto,
                    "kezdet": time.strftime("%Y-%m-%d %H:%M", most), "korok": [], "kiertekelesek": [],
                    "radio": [], "setup": None, "idojaras": {}}
        self.fajl = os.path.join(self.mappa, f"{time.strftime('%Y-%m-%d_%H%M', most)}_{_fajlnev(palya)}_{_fajlnev(szakasz)}_{os.urandom(10).hex()}.json")
        return True

    def kor(self, adat, setup=None, idojaras=None):
        if not self.akt:
            return
        self.akt["korok"].append(adat)
        if setup:
            self.akt["setup"] = setup
        if idojaras:
            self.akt["idojaras"] = idojaras
        self.ment()

    def cel(self):
        """Az aktuális szakasz (adat, fájl) – a később elkészülő kiértékelés ide kerül, akkor is, ha közben új szakasz indult."""
        return (self.akt, self.fajl) if self.akt else None

    def kiertekeles(self, szoveg, cel=None):
        if not szoveg:
            return
        akt, fajl = cel if cel and cel[0] is not None else (self.akt, self.fajl)
        if not akt:
            return
        akt["kiertekelesek"].append({"ido": time.strftime("%H:%M"), "szoveg": szoveg})
        self._ment(akt, fajl)

    def radio(self, szoveg):
        if self.akt and szoveg:
            self.akt["radio"] = (self.akt["radio"] + [szoveg])[-200:]
            self.ment()                      # azonnal mentjük, hogy minden rádióüzenet visszanézhető legyen

    def ment(self):
        self._ment(self.akt, self.fajl)

    def _ment(self, akt, fajl):
        if not akt or not fajl or not akt["korok"] and not akt["kiertekelesek"]:
            return                       # üres szakaszt (pl. csak menü) nem mentünk
        with self.lock:
            try:
                tmp = fajl + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(akt, f, ensure_ascii=False, indent=1)
                os.replace(tmp, fajl)
            except OSError:
                pass

    # ---------------- olvasás ----------------
    @staticmethod
    def osszegez(n):
        """Egy korábbi szakasz rövid összefoglalója a mérnöknek."""
        idok = [k["ido_s"] for k in n.get("korok", []) if (k.get("ido_s") or 0) > 0 and not k.get("box")]
        idok_r = sorted(idok)
        fogy = [a["uzemanyag_L"] - b["uzemanyag_L"] for a, b in zip(n.get("korok", []), n.get("korok", [])[1:])
                if a.get("uzemanyag_L") is not None and b.get("uzemanyag_L") is not None and 0.3 < a["uzemanyag_L"] - b["uzemanyag_L"] < 15]
        def mmss(t):
            return f"{int(t // 60)}:{t % 60:06.3f}" if t else None
        ki = n.get("kiertekelesek") or []
        return {"datum": n.get("kezdet"), "szakasz": n.get("szakasz"), "korok_szama": len(n.get("korok", [])),
                "ervenyes_korok": len(idok), "legjobb": mmss(idok_r[0]) if idok_r else None,
                "legjobb_5_atlag": mmss(sum(idok_r[:5]) / len(idok_r[:5])) if idok_r else None,
                "fogyasztas_L_kor": round(sum(fogy) / len(fogy), 2) if fogy else None,
                "idojaras": n.get("idojaras"), "setup": n.get("setup"),
                "utolso_kiertekeles_kivonat": (ki[-1]["szoveg"][:600] if ki else None)}

    def elozmenyek(self, palya, auto, db=5):
        """Ugyanezen a pályán, ugyanezzel az autóval futott korábbi szakaszok (a legújabb elöl)."""
        ki = []
        try:
            fajlok = sorted((f for f in os.listdir(self.mappa) if f.endswith(".json")), reverse=True)
        except OSError:
            return ki
        for f in fajlok:
            ut = os.path.join(self.mappa, f)
            if ut == self.fajl:
                continue
            try:
                with open(ut, encoding="utf-8") as fh:
                    n = json.load(fh)
            except (OSError, ValueError):
                continue
            if n.get("palya") == palya and (not auto or n.get("auto") == auto) and n.get("korok"):
                ki.append(self.osszegez(n))
                if len(ki) >= db:
                    break
        return ki
