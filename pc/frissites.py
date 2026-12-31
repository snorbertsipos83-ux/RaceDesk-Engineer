"""Frissítés foltokkal (csak a telepített változatban).

A GitHubon lévő jegyzék (frissites.json) minden programfájl SHA-256 lenyomatát tartalmazza. Ezt összevetjük a
telepített fájlokkal, és csak a megváltozottakat töltjük le. Minden letöltött fájlt a lenyomatával ellenőrzünk;
ha egy is eltér, az egész frissítést eldobjuk. A letöltés a frissites_var mappába megy, a cserét az indító végzi
újraindításkor (a futó program fájljait nem írjuk felül menet közben).
"""
import hashlib
import re
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

JEGYZEK_URL = os.environ.get("RACEDESK_JEGYZEK_URL") or \
    "https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/frissites/frissites.json"
ELLENORZES_MP = 6 * 3600


def telepitett():
    """A telepítővel feltett változat fut-e (csak annál van foltfrissítés)."""
    return bool(os.environ.get("RACEDESK_TELEPITES")) and not os.environ.get("RACEDESK_PREVIEW")


def _auto_flag():
    return os.path.join(os.environ.get("RACEDESK_ADAT",""),"github-auto.enabled")

def auto_enabled():
    return bool(telepitett() and os.environ.get("RACEDESK_ADAT") and os.path.isfile(_auto_flag()))

def set_auto(enabled):
    if not telepitett() or not os.environ.get("RACEDESK_ADAT"):
        return
    if enabled:
        with open(_auto_flag(),"w",encoding="ascii") as f:
            f.write("1")
    elif os.path.isfile(_auto_flag()):
        os.remove(_auto_flag())

def verzio_tuple(v):
    try:
        base, _, tag = str(v).partition("-")
        parts = tuple(int(x) for x in base.split("."))
        if not tag:
            return parts+(0,)
        name, _, number = tag.partition(".")
        return parts+({"alpha":-3,"beta":-2,"rc":-1}[name],int(number))
    except (ValueError, KeyError):
        return (0,)


