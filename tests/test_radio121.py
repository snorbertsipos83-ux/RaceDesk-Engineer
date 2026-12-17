import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from mernok import Mernok
from pitwall import Feldolgozo, rest_tick


class Daytona(unittest.TestCase):
    def setUp(self):
        m = self.m = Mernok.__new__(Mernok)
        m.beall, m.utoljara, m.uzenetek, m.kov_id = {}, {}, [], 1
        m.naplo = Mock()
        self.auto = dict(me=True, pos=54, cls="GT3", id=0)
        self.st = dict(me=dict(damage={}, lap=2), session=dict(name="VERSENY"),
                       trackLen=5700, cars=[self.auto])
        self.update()

    def update(self, phase=5):
        self.m._biztonsag(self.st, self.auto, phase)

    def test_daytona(self):
        m = self.m
        old = {"tanacs_id":m._tanacs_id}
        self.assertTrue(m._ai_ervenyes(old))
        self.st["me"]["damage"] = dict(impactAgo=0.1, impactMag=5744, detached=True)
        self.update()
        self.assertFalse(m._ai_ervenyes(old))
        m.mond("A gumi rendben van", "engineer", azonnal=True)
        self.assertEqual([x["code"] for x in m.uzenetek], ["impact"])
        self.st["damageRest"] = dict(suspension=[1,0,1,0], tires=[0,.935,0,.905], body=dict(aero=1.786))
        self.update()
        self.update()
        self.assertEqual(m._veszely["zeroTyres"], [0,2])
        self.assertEqual(m._veszely["suspension"], [0,2])
        self.assertEqual(m.uzenetek[-1]["code"], "left_wheels")
        for kind in ("coach","engineer","pos","gaps","strat"):
            m.mond("Nem aktuális", kind)
        self.assertEqual(len(m.uzenetek), 2)
        self.st["damageRest"] = None
        self.update()
        self.assertTrue(m._veszely["critical"])
        self.auto["inPit"] = True
        self.st["me"]["damage"] = {}
        self.st["damageRest"] = dict(suspension=[0]*4, tires=[1]*4)
        with patch("mernok.time.monotonic",return_value=m._utkozes+15):
            self.update()
        self.assertFalse(m._veszely["hold"])
        self.assertFalse(m._ai_ervenyes(old))

    def test_motor_es_kerek(self):
        self.st["me"].update(rpm=0)
        self.st["damageRest"] = dict(tires=[0,0,0,0])
        self.update()
        self.assertFalse(self.m.uzenetek)
        self.st["me"]["damage"] = dict(overheat=True)
        self.update()
        self.assertEqual(self.m.uzenetek[-1]["code"], "engine_hot")
        self.st["me"]["damage"] = dict(wheels=[dict(detached=True)])
        self.update()
        self.assertTrue(self.m._veszely["critical"])

    def test_rajtracs(self):
        rival = dict(id=1, num=77, pos=55, cls="GT3")
        self.st["cars"].append(rival)
        for phase, pit in ((0,False),(3,True),(3,False),(4,True),(5,False)):
            rival["inPit"] = pit
            self.update(phase)
            self.m._ellenfelek(self.st,self.auto)
        self.assertFalse(self.m.uzenetek)
        rival["inPit"] = True
        self.m._ellenfelek(self.st,self.auto)
        self.assertEqual(self.m.uzenetek[-1]["code"],"rival_in")

    def test_sarga_azonnal(self):
        m = self.m
        m._sarga(self.st,self.auto,[11,11,1],3,lambda i:i+1)
        m.mond(m.T("sp_left"),"spot")
        m.mond(m.T("critical"),"critical")
        yellow,spot,damage = m.uzenetek
        self.assertTrue(yellow["liveFlag"])
        self.assertLess(yellow["priority"],spot["priority"])
        self.assertLess(damage["priority"],yellow["priority"])

    def test_helyezes(self):
        self.m.mond(self.m.T("pos",pos=54),"pos")
        self.auto["pos"]=60
        self.update()
        self.m.mond(self.m.T("pos",pos=54),"pos")
        self.assertEqual([x["position"] for x in self.m.uzenetek],[54])

    def test_gyors_frissites(self):
        fd=Feldolgozo({})
        fd.serules_menet=("track",10)
        fd.serules_minta_mentve=True
        fd.serules_utolso='{}'
        fd.rest_box=False
        fd.rest_has_ve=True
        fd.rest_beat=100
        fd.serules_keres.set()
        requests=[]
        def fetch(path,timeout):
            if path.endswith("RepairAndRefuel"):
                requests.append(clock.return_value)
                return {"wearables":{}}
        with patch("pitwall.rest_json",side_effect=fetch),patch("pitwall.time.monotonic",return_value=100) as clock:
            for now in [100,100.25,101,101.5,102]:
                clock.return_value=now
                rest_tick(fd)
        self.assertEqual(requests,[100,101.5])
        self.assertEqual(fd.serules_forras,fd.serules_menet)
