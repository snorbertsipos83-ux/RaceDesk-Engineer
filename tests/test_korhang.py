import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import korhang

class TestLapVoice(unittest.TestCase):
    def test_inventory(self):
        bank=set(korhang.inventory())
        for ms in range(1000):
            parts=korhang.compose(f"Köridő {ms%15}:{ms%60:02}.{ms:03}, +{ms},2 a legjobbhoz.","lap")
            self.assertTrue(parts)
            self.assertTrue(all(w in bank for w,_ in parts))
            self.assertEqual(parts[-1][0],"tized a hátrányod.")
    def test_precision(self):
        for suffix,number in [("141","száznegyvenegy ezred."),("010","egy század."),("200","két tized."),("004","négy ezred.")]:
            parts=korhang.compose("Új legjobb kör: 1:50."+suffix+"!","pb")
            text="".join(word+(" " if ms else "") for word,ms in parts)
            self.assertIn(number,text)
            self.assertEqual(parts[-1][0],"Új legjobb kör!")
    def test_reserve(self):
        for lap in ["1:50.141","1:51.561","1:52.143","0:05.001","2:00.000","10:59.999"]:
            digits=korhang.reserve(lap,"pb")[-1]
            self.assertEqual("".join(w for w,_ in digits[:-1]),lap.replace(":","").replace(".",""))
            self.assertEqual(digits[-1][0],"Új legjobb kör!")
