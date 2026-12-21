import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
from kormany_radio import KormanyRadio

class Wheel:
    hats={0:(0xeb7,32,None)}
    mask=0
    def gombok(self):return {0:self.mask}
    def nev(self,i):return "Wheel"

class Hud(unittest.TestCase):
    def setUp(self):
        self.j=Wheel()
        self.r=KormanyRadio({},lambda:True,None,joy=self.j)
        self.r.lepes()
    def test_pov(self):
        for angle,n in [(9000,1),(9000,1),(None,1),(27000,0),(0,0),(4500,0)]:
            self.j.hats={0:(0xeb7,32,angle)}
            self.r.lepes()
            self.assertEqual(self.r.allapot()["hudSteps"],n)
        self.j.hats={0:(1,32,9000)}
        self.r.lepes()
        self.assertEqual(self.r.hud_steps,0)
    def test_learn(self):
        self.r.tanit(cel="hud_right")
        for mask,n in [(8,0),(8,0),(0,0),(8,1),(0,1),(8,2)]:
            self.j.mask=mask
            self.r.lepes()
            self.assertEqual(self.r.hud_steps,n)
        self.r.tanit(cel="hud_left")
        self.j.mask=0
        self.r.lepes()
        self.j.mask=8
        self.r.lepes()
        self.assertNotIn("hud_left",self.r.beall)
    def test_reserved(self):
        self.r.beall["radio_gomb"]=dict(eszkoz=0,gomb=1)
        self.r.tanit(cel="hud_left")
        self.j.mask=1
        self.r.lepes()
        self.assertNotIn("hud_left",self.r.beall)
