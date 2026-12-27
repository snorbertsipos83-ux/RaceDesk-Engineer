import os, sys, unittest
from unittest.mock import Mock, patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pc"))
import mernok


class KevesebbSzo(unittest.TestCase):
    def setUp(self):
        self.m = m = mernok.Mernok.__new__(mernok.Mernok)
        m.beall, m.utoljara, m.mond = {"nyelv": "hu"}, {}, Mock()
        m.spot = dict(bal=False, jobb=False, valt=0, off=False, mogott=False)

    def kodok(self):
        return [x.args[0].code for x in self.m.mond.call_args_list]

    def spot(self, t, x=None):
        with patch("mernok.time.time", return_value=t):
            self.m._spotter(dict(spd=180, cars=[] if x is None else [dict(id=3, x=x, z=0, spd=180)]))

    def test_nem_valtogat_a_tiszta(self):
        for t, x in ((100, 3), (100.4, None), (100.7, 3), (101, None), (101.3, None)):
            self.spot(t, x)
        self.assertEqual(self.kodok(), ["sp_left"])
        self.spot(101.6)
        self.assertEqual(self.kodok(), ["sp_left", "sp_clear_left"])

    def test_oldalvaltas_azonnal(self):
        self.spot(100, 3)
        self.spot(100.4, -3)
        self.assertEqual(self.kodok(), ["sp_left", "sp_right"])

    def test_tavoli_szektor_ritkabban(self):
        def sarga(t, jel):
            with patch("mernok.time.time", return_value=t):
                self.m._sarga(dict(cars=[]), {}, jel, 1, lambda i: i + 1)
        for t0 in (100, 110, 150):
            sarga(t0, [0, 0, 1]); sarga(t0 + 1, [0, 0, 1])
            sarga(t0 + 2, [0, 0, 0]); sarga(t0 + 8, [0, 0, 0])
        self.assertEqual(self.kodok().count("sector_yellow"), 2)


if __name__ == "__main__":
    unittest.main()
