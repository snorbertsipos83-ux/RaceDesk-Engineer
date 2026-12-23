import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pc"))
import pitwall


class SerulesNaplo(unittest.TestCase):
    def test_pillanat(self):
        self.assertIsNone(pitwall.serules_pillanat(None))
        dmg = {"dent": [0, 2, 0, 0, 0, 0, 0, 1], "detached": True,
               "wheels": [{"flat": False, "detached": True}] + [{"flat": False, "detached": False}] * 3}
        p = pitwall.serules_pillanat(dmg)
        self.assertEqual(p["zonak"], dmg["dent"])
        self.assertTrue(p["alkatresz_levalt"])
        self.assertEqual(p["kerek_levalt"], [True, False, False, False])


if __name__ == "__main__":
    unittest.main()
