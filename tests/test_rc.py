"""3.0 integration checks with an isolated archive and no network."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"pc"),str(ROOT/"telepito")]
import atlasz
import edzo
import frissites
import hang
import radiotar
import taktika
import tervezo
from archivum import Archivum
from app_csomag import app_fajlok


class Race(unittest.TestCase):
    def setUp(self):
        self.st=dict(session=dict(name="VERSENY",maxLaps=20,flag="GREEN"),trackLen=5000,pitLoss=25,
                     me=dict(fuel=29,fuelCap=90,fuelPerLap=3,lap=11),requiredStops=0)
        self.car=dict(laps=10,lapDist=0)
        self.laps=[dict(kor=i+5,ido_s=100+.2*i,allas_s=15 if i==0 else 0,box=i==0) for i in range(6)]

    def plan(self):
        return tervezo.elemzes(self.st,self.car,self.laps,[],[],[])

    def test_options(self):
        plan=self.plan()
        self.assertAlmostEqual(plan["drift"],.2)
        a=taktika.scenarios(self.st,plan,{},0)
        self.assertEqual(len(a["options"]),3)
        self.assertTrue(all(plan["box"]["start"]<=r["lap"]<=plan["box"]["end"] for r in a["options"]))
        self.assertEqual(a["options"][0]["delta"],0)
        self.assertAlmostEqual(a["save"]["breakEven"],4)
        self.assertNotIn("preferred",a)

    def test_rain_or_fcy(self):
        for flag,rain in (("GREEN",.5),("FCY",0),("SC",0)):
            self.st["session"].update(flag=flag,rain=rain)
            a=taktika.scenarios(self.st,self.plan(),{},0)
            self.assertNotIn("save",a)
            self.assertTrue(all(x["delta"] is None for x in a["options"]))

    def test_mandatory(self):
        self.st["me"]["fuel"]=80
        for n in range(1,10):
            self.st["requiredStops"]=n
            box=self.plan()["box"]
            self.assertEqual(box["stops"],n)
            self.assertLessEqual(box["target"],box["end"])
            self.assertLessEqual(box["end"],20-n)
            self.assertNotIn("savePct",box)
        self.st["requiredStops"]=10
        self.assertTrue(self.plan()["box"]["rulesConflict"])

    def test_box_bounds(self):
        for left in range(1,31):
            self.st["session"]["maxLaps"]=10+left
            for fuel in range(1,91):
                self.st["me"]["fuel"]=fuel
                box=tervezo.boxterv(self.st,self.car,100,None)
                if box.get("target"):
                    self.assertLessEqual(box["start"],box["target"])
                    self.assertLessEqual(box["target"],box["end"])
                    self.assertLess(box["end"],box["finish"])
                    self.assertLessEqual(box["end"]-10+.3,fuel/3+.0001)
                if box.get("stops")==0:
                    self.assertGreaterEqual(fuel/3,left+.3-.0001)

    def test_tyres(self):
        self.assertFalse(edzo.compatible(dict(compound=("Soft",)),dict(compound=("Wet",))))
        self.assertFalse(edzo.compatible(dict(wear=.81),dict(wear=.99)))
        self.assertTrue(edzo.compatible({},{}))

    def test_local_queries(self):
        self.st["me"]["tyres"]=[dict(wear=.77)]*4
        self.st["session"]["rain"]=.25
        self.st["cars"]=[dict(me=True,sector=3)]
        for q,answer in [("Melyik szektorban vagyok?","3"),("Hogy állnak a gumik?","77%"),
                         ("Esik az eső?","Esik"),("Mikor álljak ki?","kiállás")]:
            result=radiotar.answer(radiotar.intent(q),self.st,self.plan(),{},"hu")
            self.assertIn(answer," ".join(result))

    def test_offline_voice_without_key(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{"ELEVENLABS_API_KEY":""}):
            h=hang.Hang(dict(radio_offline=True,elevenlabs_hang="local"),temp)
            self.assertTrue(h.aktiv())
            file=h._kulcs_fajl("Test","en","local")
            Path(file).write_bytes(b"test")
            self.assertEqual(h.clips({},"Test","en","local",1),[file])
            self.assertEqual(h.clips({},"Missing","en","local",1),[])
            self.assertTrue(h.q.empty())


class Archive(unittest.TestCase):
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            db=Archivum(temp)
            key=atlasz.identity("lmu","Spa",7004)
            try:
                def sample(sid,edge):
                    return [dict(szakasz_id=sid,kor=2,trace=[atlasz.measurement(20,edge,0,7004)])]
                atlasz.store_edges(db,key,sample(1,-6),7004)
                atlasz.store_edges(db,key,sample(1,-6),7004)
                db.db.close()
                db=Archivum(temp)
                x=atlasz.store_edges(db,key,sample(2,7),7004)
                self.assertEqual(x["widths"],[[20,13,1]])
                self.assertEqual(atlasz.store_edges(db,key,sample(3,7),7004)["repeat"],0)
                for k in (atlasz.identity("gt7","Spa",7004),atlasz.identity("lmu","Spa",5000)):
                    self.assertEqual(atlasz.store_edges(db,k,sample(3,7),7004)["paired"],0)
            finally:
                db.db.close()

    def test_turn_import(self):
        data=dict(name="Circuit de Spa-Francorchamps",length=6981,turn=[
            dict(start=.03,marker=.04,end=.05,number=1,name="La Source")])
        self.assertEqual(atlasz.match_turns(data,data["name"],7004)[0]["marker"],280)
        self.assertFalse(atlasz.match_turns(data,"Circuit de Spa-Francorchamps Endurance",7004))
        self.assertFalse(atlasz.match_turns(data,data["name"],3000))
        data["turn"][0]["marker"]=float("nan")
        self.assertFalse(atlasz.match_turns(data,data["name"],7004))

    def test_review_with_matched_edges(self):
        from test_edzo import lap
        with tempfile.TemporaryDirectory() as folder:
            a=Archivum(folder)
            try:
                sid=a.szakasz("Watkins Glen International","SZABADEDZÉS","GT")
                for i in [1,2,3]:
                    a.kor(dict(kor=i,ido_s=60+i,length=2000,game="lmu"))
                    a.nyom(i,lap(i,60+i)["trace"][10 if i==3 else 0:])
                self.assertEqual(edzo.sessions(a)[0]["id"],sid)
                path=Path(a.mappa)/f"edges-{sid}.json"
                extra=dict(times=[61,63],length=2000,traces=[dict(trace=[dict(edgeD=50,edge=x,lateral=0)]) for x in [-5,6]])
                path.write_text(json.dumps(extra))
                result=edzo.review(a,sid)
                self.assertEqual(result["data"]["n"],2)
                self.assertFalse(result["road"]["edges"]["paired"])
                extra["times"]=[61,62]
                path.write_text(json.dumps(extra))
                self.assertEqual(edzo.review(a,sid)["road"]["edges"]["paired"],1)
                path.write_text("{")
                self.assertTrue(edzo.review(a,sid)["archived"])
            finally:
                a.db.close()

    def test_update_staging(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{"RACEDESK_TELEPITES":folder,"RACEDESK_PREVIEW":"1"}):
            u=frissites.Frissito("2.1.0")
            files={f:(ROOT/"pc"/f).read_bytes() for f in app_fajlok(str(ROOT/"pc"))}
            self.assertIn("taktika.py",files)
            self.assertIn("atlasz.py",files)
            self.assertIn("lmu_live.py",files)
            u.jegyzek=dict(verzio="3.0.0-rc.3",forras="local:",fajlok={k:dict(sha256=hashlib.sha256(v).hexdigest()) for k,v in files.items()})
            u.terv=u.kulonbseg(u.jegyzek)[:2]
            with patch.object(frissites,"_letolt",side_effect=lambda url,timeout:files[url[6:]]):
                self.assertTrue(u.frissit(False))
            target=Path(folder)/"frissites_var"
            self.assertTrue((target/"kesz.json").exists())
            for name,data in files.items():
                self.assertEqual((target/"fajlok"/name).read_bytes(),data)
            self.assertLess(frissites.verzio_tuple("3.0.0-rc.3"),frissites.verzio_tuple("3.0.0"))
