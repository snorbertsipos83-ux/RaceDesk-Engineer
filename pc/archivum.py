"""Versenymérnöki archívum: minden szakasz (edzés / időmérő / futam) és minden kör, pályánként és időpont
szerint, az akkori időjárással, gumi-, fék- és üzemanyag-adatokkal és a garázsbeállítással együtt.

Tárolás: RaceDesk_adatok/archivum/archivum.db (SQLite) – kereshető; a körök telemetria-nyoma
(sebesség, gáz, fék, kormány, fokozat a pálya mentén) külön, tömörítve: archivum/nyom/<szakasz>/<kor>.json.gz.
A mérnök kérdésekre válaszolva és a kiértékelésnél ebből dolgozik; a boxfal Archívum fülén vissza lehet nézni."""
import gzip
import zlib
import hashlib
import json
import os
import sqlite3
import threading
import time
from statistics import median

import setup_nevek

SEMA = """
CREATE TABLE IF NOT EXISTS szakaszok(
  id INTEGER PRIMARY KEY, kezd REAL, datum TEXT, palya TEXT, szakasz TEXT, auto TEXT, csapat TEXT, rajtszam TEXT,
  osztaly TEXT, forras TEXT DEFAULT 'elo', kulcs TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS korok(
  id INTEGER PRIMARY KEY, szakasz_id INTEGER, kor INTEGER, ido REAL, s1 REAL, s2 REAL, s3 REAL, ervenyes INTEGER,
  box INTEGER, t REAL, ora TEXT, hely INTEGER, oszt_hely INTEGER, uzemanyag REAL, fogyasztas REAL,
  levego REAL, palya_hom REAL, eso REAL, nedves REAL, felho REAL, szel REAL,
  gumi TEXT, fek TEXT, pulzus REAL, setup_id INTEGER, max_seb REAL,
  UNIQUE(szakasz_id, kor));
CREATE TABLE IF NOT EXISTS setupok(
  id INTEGER PRIMARY KEY, hash TEXT UNIQUE, adat TEXT, elso_t REAL);
CREATE TABLE IF NOT EXISTS meta(kulcs TEXT PRIMARY KEY, ertek TEXT);
CREATE TABLE IF NOT EXISTS erzesek(
  id INTEGER PRIMARY KEY, szakasz_id INTEGER, t REAL, kor INTEGER, szoveg TEXT, jelleg TEXT, fazis TEXT,
  sebesseg TEXT, setup_id INTEGER);
CREATE INDEX IF NOT EXISTS ix_sz_palya ON szakaszok(palya, auto, kezd);
CREATE INDEX IF NOT EXISTS ix_kor_sz ON korok(szakasz_id, kor);
"""


def _r(x, n=2):
    try:
        return None if x is None else round(float(x), n)
    except (TypeError, ValueError):
        return None


def _teljes(m, ido):
    """Teljes kör nyoma: a kör elejétől (első minta 3 mp-en belül) a végéig (utolsó minta ≈ köridő)."""
    return bool(m) and len(m) >= 30 and (m[0].get("t") or 0) < 3.0 and abs((m[-1].get("t") or 0) - (ido or 0)) < 1.5


