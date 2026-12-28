"""4.0.19: a 2026-12-28-i Monza futam naplójából előkerült rádióhibák."""
import os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc"))
import ket_hang, mernok, pitwall

OK = dict(tires=[1] * 4, suspension=[0.0] * 4, body=dict(aero=0.0))


class Alap(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.m = m = mernok.Mernok(dict(nyelv="hu", jatek="lmu"), self.d)
        m.naplo = Mock()
        self.auto = dict(me=True, pos=9, cls="GT3", id=0, inPit=False)
        self.ido = 1000.0
        self.st = dict(me=dict(damage={}, lap=5), session=dict(name="VERSENY"), trackLen=5780.6, cars=[self.auto], damageRest=OK)

    def kodok(self):
        return [x["code"] for x in self.m.uzenetek]


class Utkozes(Alap):
    def lep(self, mp, **dmg):
        """Egy adatfrissítés adott idő múlva."""
        self.ido += mp
        self.st["me"]["damage"] = dict(dict(dent=[0] * 8, wheels=[dict(flat=False, detached=False)] * 4), **dmg)
        self.st["damageStamp"] = self.ido
        with patch("mernok.time.monotonic", return_value=self.ido), patch("mernok.time.time", return_value=self.ido):
            self.m._biztonsag(self.st, self.auto, 5)
        self.m.elozo = dict(me=dict(damage=self.st["me"]["damage"]), rest=self.st["damageRest"])

    def test_surolas_nema_es_nem_tilt(self):
        self.lep(0); azon = self.m._tanacs_id if hasattr(self.m, "_tanacs_id") else 0
        self.lep(1, impactAgo=.1, impactMag=132)
        self.assertEqual(self.kodok(), [])
        self.assertFalse(self.m._veszely["hold"])
        self.assertEqual(getattr(self.m, "_tanacs_id", 0), azon)

    def test_nagyobb_utkozes_utan_megmondja_hogy_nincs_baj(self):
        self.lep(0); azon = getattr(self.m, "_tanacs_id", 0)
        self.lep(1, impactAgo=.1, impactMag=520)
        self.assertEqual(self.kodok(), ["impact"])
        self.assertTrue(self.m._veszely["check"])
        self.assertEqual(getattr(self.m, "_tanacs_id", 0), azon)          # a mérnök tanácsa megmarad
        self.lep(2, impactAgo=2.1, impactMag=520)
        self.assertEqual(self.kodok(), ["impact"])
        self.lep(3, impactAgo=5.1, impactMag=520)
        self.assertEqual(self.kodok(), ["impact", "impact_ok"])
        self.lep(3, impactAgo=8.1, impactMag=520)
        self.assertEqual(self.kodok(), ["impact", "impact_ok"])
        self.assertFalse(self.m._veszely["hold"])

    def test_uj_serulesnel_nincs_rendben(self):
        self.lep(0)
        self.lep(1, impactAgo=.1, impactMag=934)
        for _ in range(8):
            self.lep(2, impactAgo=3, impactMag=934, dent=[0, 0, 0, 0, 1, 0, 0, 0])
        self.assertNotIn("impact_ok", self.kodok())

    def test_friss_adat_nelkul_nem_allitja(self):
        self.st["damageRest"] = None
        self.lep(0)
        self.lep(1, impactAgo=.1, impactMag=934)
        for _ in range(10):
            self.lep(2, impactAgo=9, impactMag=934)
        self.assertNotIn("impact_ok", self.kodok())

    def test_naplo_ereje(self):
        s = '<Incident et="377.6">N(9) reported contact (103.83) with another vehicle L(3)</Incident>'
        self.assertLess(mernok.kontakt_ereje(s), mernok.UTKOZES_HATAR)
        self.assertLess(mernok.UTKOZES_HATAR, 643)           # a legkisebb, ami a naplókban sérülést okozott


class Helyezes(Alap):
    def lep(self, t, pos, elozo, fazis=5):
        self.auto["pos"] = pos
        self.m._pozicio = pos
        with patch("mernok.time.time", return_value=t):
            self.m._helyezes(self.st, self.auto, dict(pos=elozo), {}, fazis)

    def helyek(self):
        return [x["position"] for x in self.m.uzenetek if x["kind"] == "pos"]

    def test_gyors_egymasutan_sem_marad_el(self):
        self.lep(1000, 8, 8); self.lep(1001, 7, 8); self.lep(1005, 6, 7)
        self.assertEqual(self.helyek(), [7])
        self.lep(1009.5, 6, 6)
        self.assertEqual(self.helyek(), [7, 6])
        self.lep(1030, 6, 6)
        self.assertEqual(self.helyek(), [7, 6])

    def test_oda_vissza_nem_szol(self):
        self.lep(1000, 8, 8); self.lep(1001, 7, 8); self.lep(1003, 8, 7); self.lep(1004, 7, 8); self.lep(1020, 7, 7)
        self.assertEqual(self.helyek(), [7])

    def test_felbeszakadt_ujra_de_nem_orokke(self):
        self.lep(1000, 8, 8); self.lep(1001, 7, 8)
        for i in range(1, 6):
            self.m.radio_naplo(self.m.uzenetek[-1], "interrupted")
            self.lep(1001 + 10 * i, 7, 7)
        self.assertEqual(self.helyek(), [7, 7, 7])


class Ervenytelen(Alap):
    def test_azonnal_es_egyszer(self):
        self.m.korok = [dict(kor=4)]
        self.st["me"]["systems"] = dict(invalid=True)
        for regi in (False, True, True):
            self.m._ervenytelen(self.st, self.auto, dict(me=dict(lap=5, systems=dict(invalid=regi))), 5)
        self.assertEqual(self.kodok(), ["lap_deleted"])
        self.assertEqual(self.m._ervenytelen_szolt, 5)

    def test_boxban_es_korvaltaskor_nem(self):
        self.m.korok = [dict(kor=4)]
        self.st["me"]["systems"] = dict(invalid=True)
        self.m._ervenytelen(self.st, self.auto, dict(me=dict(lap=4, systems=dict(invalid=False))), 5)
        self.auto["inPit"] = True
        self.m._ervenytelen(self.st, self.auto, dict(me=dict(lap=5, systems=dict(invalid=False))), 5)
        self.assertEqual(self.kodok(), [])


class Sarga(Alap):
    def lep(self, t, jel):
        with patch("mernok.time.time", return_value=t):
            self.m._sarga(self.st, self.auto, [jel, 11, 11], 1, lambda i: i + 1)

    def test_felvillanas(self):
        self.lep(1000, 1); self.lep(1000.6, 11); self.lep(1001.7, 11)
        self.assertEqual(self.kodok(), ["sector_yellow_most", "sector_clear"])

    def test_megmarado(self):
        for t in (1000, 1001, 1001.6, 1005):
            self.lep(t, 1)
        self.assertEqual(self.kodok(), ["sector_yellow_most", "sector_yellow_here"])


class Hangok(unittest.TestCase):
    def test_minden_uj_mondat_kesz_felvetel(self):
        c = ket_hang.betolt()
        def sz(**m): return [(s, t) for s, t, _ in c.reszek(m, "8")]
        self.assertEqual(sz(kind="flag", code="sector_yellow_most", sector=1, hu="Sárga zászló!"), [("igazgato", "Sárga zászló!")])
        self.assertEqual(sz(kind="dmg", code="impact_ok", hu="Rendben vagyunk, nincs új sérülés."), [("mernok", "Rendben vagyunk.")])
        v = sz(kind="rc", code="lmu_finished", hu="Célba értél. Helyezés: P6.")
        self.assertEqual(v[-2:], [("mernok", "Helyezés,"), ("mernok", "P6.")])
        self.assertEqual(v[0][0], "igazgato")


if __name__ == "__main__":
    unittest.main()