def signed_bytes(j):
    return json.dumps({k:v for k,v in j.items() if k not in ("signature","commit","forras")},
                      sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")

def verify_release(j):
    import base64
    commit=j.get("commit","")
    repo="snorbertsipos83-ux/RaceDesk-Engineer"
    if (not re.fullmatch("[a-f0-9]{40}",commit)
        or j.get("forras")!="https://raw.githubusercontent.com/"+repo+"/"+commit+"/pc/"
        or j.get("telepito")!="https://github.com/"+repo+"/releases/download/app/RaceDesk-Engineer-Setup.exe"
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",j.get("verzio",""))):
        raise ValueError("Érvénytelen kiadási forrás")
    sig=base64.b64decode(j.get("signature",""),validate=True)
    if len(sig)!=384:raise ValueError("Hiányzó vagy hibás aláírás")
    # Only the digest and signature are supplied on stdin. The command is fixed.
    cmd="""$ErrorActionPreference='Stop'
$r=New-Object System.Security.Cryptography.RSACryptoServiceProvider
$r.PersistKeyInCsp=$false
$r.FromXmlString('<RSAKeyValue><Modulus>spX3OWGzv6yTFGe+XNIGgvMEx0njP3dzj+Tww/8gs5SU/v43zuT18w6JW4QA9pD1Vibwb17a5ZukAIQBCJvUWn+8r+hcDIBxOcAI1UOSSHorZxGH15FRJLwCBX5aIr1vJ8KBSqNSyGFNkA6cHTh2R0eYrQKWSSk6lPplpJ9YBGTryZUjC4I0M26E/Ql/oZtCv0Pr8jA5EHTlo+2SFwu1IEOgu2+OXTMXF3rWNj4IE4ZdEZGZDz5aRplzltVQ8zNF4dCsxwDdwv1/8vgq1Eg2DnBslAi0nK4/lF00TXheONm0Ze6/0MuoSY0iARlCiPTXthD46AKGjtQFyIrtL7kvllTCbgQJgU4YJDNEqbhefH4srqJDHcZPVvytSWdBf9IeIb7+AWSjJFKD+qGvcUHnOYDI4xVEkmquDAWVYepxKEgsKrgr+IPCUd3FR+KNc8xhwtnWPaV17EP7NgGzjKFi5rQi09AlBdEL2wUA1wqk7e4DXibTxO6oGuwBU2t1H9qt</Modulus><Exponent>AQAB</Exponent></RSAKeyValue>')
$d=[Convert]::FromBase64String([Console]::ReadLine())
$s=[Convert]::FromBase64String([Console]::ReadLine())
if(!$r.VerifyHash($d,[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'),$s)){exit 1}
exit 0"""
    payload=base64.b64encode(hashlib.sha256(signed_bytes(j)).digest())+b"\n"+base64.b64encode(sig)+b"\n"
    exe=os.path.join(os.environ["SystemRoot"],"System32","WindowsPowerShell","v1.0","powershell.exe")
    if subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",cmd],input=payload,
                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=18,creationflags=0x08000000).returncode:
        raise ValueError("A frissítés aláírása hibás")

def _letolt(url, idokorlat=20):
    kerdes = urllib.request.Request(url, headers={"User-Agent": "RaceDesk-Engineer", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(kerdes, timeout=idokorlat) as v:
        return v.read()


def _lenyomat_fajl(ut):
    h = hashlib.sha256()
    with open(ut, "rb") as f:
        for d in iter(lambda: f.read(65536), b""):
            h.update(d)
    return h.hexdigest()


class Frissito:
    def __init__(self, sajat_verzio):
        self.sajat = sajat_verzio
        self.app = os.path.join(os.environ.get("RACEDESK_TELEPITES", ""), "app")
        self.lock = threading.Lock()
        self.allapot = {"telepitett": telepitett(), "verzio": sajat_verzio, "uj": None, "fajlok": 0, "meret": 0,
                        "teljes_kell": False, "folyamat": "", "hiba": "", "ellenorizve": None}
        self.jegyzek = None
        self.terv = None
        if telepitett():
            threading.Thread(target=self._idozito, daemon=True).start()

    def _idozito(self):
        time.sleep(20)          # induláskor ne a frissítéssel kezdjünk
        while True:
            try:
                result=self.ellenoriz()
                if result.get("uj") and not result.get("teljes_kell") and auto_enabled():
                    self.frissit(ujrainditas=False, automatic=True)
            except Exception as e:
                with self.lock:
                    self.allapot["hiba"] = f"Nem sikerült ellenőrizni: {e}"[:200]
            time.sleep(ELLENORZES_MP)

    def adatok(self):
        with self.lock:
            return dict(self.allapot)

    def kulonbseg(self, jegyzek):
        """(letöltendő relatív utak, törlendők, összméret) – a helyi fájlok lenyomata alapján."""
        files = jegyzek.get("fajlok")
        required = {"pitwall.py", "mernok.py", "frissites.py", "web/index.html", "web/auto3d.js"}
        if not isinstance(files, dict) or not required.issubset(files):
            raise ValueError("Hiányos frissítési fájllista")
        seen = set()
        for rel, item in files.items():
            if (not isinstance(rel, str) or not rel or rel.casefold() in seen
                    or any(c in rel for c in ("\\", ":", "\x00"))
                    or any(not part or part.endswith((".", " ")) for part in rel.split("/"))
                    or not isinstance(item, dict)
                    or not re.fullmatch("[a-f0-9]{64}", str(item.get("sha256", "")))
                    or type(item.get("meret", 0)) is not int or item.get("meret", 0) < 0):
                raise ValueError("Hibás fájl a frissítési jegyzékben")
            seen.add(rel.casefold())
        kell, meret = [], 0
        for rel, adat in files.items():
            helyi = os.path.join(self.app, rel)
            if not os.path.isfile(helyi) or _lenyomat_fajl(helyi) != adat["sha256"]:
                kell.append(rel)
                meret += adat.get("meret", 0)
        # Absence alone never authorizes deleting a locally installed file.
        return kell, [], meret

    def ellenoriz(self):
        if not telepitett():
            return self.adatok()
        try:
            j = json.loads(_letolt(JEGYZEK_URL))
            verify_release(j)
            uj = j["verzio"]
            if not isinstance(uj, str) or verzio_tuple(uj) == (0,) or not j.get("forras"):
                raise ValueError("Hibás frissítési jegyzék")
            teljes = int(j.get("indito_min", 1)) > int(os.environ.get("RACEDESK_INDITO", "1") or 1)
            kell, torol, meret = self.kulonbseg(j)
            if teljes:
                kell, torol, meret = [], [], 0
        except Exception as exc:
            with self.lock:
                self.jegyzek = self.terv = None
                self.allapot.update(uj=None, fajlok=0, meret=0, teljes_kell=False, telepito=None,
                                    hiba=f"Nem sikerült ellenőrizni: {exc}"[:200])
            raise
        with self.lock:
            self.jegyzek = j
            self.terv = (kell, torol)
            ujabb = verzio_tuple(uj) > verzio_tuple(self.sajat) and (kell or torol or teljes)
            self.allapot.update({"uj": uj if ujabb else None, "fajlok": len(kell) + len(torol), "meret": meret,
                                 "teljes_kell": bool(ujabb and teljes), "telepito": j.get("telepito"),
                                 "ellenorizve": time.time(), "hiba": ""})
        return self.adatok()

    def frissit(self, ujrainditas=True, automatic=False):
        """Letölti a megváltozott fájlokat, ellenőrzi, előkészíti, majd újraindítja a programot."""
        with self.lock:
            j, terv = self.jegyzek, self.terv
            if (not j or not terv or not any(terv) or self.allapot.get("teljes_kell")
                    or self.allapot.get("folyamat") or not j.get("verzio")
                    or verzio_tuple(j["verzio"]) <= verzio_tuple(self.sajat)):
                return False
            if automatic:
                commit=str(j.get("commit",""))
                if not auto_enabled() or not re.fullmatch("[0-9a-f]{40}",commit) or j.get("forras") != "https://raw.githubusercontent.com/snorbertsipos83-ux/RaceDesk-Engineer/"+commit+"/pc/":
                    return False
                if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",j["verzio"]):
                    return False
                if os.path.exists(os.path.join(os.environ["RACEDESK_TELEPITES"],"frissites_var","kesz.json")):
                    return False
            self.allapot["folyamat"] = "letöltés"
        kell, torol = terv
        telep = os.environ["RACEDESK_TELEPITES"]
        var = os.path.join(telep, "frissites_var")
        try:
            import shutil
            shutil.rmtree(var, ignore_errors=True)
            os.makedirs(var, exist_ok=True)
            for n, rel in enumerate(kell, 1):
                adat = _letolt(j["forras"] + "/".join(urllib.request.quote(r) for r in rel.split("/")), 60)
                if hashlib.sha256(adat).hexdigest() != j["fajlok"][rel]["sha256"]:
                    raise ValueError(f"sérült letöltés: {rel}")
                hova = os.path.join(var, "fajlok", rel)
                os.makedirs(os.path.dirname(hova), exist_ok=True)
                with open(hova, "wb") as f:
                    f.write(adat)
                with self.lock:
                    self.allapot["folyamat"] = f"letöltés {n}/{len(kell)}"
            import sqlite3
            root=os.environ.get("RACEDESK_ADAT")
            if root and os.path.isdir(root):
                backup=os.path.join(os.environ["LOCALAPPDATA"],"RaceDesk-Backups",time.strftime("%Y%m%d-%H%M%S")+"-pre-update")
                os.makedirs(backup,exist_ok=False)
                for rel in ("beallitasok.json","kanyarnevek.json","tudasbazis.md","archivum","hang","naplo","telemetria","radio21.sqlite"):
                    src=os.path.join(root,rel)
                    dest=os.path.join(backup,rel)
                    if os.path.isdir(src):
                        shutil.copytree(src,dest,ignore=shutil.ignore_patterns("archivum.db*"))
                    elif os.path.isfile(src) and not rel.endswith(".sqlite"):
                        if rel=="beallitasok.json":
                            with open(src,encoding="utf-8-sig") as srcfile:cfg=json.load(srcfile)
                            with open(dest,"w",encoding="utf-8") as dstfile:
                                json.dump({k:v for k,v in cfg.items() if not k.endswith("_api_kulcs")},dstfile)
                        else:shutil.copy2(src,dest)
                for rel in ("archivum/archivum.db","radio21.sqlite"):
                    if os.path.isfile(os.path.join(root,rel)):
                        a=sqlite3.connect(os.path.join(root,rel))
                        b=sqlite3.connect(os.path.join(backup,rel))
                        ep=False
                        try:
                            a.backup(b)
                            ep=b.execute("pragma integrity_check").fetchone()[0]=="ok"
                        except sqlite3.OperationalError:
                            raise                        # zárolt: most ne frissítsünk
                        except sqlite3.DatabaseError:
                            pass
                        finally:
                            b.close()
                            a.close()
                        if not ep:                       # sérült eredeti: változatlanul elmentjük, a (javító) frissítés mehet
                            shutil.copy2(os.path.join(root,rel),os.path.join(backup,rel))
            jel = os.path.join(var, "kesz.json")
            with open(jel + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"verzio": j["verzio"], "fajlok": kell, "torol": torol}, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(jel + ".tmp", jel)            # ez jelzi: minden megvan (félbeírt jelzőfájl nem maradhat)
        except Exception as e:
            import shutil
            shutil.rmtree(var, ignore_errors=True)
            with self.lock:
                self.allapot.update({"folyamat": "", "hiba": f"A frissítés nem sikerült: {e}"[:200]})
            return False
        with self.lock:
            self.allapot["folyamat"] = "a következő indításkor" if automatic else "újraindítás"
        if ujrainditas:
            threading.Thread(target=self._ujraindit, daemon=True).start()
        return True

    def _ujraindit(self):
        time.sleep(1.0)          # a válasz még kimenjen a böngészőnek
        args = [a for a in sys.argv[1:] if a not in ("--nincs-ablak", "--frissitve")]
        try:
            indito = json.loads(os.environ.get("RACEDESK_INDITO_PARANCS") or "") or [sys.executable]
        except ValueError:
            indito = [sys.executable]
        uj = indito + args + ["--nincs-ablak", "--frissitve"]   # a megnyitott ablak marad, és újratölt
        # konzolos indításnál új konzolablak; az ablakos (telepített) változatnál semmi fekete ablak
        jelzok = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.environ.get("RACEDESK_KONZOL") == "1" else 0
        subprocess.Popen(uj, creationflags=jelzok, close_fds=True)
        os._exit(0)
