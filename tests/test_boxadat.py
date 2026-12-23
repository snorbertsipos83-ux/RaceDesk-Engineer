import copy, pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "pc"))
import boxadat

NULLA = dict(brakeDucts=0, brakes=0, damage=0, driverSwap=0, fuel=0, penalties=0, tires=0, total=0, ve=0)
FENT = dict(compoundIndex=0, index=0, isUsed=True, type=2, wearValue=100)
OPC = [FENT, dict(compoundIndex=0, index=1, isUsed=False, type=0, wearValue=100), dict(compoundIndex=1, index=2, isUsed=False, type=0, wearValue=100)]
# a játék valódi válaszának kivonata (Daytona, BMW M4 LMGT3, 2026-12-23)
KESZLET = {"optimalCompoundConditions": {"compounds": [{"optimalTemperature": 92, "type": "Medium"}, {"optimalTemperature": 50, "type": "Wet"}]},
           "tireInventory": {"bestConditionsUsed": [[-1] * 4, [100] * 4], "maxAvailableTires": 56, "newTires": 56},
           "tireInvGarageOptions": {"newTiresRemaining": 56, "selectedTires": [], "tireOptions": [OPC] * 4}}


class T(unittest.TestCase):
    def test_becsles(self):
        self.assertEqual(boxadat.becsles(NULLA), {"total": 0, "items": {}})
        self.assertEqual(boxadat.becsles(dict(NULLA, tires=12, brakes=120, total=132)), {"total": 132, "items": {"tires": 12, "brakes": 120}})
        for rossz in (None, [], "x", {}, dict(NULLA, total=float("nan")), dict(NULLA, total="12"), dict(NULLA, total=-1)):
            self.assertIsNone(boxadat.becsles(rossz))

    def test_keszlet(self):
        g = boxadat.gumik(KESZLET)
        self.assertEqual(g, {"new": 56, "max": 56, "compounds": ["Medium", "Wet"], "fitted": "Medium", "used": [[], [], [], []]})
        k = copy.deepcopy(KESZLET)
        k["tireInvGarageOptions"]["tireOptions"][0] = OPC + [dict(compoundIndex=0, isUsed=True, type=1, wearValue=71.6), dict(compoundIndex=1, isUsed=True, type=1, wearValue=90)]
        self.assertEqual(boxadat.gumik(k)["used"][0], [["Wet", 90], ["Medium", 72]])

    def test_hibas(self):
        for rossz in (None, [], {}, {"tireInventory": None}, {"tireInventory": {"newTires": "5"}}):
            self.assertIsNone(boxadat.gumik(rossz))
        g = boxadat.gumik({"tireInventory": {"newTires": 4}, "tireInvGarageOptions": {"tireOptions": [None, [1, {"compoundIndex": 99}]]}})
        self.assertEqual((g["new"], g["max"], g["compounds"]), (4, None, []))


if __name__ == "__main__":
    unittest.main()
