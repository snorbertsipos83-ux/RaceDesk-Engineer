import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import edzo
from mernok import Mernok


class GarageTests(unittest.TestCase):
    def setUp(self):
        self.m=m=Mernok.__new__(Mernok)
        self.g=m.garage=edzo.Garage()
        self.car=dict(inPit=True,cls="GT3",best=110.674)
        self.st=dict(me={},session=dict(name="SZABADEDZÉS"),
                     cars=[self.car,dict(cls="GT3",best=109.239),dict(cls="HY",best=99)])
        m.api_kulcs=Mock(return_value="test")
        m.fuggo_kor=None
        m._veszely={}
        m.naplo=Mock()
        m.kiertekeles=dict(busy=False)
        m.q=Mock()
        m.mond=Mock()
        m.beall={"nyelv":"hu"}
        m.korok=[dict(ido_s=112.863),dict(ido_s=113.643),dict(ido_s=None),dict(ido_s=99,box=True)]

    def drive(self):
        self.g.update((True,False),dict(inPit=False),100,1)
        self.g.laps=list(self.m.korok)

    def visit(self):
        for t in (10,10.8,11,12):
            self.g.update((False,True),self.car,0.006,t)
            self.m._garage_review(self.st,self.car,5)

    def test_return_and_restart(self):
        self.drive()
        self.visit()
        self.assertTrue(self.g.inside)
        self.assertIn("1:52.863",self.g.report["local"])
        self.assertEqual(self.g.report["gap"],3.624)
        self.assertEqual(self.g.report["valid"],2)
        self.assertEqual(self.g.report["leader"],109.239)
        self.m.q.put.assert_called_once()
        self.m.mond.assert_called_once()
        self.g.update((True,True),self.car,0,13)
        self.assertFalse(self.g.inside)
        self.visit()
        self.m.q.put.assert_called_once()

    def test_no_false_visit(self):
        self.visit()
        self.m.q.put.assert_not_called()
        self.drive()
        for i,sig in enumerate([(True,True),(False,False),None,(False,True),(True,True)]):
            self.g.update(sig,self.car,0,20+i)
            self.assertFalse(self.g.inside)

    def test_offline(self):
        self.drive()
        self.m.api_kulcs.return_value=""
        self.visit()
        self.assertEqual(self.g.report["valid"],2)
        self.m.q.put.assert_not_called()

    def test_wait_for_lap(self):
        self.drive()
        self.m.fuggo_kor={"kor":16}
        self.visit()
        self.m.q.put.assert_not_called()
        self.m.fuggo_kor=None
        self.m._garage_review(self.st,self.car,5)
        self.m.q.put.assert_called_once()

    def test_invalid_only(self):
        self.drive()
        self.g.laps=self.g.laps[2:]
        self.visit()
        self.assertEqual(self.g.report["valid"],0)
        self.m.q.put.assert_not_called()
