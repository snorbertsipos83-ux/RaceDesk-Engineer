"""RaceDesk 3.1 acceptance tests. No external APIs, actual profile or racing game."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))

import archivum
import boxfal
import edzo
import frissites
import mernok
import naplo
import pitwall
import proba


def laps():
    return [dict(kor=i+1,szakasz_id=4,setup_id=1 if i<3 else 2,uzemanyag=40-i,
                 szakasz="SZABADEDZÉS",ido=t,trace=[{}]) for i,t in enumerate((91,91.1,91.2,90.5,90.6,90.7))]


class Timing(unittest.TestCase):
    def test_same_score_requires_timing(self):
        p=dict(t=0,start=100,regi=110)
        self.assertIsNone(boxfal.lap_result(p,dict(lastLap=110),.5))
        self.assertFalse(boxfal.lap_result(p,dict(lastLap=110),4))
        self.assertTrue(boxfal.lap_result(p,dict(lastLap=110,lapStartET=210),1))
        self.assertTrue(boxfal.lap_result(p,dict(lastLap=110.0005),.1))
        self.assertFalse(boxfal.lap_result(p,dict(lastLap=110.001,previousInvalid=True),4))

    def test_session_boundary(self):
        old=("lmu",1,500,5)
        for new in [("lmu",2,502,5),("lmu",1,502,1),("lmu",1,2,5)]:
            self.assertTrue(boxfal.new_session(old,new))
        self.assertFalse(boxfal.new_session(old,("lmu",1,499.9,5)))
        self.assertFalse(boxfal.new_session(old,("lmu",1,502,6)))

    def test_preserve_first_lap_and_trace(self):
        with tempfile.TemporaryDirectory() as root:
            a=archivum.Archivum(root)
            try:
                first=a.szakasz("Glen","Practice","BMW")
                a.kor(dict(kor=1,ido_s=112.5))
                a.nyom(1,[{"t":112.5}])
                self.assertFalse(a.kor(dict(kor=1,ido_s=115)))
                second=a.szakasz("Glen","Practice","BMW",restart=True)
                a.kor(dict(kor=1,ido_s=113.8))
                self.assertNotEqual(first,second)
                self.assertEqual([x[0] for x in a.db.execute("SELECT ido FROM korok ORDER BY szakasz_id")],[112.5,113.8])
                self.assertEqual(a.nyom_olvas(first,1),[{"t":112.5}])
                writer=naplo.Naplo(root)
                writer.szakasz("Glen","Practice","BMW")
                old=writer.fajl
                writer.szakasz("Glen","Practice","BMW",restart=True)
                self.assertNotEqual(old,writer.fajl)
            finally:
                a.db.close()

    def test_snapshot_without_keys_or_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            src,dst=Path(root)/"source",Path(root)/"dest"
            a=archivum.Archivum(str(src))
            try:
                a.szakasz("A","B","C")
                a.kor(dict(kor=1,ido_s=90))
                a.nyom(1,[{"t":90}])
                (src/"beallitasok.json").write_text(json.dumps(dict(nyelv="hu",anthropic_api_kulcs="secret")))
                self.assertEqual(proba.snapshot(src,dst),dict(nyelv="hu"))
                self.assertFalse((dst/"beallitasok.json").exists())
                a.kor(dict(kor=2,ido_s=91))
                proba.snapshot(src,dst)
                b=archivum.Archivum(str(dst))
                try:
                    self.assertEqual(b.db.execute("SELECT COUNT(*) FROM korok").fetchone()[0],1)
                    self.assertEqual(b.nyom_olvas(1,1),[{"t":90}])
                finally:
                    b.db.close()
            finally:
                a.db.close()


class Coaching(unittest.TestCase):
    def test_setup_filters(self):
        for key,value in (("box",True),("trace",[{"excluded":{"12":["cold"]}}]),("trace",[{"excluded":{"7":["yellow"]}}]),
                          ("uzemanyag",99),("palya_hom",50),("nedves",.8),("wear",.4),("compound",("wet",))):
            rows=laps()
            rows[-1].update(nedves=0,palya_hom=31,wear=.9,compound=("dry",))
            rows[-2][key]=value
            self.assertIsNone(edzo.setup_test(rows),key)
            self.assertEqual(boxfal.setup_trial(rows)["m"],2,key)

    def test_no_recycling_old_setup(self):
        rows=laps()
        self.assertEqual(edzo.setup_test(rows)["choice"],"current")
        self.assertIsNone(edzo.setup_test(rows+[rows[0]]))
        rows[0]["szakasz_id"]=1
        self.assertIsNone(edzo.setup_test(rows))

    def test_setup_on_air(self):
        m=mernok.Mernok.__new__(mernok.Mernok)
        m.beall={"nyelv":"hu"}
        m.mond=Mock()
        m.korok=[dict(kor=6)]
        m.setup_kov=dict(akt=2,regi=1,kesz=False,szakasz=4,valt=[dict(nev="TC",regi="1",uj="2")])
        m.trainer=Mock(sid=4,details=dict(sid=4,lap=6,setup=None))
        m._setup_eredmeny()
        m.mond.assert_not_called()
        m.trainer.details["setup"]=edzo.setup_test(laps())
        m._setup_eredmeny()
        m._setup_eredmeny()
        self.assertEqual(m.mond.call_count,1)

    def test_drill(self):
        e=dict(ido_kul=.3,kijarat_kul=-4,kanyar=9,apex_m=450,most=dict(ido=20),vonal_m=-1.5)
        drill=lambda x:boxfal.exercises(x,{},edzo.reason,edzo.TIPS)
        self.assertFalse(drill([[e]]))
        self.assertFalse(drill([[e],[dict(e,vonal_m=1.5)]]))
        self.assertEqual(drill([[e],[e]])[0]["metric"],-1.5)
        self.assertFalse(drill([[e],[dict(e,linkedDelta=-.05)]]))

    def test_memory(self):
        rows=laps()[:3]
        for x in rows:
            x["trace"]=[dict(t=i*.1,tcOn=i<3,absOn=False) for i in range(31)]
        a=boxfal.driving_record(rows,4,{})
        a=boxfal.driving_record(rows,4,json.loads(json.dumps(a)))
        result=boxfal.baseline(a,4)
        self.assertEqual(result["samples"],3)
        self.assertEqual(result["sessions"][0]["tc"],.3)
        self.assertEqual(boxfal.baseline(a,5),{})

    def test_fixed_modes(self):
        decision=lambda m:boxfal.instructions(m,{"trial":{"choice":"wait"}},{"fixed":True},{},{},{},{})
        for mode in ("qualifying","race","warmup"):
            self.assertEqual(decision(mode),mode)
        self.assertEqual(decision("practice"),"fixed")

    def test_one_benchmark(self):
        a=dict(n=2,apex=550,benchmark=dict(lap=8),lossParts=[.117,-.116,.151],lossTotal=.152)
        self.assertEqual(boxfal.loss_review([a])[0]["phase"],"exit")
        self.assertFalse(boxfal.loss_review([dict(a,linkedDelta=-.1)]))

    def test_conditions(self):
        samples=[(i,i*.001) for i in range(61)]
        self.assertEqual(boxfal.weather(samples)["rate"],6)
        self.assertEqual(boxfal.weather(samples)["nextMinute"],12)
        self.assertFalse(boxfal.weather(samples[:15]))
        self.assertFalse(boxfal.weather(samples[:15]+samples[45:]))

    def test_duel(self):
        r=dict(samples=4,gap=2,gain=.4)
        window=dict(stops=1,start=9,end=14)
        self.assertEqual(boxfal.pit_duel(r,.2,10,window,11)["earlyMargin"],.4)
        self.assertIsNone(boxfal.pit_duel(r,.2,10,window,15))
        self.assertIsNone(boxfal.pit_duel(dict(r,samples=1),.2,10,window,12))

    def test_projection(self):
        st=dict(session={},pitLoss=20,trackLen=5000)
        car=dict(cls="GT3",total=55000)
        rival=dict(cls="GT3",total=54000,last=100,paceSamples=4)
        run=lambda:boxfal.strategy(st,car,100,dict(service=10),[rival],{},{},{})
        self.assertEqual(run()["position"],2)
        st["session"]["flag"]="FCY"
        self.assertFalse(run())

    def test_anonymous(self):
        self.assertEqual(boxfal.anonymise(dict(pilota_pulzus_bpm=135,korok=[dict(pulzus=120,nev="A",speed=1)],
                                                profile=dict(pulseDelta=5),eddigi_radio=["name"])),
                         dict(korok=[dict(speed=1)],profile={}))
        t="gáz "*800+"\n\n"+"fékpont bejárat"+"\n\n"+"gyors "*500
        self.assertIn("fékpont",boxfal.select_knowledge(t,"fékpont",100))

    def test_alert_reuses_existing_clip(self):
        engine=Mock()
        engine._kulcs_fajl.side_effect=lambda text,*a:__file__ if text==mernok.SZOVEG["hu"]["impact"] else "not-cached.mp3"
        self.assertEqual(pitwall.cached_alert(engine,{"code":"impact"},"hu","voice","Ütközés!"),[__file__])
        engine.clips.assert_not_called()

    def test_offline_corner(self):
        title=lambda n: ("Toe","Toe")
        summary={"data":{"observations":[dict(corner=5,loss=.152,phase="exit")]}}
        self.assertIn("152 ezred",boxfal.coach_answer("Hol veszítettem időt?",summary,title,"hu"))
        summary["data"]["historical"]=True
        self.assertNotIn("Toe",boxfal.coach_answer("Melyik kanyar?",summary,title,"hu"))

    def test_driver_description(self):
        import erzes
        e=erzes.felismer("Az orrát tolta kifelé")
        self.assertEqual(e["jelleg"],"alulkormanyzott")
        self.assertEqual(e["fazis"],"kijarat")
        self.assertIn("kormányt",boxfal.feeling(e,{},{"fixed":True},"practice","hu"))

    def test_pack_check_is_read_only(self):
        engine=Mock()
        engine._kulcs_fajl.return_value="missing.mp3"
        inventory=pitwall.safety_pack(engine,"hu")
        self.assertEqual(len(inventory["missing"]),inventory["total"])
        self.assertIn("Kapcsold fel a fényszórót!",inventory["missing"])
        engine.elore.assert_not_called()

    def test_integrated_setup_decision(self):
        rows=laps()
        for i,k in ((3,"cold"),(5,"yellow")):
            rows[i]["trace"][0]["excluded"]={"23":[k]}
        trial=boxfal.setup_trial(rows)
        self.assertEqual(trial["m"],1)
        data=dict(trial=trial)
        decision=boxfal.instructions("review",data,{}, {}, {}, {}, {})
        self.assertIn("2 tiszta kör",boxfal.brief(decision,data,None)["hu"])

    def test_no_downgrade(self):
        with patch.dict(os.environ,{"RACEDESK_PREVIEW":"1"}):
            u=frissites.Frissito("3.1.0-alpha.1")
            u.jegyzek=dict(verzio="3.0.0")
            u.terv=(["pc.py"],[])
            self.assertFalse(u.frissit(False))
