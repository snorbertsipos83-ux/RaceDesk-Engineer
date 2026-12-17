"""RaceDesk 3 regressions. Offline only."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import atlasz
import coach
import edzo
import frissites
import mernok
import radiotar
import tervezo


class FinalLap(unittest.TestCase):
    def setUp(self):
        m = self.engine = mernok.Mernok.__new__(mernok.Mernok)
        m.korok = []
        m.beall = {}
        m.archiv = m.naplo = Mock()
        m.mond = Mock()
        self.me = dict(fuel=4.05, fuelPerLap=3, fuelCap=95, lap=11, lastLap=100, best=99)
        self.car = dict(pos=2, total=50000, cls="GT3", laps=10, lapDist=0, me=True)
        self.st = dict(session=dict(name="VERSENY", maxLaps=11, timeLeft=-1),
                       me=self.me, cars=[self.car], trackLen=5000)

    def test_do_not_box_at_finish(self):
        self.engine._kor_vege(self.st, self.car, self.me)
        self.assertIsNone(self.engine.strategy_error)
        self.assertEqual(self.engine.strat["kiallas"], 0)
        self.engine.mond.assert_not_called()

    def test_genuine_last_stop(self):
        self.st["session"]["maxLaps"] = 15
        self.engine._kor_vege(self.st, self.car, self.me)
        self.assertEqual(self.engine.strat["ablak"], [11,11])
        self.assertEqual(sum(c.args[2]=="ablakvege" for c in self.engine.mond.call_args_list), 1)

    def test_no_guess(self):
        for fuel in (None, float("nan"), -1):
            self.me["fuel"] = fuel
            self.assertIsNone(tervezo.boxterv(self.st, self.car, 100, None))

    def test_energy_uncertainty(self):
        self.me["ve"] = .04
        def ask(consumption):
            box = tervezo.boxterv(self.st, self.car, 100, consumption)
            return radiotar.answer("finish", self.st, {"box":box}, {}, "hu")
        self.assertIsNone(ask(None))
        self.assertIn("nem elég", ask(.08)[0])
        self.assertIn("kiérünk", ask(.02)[0])

    def test_stale_fcy(self):
        self.engine.strat = dict(kiallas=1, ablak=[7,9])
        self.engine._strat_fcy(self.st,self.car)
        self.engine.mond.assert_not_called()


class Atlas(unittest.TestCase):
    def test_layouts(self):
        self.assertEqual(len(atlasz.VENUES),20)
        self.assertEqual(sum(len(x.split()) for _,_,x in atlasz.VENUES),41)
        for name,_,_ in atlasz.VENUES:
            self.assertEqual(atlasz.identify(name)["name"],name)
        self.assertIsNone(atlasz.identify("Watkins Glen International")["layout"])
        self.assertEqual(atlasz.identify("Watkins Glen Short")["layout"],"WatkinsGlenShort")
        self.assertEqual(atlasz.identify("Spa-Francorchamps Endurance")["layout"],"SpaEnd")
        self.assertEqual(atlasz.identify("Spaulding"),{})

    def test_no_mirroring_or_extrapolation(self):
        one = dict(trace=[atlasz.measurement(2, 6, 2, 100)]*100)
        two = dict(trace=[atlasz.measurement(9, -5, -1, 100)])
        self.assertEqual(atlasz.coverage([one],100)["paired"],0)
        self.assertEqual(atlasz.coverage([one,two],100)["widths"],[[0,11,1]])
        self.assertEqual(atlasz.coverage([one,two]*2,100)["repeat"],1)
        self.assertEqual(atlasz.measurement(10, -5, 1, 100),{})
        self.assertEqual(atlasz.measurement(10, math.nan, 1, 100),{})

    def test_fast_arc(self):
        arc=[dict(d=i,x=100*math.sin(i/100),z=100*math.cos(i/100),thr=100,spd=220)
             for i in range(0,160,5)]
        self.assertFalse(coach.kanyarok(arc,160))
        bend, = atlasz.bends(arc,160)
        self.assertTrue(bend["flat"])
        self.assertAlmostEqual(bend["radius"],100,delta=2)

    def test_linked_exit(self):
        self.assertIsNone(edzo.reason(dict(ido_kul=.091, linkedDelta=-.051, fekpont_kul_m=-15)))
        self.assertIsNone(coach.legfobb_tanacs([dict(ido_kul=.16, linkedDelta=-.02, ok=["kijarat"])]))

    def test_fuel_difference(self):
        self.assertFalse(edzo.compatible(dict(uzemanyag=60),dict(uzemanyag=80)))

    def test_voice(self):
        for text, key in [("Hányadik vagyok most?", "position"), ("Mennyi üzemanyagom van még?", "fuel"),
                          ("Kiérünk a végéig?", "finish"), ("Mennyi benzin van még a mögöttem lévő autóban?", None)]:
            self.assertEqual(radiotar.intent(text), key)

    def test_requested_not_played(self):
        d = edzo.Diagnostics()
        m = dict(id=1,kind="flag",t=0)
        d.event(m,"created",0)
        d.event(m,"requested",120)
        self.assertEqual(d.report()["played"],0)
        d.event(m,"playing",3019)
        self.assertEqual(d.report()["priorityP95"],3019)

    def test_updates(self):
        v = frissites.verzio_tuple
        self.assertLess(v("2.1.0"), v("3.0.0-alpha.1"))
        self.assertLess(v("3.0.0-alpha.1"),v("3.0.0"))
