import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import edzo
from archivum import Archivum


def lap(n, seconds=60, **kwargs):
    trace = []
    for d in range(0, 2000, 10):
        offset = d % 1000 - 500
        trace.append(dict(d=d, t=d*seconds/2000, x=d, z=0, spd=min(190, 90+abs(offset)),
                          brk=80 if -160<offset<0 else 0, thr=100 if offset>40 else 0, str=.2))
    return dict(kor=n, ido=seconds, trace=trace, szakasz_id=7, datum="today",
                szakasz="SZABADEDZÉS", **kwargs)


class TrainerTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(trackLen=2000, me=dict(carName="GT", speed=100), cars=[],
                       session=dict(name="SZABADEDZÉS", track="Circuit"))
        self.t = edzo.Trainer(None, 7, self.st)

    def test_modes(self):
        names = ["SZABADEDZÉS","TESZTNAP","IDŐMÉRŐ","BEMELEGÍTÉS","VERSENY","?"]
        self.assertEqual([edzo.mode(n,5) for n in names],
                         ["practice","practice","qualifying","warmup","race","monitor"])
        self.assertTrue(all(edzo.mode(n,8)=="review" for n in names))

    def test_segments(self):
        m = lap(1)["trace"]
        self.assertTrue(edzo.valid(m,2000,60))
        self.assertFalse(edzo.valid(m[12:],2000,60))
        self.assertFalse(edzo.valid(m[:50]+m[80:],2000,60))
        self.assertEqual(len(edzo.joined([500,630,1500],2000)),2)
        a,b = lap(1),lap(2,61)
        data,road = edzo.analyse([a,b],2000,{})
        self.assertEqual(data["theory"],60)
        self.assertTrue(road["ideal"])
        self.assertEqual(len(road["corners"]),2)
        b["trace"][0]["excluded"]={"20":["traffic"]}
        data,road = edzo.analyse([a,b],2000,{})
        self.assertIsNone(data["theory"])
        self.assertFalse(road["corners"][0]["valid"])
        self.assertTrue(road["corners"][1]["valid"])

    def test_weather_profile_and_setup(self):
        rows = [lap(i,60+i//3,setup_id=1+i//3,pulzus=110+i,nedves=0) for i in range(6)]
        data,_ = edzo.analyse([lap(0,58,nedves=.5)]+rows,2000,{})
        self.assertEqual(data["n"],6)
        self.assertEqual(data["profile"]["pulseDelta"],3)
        self.assertEqual(data["profile"]["trend"],1)
        self.assertEqual(data["setup"]["delta"],1)
        self.assertIsNone(edzo.setup_test(rows[:-1]))

    def test_learning(self):
        t = self.t
        lesson = dict(sid=7,lap=1,key="10-exit",corner=1,apex=500,code="exit")
        msg = dict(id=1,kind="coach",lesson=lesson,t=time.time())
        for status in ("created","ready","playing","interrupted"):
            t.event(msg,status,10)
        self.assertIsNone(t.pending)
        t.event(msg,"ended",100)
        self.assertIsNone(t.outcome([lap(1),lap(3)]))
        t.event(msg,"ended",100)
        self.assertGreater(t.outcome([lap(1,61),lap(2)])["gain"],.05)
        with tempfile.TemporaryDirectory() as folder:
            db = Archivum(folder)
            try:
                t.archive,t.status = db,"ready"
                t.save()
                other = edzo.Trainer(db,8,self.st)
                other.refresh()
                self.assertEqual(other.details["better"],1)
                self.assertEqual(other.previous["session"],7)
                self.st["me"]["carName"]="Prototype"
                other = edzo.Trainer(db,9,self.st)
                other.refresh()
                self.assertEqual(other.memory,{})
            finally:
                db.db.close()

    def test_repeat_and_suppression(self):
        event=dict(kanyar=1,apex_m=500,ido_kul=.3,gaz_kul_m=12,kijarat_kul=-7,most=dict(ido=15))
        self.assertIsNone(edzo.focus_for([[event]],{}))
        t=self.t
        t.details=dict(sid=7,lap=3,focus=edzo.focus_for([[event],[event]],{}))
        t.mode="practice"
        self.assertTrue(t.advice(4))
        self.assertIsNone(t.advice(5))
        t.mode="race"
        self.assertIsNone(t.advice(4))
        t.mode="qualifying"
        t.battle=time.monotonic()+5
        self.assertIsNone(t.advice(4))

    def test_late_playback(self):
        self.t.position=(2,600)
        lesson=dict(sid=7,lap=1,apex=500)
        self.t.event(dict(id=1,kind="coach",lesson=lesson),"ended",100)
        self.assertIsNone(self.t.pending)

    def test_warmup(self):
        from mernok import Mernok
        from unittest.mock import Mock
        m=Mock(_mode="warmup",_zavar={"cold"},_veszely={},_jatek_sarga_volt=False,
               _kek_aktiv=False,sarga_szektorok=[],trainer=self.t,nyelv="hu")
        m._elfoglalt.return_value=False
        self.t.summary=dict(cold=48)
        Mernok._edzo_radio(m,self.st,{},5)
        m.mond.assert_called_once()
        m._zavar.add("traffic")
        Mernok._edzo_radio(m,self.st,{},5)
        m.mond.assert_called_once()

    def test_race(self):
        car=dict(me=True,cls="GT",total=4000,lapDist=0)
        self.st["cars"]=[car,dict(cls="GT",total=4040,last=101),dict(cls="P",total=3900,last=80)]
        box=dict(start=4,end=6,target=5,now=3)
        result=edzo.traffic(dict(self.st,pitLoss=25),car,100,box)
        self.assertEqual(result["ahead"]["catch"],2)
        self.assertEqual(result["traffic"]["seconds"],20)
        self.assertEqual(len(result["windows"]),3)
        self.assertFalse(edzo.traffic(self.st,dict(car,inPit=True),100,box))

    def test_diagnostics(self):
        d=self.t.diag
        for now in [1,1.5,2,3]:
            d.flags([2],[],now)
        msg=dict(id=1,kind="flag",t=time.time())
        d.event(msg,"created",0)
        d.event(msg,"expired",200)
        self.assertEqual(d.report()["missed"],1)
        self.assertEqual(d.report()["mismatch"],1)
        d.flags([],[],4)
        d.flags([1],[],5)
        self.assertEqual(d.report()["mismatch"],1)

    def test_trail(self):
        for d in (100,110,10):
            self.t.update(self.st,dict(x=0,z=2,lapDist=d),5,{})
        self.assertEqual(len(self.t.trail),1)
        self.t.update(self.st,dict(inPit=True),5,{})
        self.assertFalse(self.t.trail)
