import sys
import unittest
from pathlib import Path
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import tervezo as t
from archivum import Archivum


class Tests(unittest.TestCase):
    def setUp(self):
        self.st = dict(session=dict(name="VERSENY",maxLaps=16),trackLen=5000,
                       me=dict(fuel=20,fuelCap=22,fuelPerLap=2,ve=1))
        self.auto = dict(laps=0,lapDist=0)
        self.laps = [dict(kor=i,ido_s=100-i,kopas=[w]*4,
                          gumi_hok_BE_JE_BH_JH=[[80,85,80]]*4)
                     for i,w in enumerate((.6,.55,.5))]

    def test_strategy(self):
        p=t.boxterv(self.st,self.auto,100,None)
        self.assertEqual((p["start"],p["target"],p["end"]),(6,8,9))
        self.assertEqual(t.boxterv(self.st,self.auto,100,None,7)["target"],7)
        self.assertTrue(t.boxterv(self.st,self.auto,100,.2)["ve"])
        self.st["me"]["fuel"]=1
        self.assertTrue(t.boxterv(self.st,self.auto,100,None)["urgent"])
        self.auto.update(lapDist=4500,laps=15)
        self.assertEqual(t.boxterv(self.st,self.auto,100,None)["stops"],0)

    def test_time_and_pit(self):
        self.st["session"].update(timeLeft=240)
        self.assertEqual(t.boxterv(self.st,self.auto,100,None)["left"],3)
        self.auto["inPit"]=True
        self.assertIsNone(t.boxterv(self.st,self.auto,100,None))

    def test_reserve_and_missing_track(self):
        self.st["me"]["fuel"]=32
        self.assertEqual(t.boxterv(self.st,self.auto,100,None)["stops"],1)
        self.st["trackLen"]=0
        self.assertIsNone(t.boxterv(self.st,self.auto,100,None))

    def test_tyre_prediction(self):
        self.assertEqual(t.gumik(self.laps)["laps"],2)
        self.laps[-1]["kopas"]=[1]*4
        self.assertIsNone(t.gumik(self.laps))

    def test_setup(self):
        self.assertEqual(t.beallitas(self.laps,None)["delta"],5)
        self.laps[1]["box"]=True
        self.assertIsNone(t.beallitas(self.laps,None))
        self.assertIsNone(t.gumik(self.laps))

    def test_coach(self):
        sample=dict(kanyarok=[dict(kanyar=4,ido_kul=.3,gaz_kul_m=13,kijarat_kul=-6),
                              dict(kanyar=2,ido_kul=.01)])
        top=t.kanyarok([sample]*7)
        self.assertEqual(len(top),1)
        self.assertEqual(top[0]["count"],5)
        for k in self.laps:
            k["gumi_hok_BE_JE_BH_JH"]=[]
        self.assertTrue(t.beallitas(self.laps,top[0])["tc"])

    def test_history(self):
        with tempfile.TemporaryDirectory() as d:
            a=Archivum(d)
            try:
                for i,car,track,valid,pit in [(1,"A","Spa",1,0),(2,"B","Spa",1,0),(3,"A","Monza",1,0),
                                              (4,"A","Spa",0,0),(5,"A","Spa",1,1),(6,"A","Spa",1,0)]:
                    a.db.execute("INSERT INTO szakaszok(id,palya,auto) VALUES(?,?,?)",(i,track,car))
                    a.db.execute("INSERT INTO korok(szakasz_id,ervenyes,box,ido) VALUES(?,?,?,?)",(i,valid,pit,90+i))
                self.assertEqual(t.elozo(a,"Spa","A",6),[91])
            finally:
                a.zar()

    def test_progress(self):
        p=t.elemzes(self.st,self.auto,self.laps,[],[100]*4,[])
        self.assertEqual(p["pace"]["delta"],-1)
        self.assertIn("tyres",p["issues"])

    def test_missing_data(self):
        p=t.elemzes(dict(session={},me={}),{},[],[],None,[])
        self.assertEqual(set(p["issues"]),{"archive","fuel","track","tyres","pace"})
        self.assertIsNone(p["box"])
