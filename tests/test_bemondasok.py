"""A versenyirányító adatokból kiolvasott bemondásai: a 2026-12-23-i monzai futam valódi időzítésével."""
from pathlib import Path
import sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import bemondasok, mernok, pitwall


def gumi(**k):
    return [dict(dict(temps=[80, 82, 80], wear=.95, compound="MEDIUM"), **k) for _ in range(4)]


class Lejatszo:
    def __init__(self):
        self.b, self.t = bemondasok.Bemondo(), 1000.0

    def __call__(self, fazis, dt=1, nev="VERSENY", me=None, auto=None, extra=None, **ses):
        self.t += dt
        st = {"session": dict(name=nev, timeLeft=-1, maxLaps=None, wetAvg=0, rain=0, **{}) | ses,
              "me": dict(tyres=gumi(), speed=100) | (me or {})}
        return [x for x in self.b.lep(st, dict(phase=fazis, startIn=None) | (extra or {}),
                                      dict(inPit=False, pos=2, laps=0, gap=0, lapsBehind=0) | (auto or {}), self.t)]


class Bemondasok(unittest.TestCase):
    def test_visszaszamlalas(self):
        for box in (True, False):
            p, ki = Lejatszo(), []
            for hatra in range(65, 0, -1):          # 10:03:01 → 10:04:06
                ki += [(hatra, x) for x in p(0, extra=dict(startIn=hatra + .4), auto=dict(inPit=box))]
            self.assertEqual([x.code for _, x in ki], ["lmu_count_60", "lmu_count_30", "lmu_count_10"])
            for (h, _), n in zip(ki, (60, 30, 10)):
                self.assertLessEqual(abs(h - n), 1)
            self.assertEqual(ki[1][1].hu, "30 másodperc az indulásig.")   # a boxutcás rajt lehet szándékos: nincs figyelmeztetés
        self.assertEqual(ki[0][1].hu, "Egy perc az indulásig.")
        self.assertEqual(ki[1][1].hu, "30 másodperc az indulásig.")

    def test_nincs_utolagos_szamlalo(self):
        p = Lejatszo()
        self.assertEqual(p(0, extra=dict(startIn=22)), [])      # későn indult program: a 30-at nem mondja utólag
        self.assertEqual(p(0, extra=dict(startIn=None)), [])
        self.assertEqual(p(3), [])

    def test_nyitas(self):
        p = Lejatszo()
        self.assertEqual(p(0, nev="IDŐMÉRŐ"), [])
        self.assertIn("időmérő", p(5, nev="IDŐMÉRŐ", timeLeft=600)[0].hu)
        self.assertEqual(p(5, nev="IDŐMÉRŐ", timeLeft=599), [])
        p = Lejatszo()
        self.assertEqual(p(5, nev="SZABADEDZÉS"), [])           # menet közben csatlakoztunk

    def orak(self, nev, tol, **k):
        p, ki = Lejatszo(), []
        for t in range(tol, -1, -1):
            ki += [(t, x.hu) for x in p(5, nev=nev, timeLeft=t, **k)]
        return ki

    def test_orak(self):
        self.assertEqual([t for t, _ in self.orak("IDŐMÉRŐ", 600)], [300, 120])
        futam = self.orak("VERSENY", 900, auto=dict(gap=21.3))
        self.assertEqual([t for t, _ in futam], [450, 300])
        self.assertEqual(futam[0][1], "Féltáv! Még 7 és fél perc. Az első 21 másodperccel van előtted.")
        self.assertEqual([t for t, _ in self.orak("VERSENY", 6 * 3600)],
                         [18000, 14400, 10800, 7200, 3600, 1800, 600, 300])
        self.assertEqual([t for t, _ in self.orak("VERSENY", 300)], [])

    def test_korfutam(self):
        p, ki = Lejatszo(), []
        for k in range(12):
            ki += p(5, maxLaps=12, auto=dict(laps=k, pos=1))
        self.assertEqual([x.hu for x in ki], ["Féltáv! Még 6 kör."])

    def test_gumi(self):
        p = Lejatszo()
        me = lambda **k: dict(tyres=gumi()[:2] + [dict(gumi()[0], **k)] + gumi()[:1])
        ki = []
        for w in (.5, .41, .39, .38, .3, .24, .2):
            ki += p(5, me=me(wear=w))
        self.assertEqual([x.hu for x in ki], ["A bal hátsó gumi már csak 39 százalékos.", "A bal hátsó gumi már csak 24 százalékos."])
        p(5, me=dict(tyres=gumi(wear=1.0)))
        self.assertEqual(len(p(5, me=me(wear=.35))), 1)          # csere után újra figyel
        p, ki = Lejatszo(), []
        for _ in range(60):
            ki += p(5, me=me(temps=[100, 112, 100]))
        self.assertEqual([x.code for x in ki], ["tyre_hot"])
        p = Lejatszo()
        self.assertEqual([p(5, me=me(temps=[112] * 3)) for _ in range(5)] + [p(5)], [[]] * 6)   # rövid csúszás nem számít

    def test_palya(self):
        p, ki = Lejatszo(), []
        for v in [0] * 5 + [.1] * 5 + [.2] * 30 + [.4] * 60:
            ki += p(5, wetAvg=v)
        self.assertEqual([x.code for x in ki], ["slippery", "wrong_tyres"])
        p, ki = Lejatszo(), []
        for _ in range(60):
            ki += p(5, me=dict(tyres=gumi(compound="WET")))
        self.assertEqual([x.code for x in ki], ["wrong_tyres"])

    def test_korlatozo(self):
        p, ki = Lejatszo(), []
        p(5, auto=dict(inPit=True), extra=dict(limiter=True))
        for _ in range(20):
            ki += p(5, extra=dict(limiter=True))
        self.assertEqual([x.code for x in ki], ["limiter_off"])
        self.assertEqual([p(5, extra=dict(limiter=True)) for _ in range(30)], [[]] * 30)

    def test_minden_szoveg_ketnyelvu(self):
        for k in ("formacio_box", "green_pit", "pos_elso", "pb_best", "lap_deleted"):
            self.assertIn(k, mernok.SZOVEG["hu"])
            self.assertIn(k, mernok.SZOVEG["en"])

    def test_rajtig(self):
        class FD: pass
        fd, si = FD(), mock.Mock(mSession=10, mGamePhase=0)
        fd.serules_menet = ("x", 10)
        f = pitwall.Megosztott.rajtig if hasattr(pitwall, "Megosztott") else next(
            getattr(c, "rajtig") for c in vars(pitwall).values() if isinstance(c, type) and hasattr(c, "rajtig"))
        self.assertIsNone(f(fd, si))
        self.assertTrue(fd.rajt_var)
        fd.rajt_ido = (fd.serules_menet, time.monotonic(), time.monotonic() + 30)
        self.assertAlmostEqual(f(fd, si), 30, delta=.5)
        fd.serules_menet = ("y", 10)
        self.assertIsNone(f(fd, si))
        si.mGamePhase = 5
        self.assertIsNone(f(fd, si))
        self.assertFalse(fd.rajt_var)


if __name__ == "__main__":
    unittest.main()