class Archivum:
    def __init__(self, adatmappa):
        self.mappa = os.path.join(adatmappa, "archivum")
        os.makedirs(os.path.join(self.mappa, "nyom"), exist_ok=True)
        self.lock = threading.RLock()
        self.serult = None           # ha az adatbázis sérült volt: a félretett példány neve
        self._fuggo = []             # zárolás miatt még be nem írt körök
        ut = os.path.join(self.mappa, "archivum.db")
        try:
            self.db = sqlite3.connect(ut, check_same_thread=False, timeout=1)
            if self.db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check")
        except sqlite3.OperationalError:
            pass                      # zárolt, de nem sérült
        except sqlite3.DatabaseError:
            self.db.close()
            jel = time.strftime("serult-%Y%m%d-%H%M%S")
            for nev in ("archivum.db", "archivum.db-wal", "archivum.db-shm", "nyom"):     # a környomok is vele mennek: az új számozás ne írja felül őket
                if os.path.exists(os.path.join(self.mappa, nev)):
                    os.replace(os.path.join(self.mappa, nev), os.path.join(self.mappa, jel + "-" + nev))
            os.makedirs(os.path.join(self.mappa, "nyom"), exist_ok=True)
            self.serult = jel
            try:
                print(f"  A köridő-archívum sérült volt. Félretettem ({jel}), és új archívumot kezdtem.")
            except (UnicodeError, OSError):      # a konzol kódolása nem akaszthatja meg a helyreállítást
                pass
            self.db = sqlite3.connect(ut, check_same_thread=False, timeout=1)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript(SEMA)
            self.db.commit()
        self._setup_v2()
        self.akt = None              # az aktuális szakasz id-je
        self.akt_kulcs = None
        self.nyom_forras = None      # függvény: a legutóbb befejezett kör nyoma {"ts", "minta"} (a Feldolgozótól)
        self._utolso_nyom_ts = 0.0
        self.utolso_nyom = None      # a legutóbb elmentett kör nyoma (a coachnak)

    # ------------------------------------------------------------------ írás
    def szakasz(self, palya, szakasz, auto, csapat="", rajtszam="", osztaly="", *, restart=False):
        """Az élő szakasz kezdete (ha a pálya / szakasz / autó megváltozott, új szakasz)."""
        kulcs = (palya or "", szakasz or "", auto or "")
        if not restart and self.akt and self.akt_kulcs == kulcs:
            # Az élő rajtlista később érkezhet meg, mint az első telemetria.
            if rajtszam and str(rajtszam) != getattr(self, "_active_number", ""):
                with self.lock:
                    self.db.execute("UPDATE szakaszok SET rajtszam=? WHERE id=?", (str(rajtszam), self.akt))
                    self.db.commit()
                    self._active_number = str(rajtszam)
            return self.akt
        most = time.time()
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO szakaszok(kezd,datum,palya,szakasz,auto,csapat,rajtszam,osztaly,forras,kulcs) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (most, time.strftime("%Y-%m-%d %H:%M", time.localtime(most)), palya or "", szakasz or "", auto or "",
                 csapat or "", str(rajtszam or ""), osztaly or "", "elo", f"elo:{os.urandom(10).hex()}"))
            self.db.commit()
            self.utolso_nyom = None
            self._active_number = str(rajtszam or "")
            self.akt, self.akt_kulcs = cur.lastrowid, kulcs
        return self.akt

    def _setup_v2(self):
        """Egyszeri átállás (4.4): a beállítás-azonosítóból kimarad a tankolás és a becsült körszám; a csak ezekben
        eltérő régi beállítások összevonódnak."""
        with self.lock:
            if self.db.execute("SELECT 1 FROM meta WHERE kulcs='setup_v2'").fetchone():
                return
            regi = self.db.execute("SELECT id, adat FROM setupok ORDER BY id").fetchall()
            uj_id = {}
            for r in regi:
                tiszta = setup_nevek.azonosito_resz(json.loads(r["adat"]))
                adat = json.dumps(tiszta, ensure_ascii=False, sort_keys=True)
                h = hashlib.sha1(adat.encode("utf-8")).hexdigest()[:16]
                elso = next((i for i, hh in uj_id.values() if hh == h), None)
                if elso is None:
                    self.db.execute("UPDATE setupok SET hash=?, adat=? WHERE id=?", ("v2:" + h, adat, r["id"]))
                    uj_id[r["id"]] = (r["id"], h)
                else:
                    self.db.execute("UPDATE korok SET setup_id=? WHERE setup_id=?", (elso, r["id"]))
                    self.db.execute("DELETE FROM setupok WHERE id=?", (r["id"],))
            self.db.execute("UPDATE setupok SET hash=substr(hash,4) WHERE hash LIKE 'v2:%'")
            self.db.execute("INSERT INTO meta VALUES('setup_v2', ?)", (time.strftime("%Y-%m-%d %H:%M"),))
            self.db.commit()

    def setup_id(self, setup):
        """A garázsbeállítás (dict) azonosítója; ugyanaz a beállítás ugyanazt az id-t kapja."""
        if not isinstance(setup, dict) or not setup:
            return None
        setup = setup_nevek.azonosito_resz(setup)      # tankolás / becsült körszám nélkül: az nem beállítás-változtatás
        if not setup:
            return None
        adat = json.dumps(setup, ensure_ascii=False, sort_keys=True)
        h = hashlib.sha1(adat.encode("utf-8")).hexdigest()[:16]
        with self.lock:
            r = self.db.execute("SELECT id FROM setupok WHERE hash=?", (h,)).fetchone()
            if r:
                return r["id"]
            cur = self.db.execute("INSERT INTO setupok(hash,adat,elso_t) VALUES(?,?,?)", (h, adat, time.time()))
            self.db.commit()
            return cur.lastrowid

    def kor(self, k, idojaras=None, setup=None, szakasz_id=None):
        """Kör mentése. Ha az adatbázist más program zárolja, a kört megjegyezzük, és a következő mentésnél pótoljuk."""
        fuggo, self._fuggo = self._fuggo, []
        for x in fuggo:
            try:
                self._kor(*x)
            except sqlite3.OperationalError:
                self.db.rollback()
                self._fuggo.append(x)
        try:
            return self._kor(k, idojaras, setup, szakasz_id)
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) and "busy" not in str(e):
                raise
            self.db.rollback()
            if szakasz_id or self.akt:
                self._fuggo.append((dict(k), idojaras, setup, szakasz_id or self.akt))
            return None

    def _kor(self, k, idojaras=None, setup=None, szakasz_id=None):
        """Egy befejezett kör. k: kor, ido_s, s1, s2, uzemanyag_L, hely, box, kopas/nyomas/gumi hők/fék, pulzus…"""
        sid = szakasz_id or self.akt
        if not sid:
            return None
        ido = _r(k.get("ido_s"), 3)
        s1, s2 = _r(k.get("s1"), 3), _r(k.get("s2"), 3)
        s3 = _r(ido - s1 - s2, 3) if ido and s1 and s2 and ido > s1 + s2 else None
        w = idojaras or {}
        gumi = {"game": k.get("game"), "length": k.get("length"), "compound": k.get("compound"), "hom": k.get("gumi_hok_BE_JE_BH_JH"), "karkasz": k.get("karkasz"), "kopas": k.get("kopas"), "nyomas": k.get("nyomas")}
        with self.lock:
            elozo = self.db.execute("SELECT uzemanyag FROM korok WHERE szakasz_id=? AND kor<? ORDER BY kor DESC LIMIT 1",
                                    (sid, k.get("kor") or 0)).fetchone()
            fogy = None
            if elozo and elozo["uzemanyag"] is not None and k.get("uzemanyag_L") is not None:
                d = elozo["uzemanyag"] - k["uzemanyag_L"]
                fogy = _r(d) if 0 < d < 30 else None
            saved = self.db.execute(
                """INSERT INTO korok(szakasz_id,kor,ido,s1,s2,s3,ervenyes,box,t,ora,hely,oszt_hely,uzemanyag,fogyasztas,
                   levego,palya_hom,eso,nedves,felho,szel,gumi,fek,pulzus,setup_id,max_seb)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(szakasz_id,kor) DO NOTHING""",
                (sid, k.get("kor"), ido, s1, s2, s3, 1 if ido else 0, 1 if k.get("box") else 0, time.time(),
                 k.get("datum") or time.strftime("%H:%M:%S"), k.get("hely"), k.get("oszt_hely"), _r(k.get("uzemanyag_L")), fogy,
                 _r(w.get("levego_C"), 1), _r(w.get("palya_C"), 1), _r(w.get("eso"), 3), _r(w.get("nedvesseg"), 3),
                 _r(w.get("felho"), 3), _r(w.get("szel"), 1), json.dumps(gumi), json.dumps(k.get("fek")), _r(k.get("pulzus"), 0),
                 self.setup_id(setup) if isinstance(setup, dict) else None, _r(k.get("max_seb"), 1)))
            self.db.commit()
            if not saved.rowcount:
                return False
        # a kör telemetria-nyoma: a legutóbb befejezett kör mintái (a körszámozás a két forrásban eltérhet,
        # ezért időben párosítjuk: amit a Feldolgozó az utolsó 2 percben zárt le, és még nem használtunk fel)
        if szakasz_id is None and self.nyom_forras and k.get("kor") is not None:
            try:
                rec = self.nyom_forras()
            except Exception:
                rec = None
            vege = (rec or {}).get("minta") and rec["minta"][-1].get("t")
            illik = not ido or not vege or abs(vege - ido) < 1.5     # a nyom hossza egyezzen a köridővel
            if rec and illik and rec.get("ts", 0) > self._utolso_nyom_ts and time.time() - rec["ts"] < 120 and rec.get("minta"):
                self._utolso_nyom_ts = rec["ts"]
                if k.get("excluded"):
                    rec["minta"][0]["excluded"] = k["excluded"]
                self.nyom(k["kor"], rec["minta"], sid)
                self.utolso_nyom = {"szakasz": sid, "kor": k["kor"], "ido": ido, "minta": rec["minta"], "box": bool(k.get("box"))}
        return sid

    def nyom(self, kor, minta, sid=None):
        """A kör telemetria-nyoma (d, t, spd, thr, brk, str, gear mintái) tömörítve a lemezre."""
        sid = sid or self.akt
        if not sid or not minta:
            return
        mappa = os.path.join(self.mappa, "nyom", str(sid))
        try:
            os.makedirs(mappa, exist_ok=True)
            ut = os.path.join(mappa, f"{int(kor)}.json.gz")
            with gzip.open(ut + ".tmp", "wt", encoding="utf-8") as f:
                json.dump(minta, f, separators=(",", ":"))
            os.replace(ut + ".tmp", ut)
        except OSError:
            return
        if minta:
            mx = max((m.get("spd") or 0) for m in minta)
            with self.lock:
                self.db.execute("UPDATE korok SET max_seb=? WHERE szakasz_id=? AND kor=?", (round(float(mx), 1), sid, int(kor)))
                self.db.commit()

    def nyom_olvas(self, sid, kor):
        try:
            with gzip.open(os.path.join(self.mappa, "nyom", str(int(sid)), f"{int(kor)}.json.gz"), "rt", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, EOFError, ValueError, TypeError, zlib.error):
            return None

    # ------------------------------------------------------------------ régi napló importja
    def import_naplo(self, naplomappa):
        """A korábbi verziók naplófájljait (RaceDesk_adatok/naplo/*.json) egyszer beolvassa az archívumba."""
        db = 0
        with self.lock:
            if self.db.execute("SELECT 1 FROM meta WHERE kulcs='naplo_import'").fetchone():
                return 0                 # csak egyszer: utána az élő archívum minden szakaszt maga ment
            self.db.execute("INSERT INTO meta VALUES('naplo_import', ?)", (time.strftime("%Y-%m-%d %H:%M"),))
            self.db.commit()
            hatar = time.time()
        try:
            fajlok = sorted(f for f in os.listdir(naplomappa) if f.endswith(".json")
                            and os.path.getmtime(os.path.join(naplomappa, f)) < hatar - 5)
        except OSError:
            return 0
        for f in fajlok:
            kulcs = "naplo:" + f
            with self.lock:
                if self.db.execute("SELECT 1 FROM szakaszok WHERE kulcs=?", (kulcs,)).fetchone():
                    continue
            try:
                with open(os.path.join(naplomappa, f), encoding="utf-8") as fh:
                    n = json.load(fh)
            except (OSError, ValueError):
                continue
            if not n.get("korok"):
                continue
            try:
                kezd = time.mktime(time.strptime(n.get("kezdet", ""), "%Y-%m-%d %H:%M"))
            except ValueError:
                kezd = os.path.getmtime(os.path.join(naplomappa, f))
            with self.lock:
                cur = self.db.execute(
                    "INSERT INTO szakaszok(kezd,datum,palya,szakasz,auto,forras,kulcs) VALUES(?,?,?,?,?,?,?)",
                    (kezd, n.get("kezdet", ""), n.get("palya") or "", n.get("szakasz") or "", n.get("auto") or "", "naplo", kulcs))
                self.db.commit()
                sid = cur.lastrowid
            setup = n.get("setup") if isinstance(n.get("setup"), dict) else None
            for k in n["korok"]:
                self.kor(k, n.get("idojaras") or {}, setup, szakasz_id=sid)
            db += 1
        return db

    # ------------------------------------------------------------------ keresés
    def szurok(self):
        with self.lock:
            q = lambda m: [r[0] for r in self.db.execute(f"SELECT DISTINCT {m} FROM szakaszok WHERE {m}<>'' ORDER BY {m}")]
            return {"palyak": q("palya"), "autok": q("auto"), "szakaszok": q("szakasz")}

    def lista(self, palya="", auto="", szakasz="", szoveg="", tol="", ig="", db=200):
        """Szakaszok a szűrők szerint (a legújabb elöl), mindegyikhez a legjobb kör, a körszám és az időjárás."""
        felt, par = ["EXISTS(SELECT 1 FROM korok k WHERE k.szakasz_id=s.id)"], []
        for m, v in (("palya", palya), ("auto", auto), ("szakasz", szakasz)):
            if v:
                felt.append(f"s.{m}=?")
                par.append(v)
        if szoveg:
            felt.append("(s.palya LIKE ? OR s.auto LIKE ? OR s.szakasz LIKE ? OR s.datum LIKE ? OR s.csapat LIKE ?)")
            par += [f"%{szoveg}%"] * 5
        if tol:
            felt.append("s.datum>=?")
            par.append(tol)
        if ig:
            felt.append("s.datum<=?")
            par.append(ig + " 99")
        sql = f"""SELECT s.*, (SELECT COUNT(*) FROM korok k WHERE k.szakasz_id=s.id) korszam,
                  (SELECT MIN(ido) FROM korok k WHERE k.szakasz_id=s.id AND k.ervenyes=1 AND k.box=0) legjobb,
                  (SELECT kor FROM korok k WHERE k.szakasz_id=s.id AND k.ervenyes=1 AND k.box=0 ORDER BY ido LIMIT 1) legjobb_kor,
                  (SELECT AVG(levego) FROM korok k WHERE k.szakasz_id=s.id) levego,
                  (SELECT AVG(palya_hom) FROM korok k WHERE k.szakasz_id=s.id) palya_hom,
                  (SELECT MAX(eso) FROM korok k WHERE k.szakasz_id=s.id) eso,
                  (SELECT MAX(nedves) FROM korok k WHERE k.szakasz_id=s.id) nedves,
                  (SELECT COUNT(DISTINCT setup_id) FROM korok k WHERE k.szakasz_id=s.id AND setup_id IS NOT NULL) setupszam
                  FROM szakaszok s WHERE {' AND '.join(felt)} ORDER BY s.kezd DESC LIMIT ?"""
        with self.lock:
            ki = [dict(r) for r in self.db.execute(sql, par + [int(db)])]
        for x in ki:
            x["nyom_legjobb"] = x["legjobb_kor"] is not None and os.path.exists(
                os.path.join(self.mappa, "nyom", str(x["id"]), f"{x['legjobb_kor']}.json.gz"))
        return ki

    def szakasz_adat(self, sid):
        with self.lock:
            s = self.db.execute("SELECT * FROM szakaszok WHERE id=?", (int(sid),)).fetchone()
            if not s:
                return None
            korok = [dict(r) for r in self.db.execute("SELECT * FROM korok WHERE szakasz_id=? ORDER BY kor", (int(sid),))]
        for k in korok:
            for m in ("gumi", "fek"):
                try:
                    k[m] = json.loads(k[m]) if k[m] else None
                except ValueError:
                    k[m] = None
            k["nyom"] = os.path.exists(os.path.join(self.mappa, "nyom", str(int(sid)), f"{k['kor']}.json.gz"))
        # beállítás-változások a szakaszon belül, emberi nyelven
        setupok = self.setupok([k["setup_id"] for k in korok])
        elozo = None
        for k in korok:
            if k["setup_id"] and elozo and k["setup_id"] != elozo:
                k["valtozas"] = setup_nevek.kulonbseg(setupok.get(elozo), setupok.get(k["setup_id"]))
            if k["setup_id"]:
                elozo = k["setup_id"]
        return {"szakasz": dict(s), "korok": korok, "setupok": setupok,
                "setup_osszevetes": self.setup_osszevetes(s["palya"], s["auto"])}

    def setupok(self, idk):
        idk = sorted({i for i in idk if i})
        if not idk:
            return {}
        with self.lock:
            sorok = self.db.execute(f"SELECT id, adat FROM setupok WHERE id IN ({','.join('?' * len(idk))})", idk).fetchall()
        return {r["id"]: json.loads(r["adat"]) for r in sorok}

    # ------------------------------------------------------------------ a mérnöknek
    def osszefoglalo(self, palya, auto="", db=8):
        """Rövid, szöveges összefoglaló a mérnöknek: a pályán (az autóval) korábban futott szakaszok, a legjobb kör
        körülményei, és hogy melyik beállítással mentek a legjobb körök."""
        sz = self.lista(palya=palya, auto=auto, db=db + 1)
        sz = [s for s in sz if s["id"] != self.akt][:db]
        if not sz:
            return []
        ki = []
        for s in sz:
            ki.append({"datum": s["datum"], "szakasz": s["szakasz"], "auto": s["auto"], "korok": s["korszam"],
                       "legjobb": s["legjobb"], "levego_C": _r(s["levego"], 1), "palya_C": _r(s["palya_hom"], 1),
                       "eso": _r(s["eso"], 2), "nedves": _r(s["nedves"], 2)})
        with self.lock:
            par = [palya] + ([auto] if auto else [])
            r = self.db.execute(f"""SELECT k.*, s.datum, s.szakasz FROM korok k JOIN szakaszok s ON s.id=k.szakasz_id
                                    WHERE s.palya=? {'AND s.auto=?' if auto else ''} AND k.ervenyes=1 AND k.box=0
                                    ORDER BY k.ido LIMIT 1""", par).fetchone()
        if r:
            leg = {"ido": r["ido"], "datum": r["datum"], "szakasz": r["szakasz"], "kor": r["kor"], "levego_C": r["levego"],
                   "palya_C": r["palya_hom"], "nedves": r["nedves"], "uzemanyag_L": r["uzemanyag"]}
            if r["setup_id"]:
                leg["setup"] = self.setupok([r["setup_id"]]).get(r["setup_id"])
            ki.append({"minden_idok_legjobb_kore": leg})
        return ki

    def setup_osszevetes(self, palya, auto="", db=8):
        """A pályán (az autóval) használt beállítások összevetése: mindegyikkel hány tiszta kör, legjobb és
        jellemző (medián) köridő, milyen pálya-hőmérsékleten és üzemanyaggal, és mi változott az előzőhöz képest."""
        par = [palya] + ([auto] if auto else [])
        with self.lock:
            sorok = self.db.execute(f"""SELECT k.setup_id, k.ido, k.palya_hom, k.uzemanyag, k.t, s.datum, s.id sid FROM korok k
                JOIN szakaszok s ON s.id=k.szakasz_id WHERE s.palya=? {'AND s.auto=?' if auto else ''}
                AND k.ervenyes=1 AND k.box=0 AND k.setup_id IS NOT NULL AND k.ido>0 ORDER BY k.t""", par).fetchall()
        if not sorok:
            return []
        csop = {}
        for r in sorok:
            csop.setdefault(r["setup_id"], []).append(r)
        setupok = self.setupok(list(csop))
        ki, elozo = [], None
        for sid_, L in sorted(csop.items(), key=lambda x: x[1][0]["t"]):
            legjobb = min(r["ido"] for r in L)
            tiszta = [r["ido"] for r in L if r["ido"] <= legjobb * 1.05]     # a lassú (forgalom, hiba) köröket kihagyjuk
            ph = [r["palya_hom"] for r in L if r["palya_hom"] is not None]
            uz = [r["uzemanyag"] for r in L if r["uzemanyag"] is not None]
            e = {"setup": sid_, "elso": L[0]["datum"], "korok": len(L), "legjobb": round(legjobb, 3),
                 "median": round(median(tiszta), 3), "palya_C": round(sum(ph) / len(ph), 1) if ph else None,
                 "uzemanyag_L": round(sum(uz) / len(uz), 1) if uz else None, "szakaszok": len({r["sid"] for r in L})}
            if elozo is not None:
                e["valtozas"] = setup_nevek.kulonbseg(setupok.get(elozo["setup"]), setupok.get(sid_))
                e["valtozas_szoveg"] = setup_nevek.szovegesen(e["valtozas"], 6)
                e["median_kul_elozohoz"] = round(e["median"] - elozo["median"], 3)
            ki.append(e)
            elozo = e
        return ki[-db:]

    def szakasz_setup_hatas(self, sid, uj, regi, min_kor=3, *, details=False):
        """Ugyanabban a szakaszban: az új beállítással futott tiszta körök mediánja mínusz a régié (negatív = gyorsabb)."""
        with self.lock:
            sor = lambda x: [r["ido"] for r in self.db.execute(
                "SELECT ido FROM korok WHERE szakasz_id=? AND setup_id=? AND ervenyes=1 AND box=0 AND ido>0", (sid, x))]
            a, b = sor(uj), sor(regi)
        if len(a) < min_kor or len(b) < min_kor:
            return None
        lj = min(a + b)
        a2, b2 = [x for x in a if x <= lj * 1.05], [x for x in b if x <= lj * 1.05]
        if len(a2) < min_kor or len(b2) < min_kor:
            return None
        delta=round(median(a2)-median(b2),3)
        if not details:
            return delta
        def mad(xs):
            centre=median(xs)
            return median(abs(t-centre) for t in xs)
        new,old=mad(a2),mad(b2)
        return delta, abs(delta)<=max(.1,round(new+old,3)), old-new>.05

    def legjobb_nyom(self, palya, auto="", szakasz_id=None, kiveve=None):
        """A legjobb érvényes, teljes nyommal mentett kör: a megadott szakaszból, vagy (szakasz_id nélkül) a pályán
        valaha futott legjobb. kiveve: (szakasz, kör), amit ki kell hagyni. → {"minta", "ido", "datum", "szakasz", "kor"} vagy None."""
        felt, par = ["k.ervenyes=1", "k.box=0", "k.ido>0"], []
        if szakasz_id:
            felt.append("k.szakasz_id=?")
            par.append(szakasz_id)
        else:
            felt.append("s.palya=?")
            par.append(palya)
            if auto:
                felt.append("s.auto=?")
                par.append(auto)
        with self.lock:
            sorok = self.db.execute(f"""SELECT k.szakasz_id, k.kor, k.ido, s.datum, s.szakasz FROM korok k JOIN szakaszok s ON s.id=k.szakasz_id
                                       WHERE {' AND '.join(felt)} ORDER BY k.ido, k.id""", par).fetchall()
        for r in sorok:
            if kiveve and (r["szakasz_id"], r["kor"]) == tuple(kiveve):
                continue
            m = self.nyom_olvas(r["szakasz_id"], r["kor"])
            if _teljes(m, r["ido"]):
                return {"minta": m, "ido": r["ido"], "datum": r["datum"], "szakasz": r["szakasz"], "kor": r["kor"], "szakasz_id": r["szakasz_id"]}
        return None

    def szakasz_nyomai(self, sid, db=6):
        """A szakasz utolsó tiszta, teljes köreinek nyomai (a vezetés egyenletességéhez)."""
        with self.lock:
            sorok = self.db.execute("""SELECT kor, ido FROM korok WHERE szakasz_id=? AND ervenyes=1 AND box=0 AND ido>0
                                       ORDER BY kor DESC""", (sid,)).fetchall()
        ki = []
        for r in sorok:
            m = self.nyom_olvas(sid, r["kor"])
            if _teljes(m, r["ido"]):
                ki.append(m)
            if len(ki) >= db:
                break
        return ki

    def erzes(self, kor, szoveg, e, setup_id=None):
        """A pilóta visszajelzése az autóról (az aktuális szakaszhoz és beállításhoz)."""
        if not self.akt:
            return
        with self.lock:
            if setup_id is None:
                r = self.db.execute("SELECT setup_id FROM korok WHERE szakasz_id=? AND setup_id IS NOT NULL ORDER BY kor DESC LIMIT 1",
                                    (self.akt,)).fetchone()
                setup_id = r["setup_id"] if r else None
            self.db.execute("INSERT INTO erzesek(szakasz_id,t,kor,szoveg,jelleg,fazis,sebesseg,setup_id) VALUES(?,?,?,?,?,?,?,?)",
                            (self.akt, time.time(), kor, str(szoveg)[:300], e["jelleg"], e.get("fazis"), e.get("sebesseg"), setup_id))
            self.db.commit()

    def erzesek(self, palya, auto="", db=12):
        """A pilóta visszajelzései ezen a pályán (ezzel az autóval), a legújabb elöl, dátummal."""
        with self.lock:
            sor = self.db.execute(
                "SELECT e.*, s.datum, s.szakasz FROM erzesek e JOIN szakaszok s ON s.id=e.szakasz_id "
                "WHERE s.palya=? AND (?='' OR s.auto=?) ORDER BY e.t DESC LIMIT ?", (palya or "", auto or "", auto or "", db)).fetchall()
        return [{"datum": r["datum"], "szakasz": r["szakasz"], "kor": r["kor"], "mondta": r["szoveg"], "jelleg": r["jelleg"],
                 "fazis": r["fazis"], "sebesseg": r["sebesseg"], "setup_id": r["setup_id"],
                 "ez_a_szakasz": r["szakasz_id"] == self.akt} for r in sor]

    def zar(self):
        with self.lock:
            try:
                self.db.close()
            except sqlite3.Error:
                pass
