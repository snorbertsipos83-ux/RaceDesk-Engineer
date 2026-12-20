import sys
import unittest
import json
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import muhely as school
import futam
import edzo
import tervezo


def lap(n,loss,**kwargs):
    trace=[dict(d=d,t=d/44+loss*min(1,max(0,(d-380)/95))) for d in range(0,2000,5)]
    return dict(kor=n,szakasz_id=4,trace=trace,ido=45+loss,szakasz="SZABADEDZÉS",setup_id=1,
                nedves=0,compound=["M"],**kwargs)


turns=[dict(n=1,apex=500)]


class Coaching(unittest.TestCase):
    def setUp(self):
        self.rows=[lap(i+1,x) for i,x in enumerate((0,.3,.31,.05,.06,.03))]

    def plan(self,rows):
        return school.archive_plan(rows,turns,2000)

    def test_persistent_by_car(self):
        import tempfile
        from archivum import Archivum
        st=dict(trackLen=2000,session=dict(track="Testing"),me=dict(carName="GT"))
        with tempfile.TemporaryDirectory() as folder:
            db=Archivum(folder)
            try:
                trainer=edzo.Trainer(db,4,st)
                trainer.training=self.plan(self.rows)
                trainer.status="ready"
                trainer.save()
                other=edzo.Trainer(db,5,st)
                other.refresh()
                self.assertEqual(other.training["last"]["status"],"better")
                new=school.advance([dict(self.rows[0],szakasz_id=5)],turns,2000,other.training)
                self.assertIsNone(new["block"])
                self.assertEqual(school.training_view(new)["completed"],1)
                st["me"]["carName"]="GTP"
                prototype=edzo.Trainer(db,5,st)
                prototype.refresh()
                self.assertFalse(prototype.training)
            finally:
                db.db.close()

    def test_goal_locked(self):
        state=self.plan(self.rows[:3])
        b=state["block"]
        self.assertEqual((b["phase"],b["status"]),("entry","training"))
        self.assertEqual(b["reference"],1)
        final=school.advance(self.rows,turns,2000,json.loads(json.dumps(state)))
        self.assertEqual(b["after"],[])
        self.assertEqual(final["block"]["before"],b["before"])
        self.assertEqual(final["block"]["status"],"better")
        self.assertEqual(final["scores"][b["key"]]["wins"],1)
        self.assertEqual(school.advance(self.rows,turns,2000,final),final)

    def test_mask(self):
        self.rows[4]["trace"][0]["excluded"]={"19":["yellow"]}
        after=self.plan(self.rows)["block"]["after"]
        self.assertEqual([x["lap"] for x in after],[4,6])

    def test_linked_tradeoff(self):
        for r in self.rows[1:3]:
            for p in r["trace"]:
                p["t"]-=.30*min(1,max(0,(p["d"]-710)/140))
        self.assertFalse(school.rank(self.rows[:3],turns+[dict(n=2,apex=800)],2000,{}))

    def test_discontinuous(self):
        self.rows[1]["trace"]=[p for p in self.rows[1]["trace"] if abs(p["d"]-450)>20]
        self.assertIsNone(self.plan(self.rows[:3])["block"])

    def test_invalid_reset(self):
        for k,v in (("szakasz_id",8),("setup_id",8),("nedves",.6),("compound",["wet"])):
            self.assertIsNone(self.plan(self.rows[:3]+[dict(self.rows[3],**{k:v})])["block"])

    def test_adapt_after_failure(self):
        state=self.plan(self.rows[:3]+[lap(i,.6) for i in range(4,7)])
        b=state["block"]
        self.assertEqual(b["status"],"worse")
        repeat=school.new_block(self.rows[:3],school.rank(self.rows[:3],turns,2000,state["scores"]),state["scores"])
        self.assertEqual(repeat["variant"],"entry2")

    def test_no_practice_on_grid(self):
        for mode in ("VERSENY","IDŐMÉRŐ","BEMELEGÍTÉS"):
            self.assertFalse(self.plan([dict(r,szakasz=mode) for r in self.rows]).get("block"))

    def test_ambiguity(self):
        b=self.plan(self.rows[:3]+[lap(i,.28) for i in range(4,7)])["block"]
        self.assertEqual(b["status"],"unclear")

    def test_diagnosis(self):
        data=dict(patterns=[dict(phase="exit",hint="front",count=2,corner=i) for i in (1,2)])
        feel=dict(fazis="kijarat",jelleg="alulkormanyzott")
        self.assertEqual(school.diagnosis(data)["kind"],"confirm")
        self.assertEqual(school.diagnosis(data,True,feel)["kind"],"observe")
        result=school.diagnosis(data,False,feel)
        self.assertIn("stabilizátort",result["hu"])
        self.assertEqual(school.diagnosis(dict(data,drills=[1]),False,feel)["kind"],"practice")

    def test_crosscheck(self):
        for first,decision in ((100,"current"),(103,"repeat")):
            trial=dict(a=2,b=1,choice="current",single=True,recommended="P1")
            rows=[dict(lap(i,0),setup_id=setup,ido=t) for i,(setup,t) in enumerate(
                [(1,first)]*3+[(2,102)]*3+[(1,100)]*3)]
            school.crosscheck(trial,rows)
            self.assertEqual(trial["choice"],decision)
            self.assertEqual("recommended" in trial,decision=="current")

    def test_driving_inputs(self):
        for i,row in enumerate(self.rows):
            for point in row["trace"]:
                point.update(brk=50 if i==0 else 69,thr=0,str=-.2)
        b=self.plan(self.rows[:3])["block"]
        self.assertEqual(b["deviations"]["brake"],19)
        self.assertEqual(b["variant"],"release")

    def test_multiple_changes(self):
        archive=Mock()
        archive.setupok.return_value={1:{"TC":"3","ABS":"7"},2:{"TC":"2","ABS":"5"}}
        trial=dict(a=1,b=2,choice="current")
        school.controlled_test(dict(trial=trial),archive)
        self.assertEqual(trial["choice"],"repeat")
        self.assertNotIn("recommended",trial)

    def test_one_change(self):
        archive=Mock()
        archive.setupok.return_value={1:{"TC":"3"},2:{"TC":"2"}}
        trial=dict(a=1,b=2,choice="current")
        school.controlled_test(dict(trial=trial),archive)
        self.assertEqual(trial["recommended"],"2")

    def test_offline(self):
        data=dict(training=school.training_view(self.plan(self.rows)))
        self.assertIn("javultál",school.local_answer("Javultam?",dict(data=data),"hu"))
        self.assertIn("nincs",school.local_answer("Javultam?",dict(data=dict(data,historical=True)),"hu"))
        self.assertIn("7.",school.local_answer("Mikor álljak ki?",dict(outlook=dict(reason="plan",pick=[7])),"hu"))


class Race(unittest.TestCase):
    def setUp(self):
        self.car=dict(me=True,total=0,lapDist=0,cls="GT3")
        self.rival=dict(id=14,cls="GT3",num="42",last=100,total=2500,paceSamples=4,scatter=0)
        self.st=dict(session=dict(flag="GREEN",rain=0,wetAvg=0),trackLen=5000,pitLoss=14)
        self.plan=dict(pace=dict(pace=100,recent=4),box=dict(start=2,end=6,now=1,finish=15,mandatory=1,
            stops=2,capacity=6,target=5,service=16),age=0,drift=.2)

    def forecast(self,green=True,weather="steady"):
        return futam.forecast(self.st,self.car,[self.car,self.rival],self.plan,dict(direction=weather),green)

    def test_schedule(self):
        result=self.forecast()
        self.assertEqual(result["pick"],[5,10])
        self.assertEqual(result["tested"],4)
        self.assertEqual(result["options"][0]["delta"],0)
        json.dumps(result,allow_nan=False)

    def test_tyre_life(self):
        self.plan["tyres"]=dict(laps=3)
        self.assertEqual(self.forecast()["pick"],[3,9])

    def test_incomplete(self):
        self.rival.update(paceSamples=1)
        self.assertEqual(self.forecast()["pick"],[])
        self.assertFalse(self.forecast()["coverage"])

    def test_guardrails(self):
        self.assertEqual(self.forecast(False)["reason"],"hold")
        self.assertEqual(self.forecast(weather="drying")["reason"],"weather")
        for key,value,reason in (("service",None,"samples"),("mandatory",None,"rules"),
                                ("urgent",True,"resource"),("capacity",3,"range")):
            before=self.plan["box"].copy()
            self.plan["box"][key]=value
            self.assertEqual(self.forecast()["reason"],reason)
            self.plan["box"]=before

    def test_intercept(self):
        self.rival.update(last=98,total=-125)
        w=self.forecast()
        self.assertAlmostEqual(w["watch"][0]["gap"],2.5)
        self.assertEqual(futam.radio(w,{"code":"race"})["code"],"defend")
        self.assertEqual(futam.radio(w,{"code":"pit"})["code"],"pit")
        self.rival["scatter"]=3
        self.assertIsNone(self.forecast()["watch"][0]["earliest"])

    def test_grid_reset(self):
        grid=futam.Grid()
        for i in range(1,6):
            row=dict(self.rival,laps=i,ls1=30,ls2=35,ls3=35)
            result=grid.update([row],True)
        self.assertEqual(result[0]["paceSamples"],3)
        self.assertEqual(grid.update([row],True)[0]["paceSamples"],3)
        self.assertEqual(result[0]["splitPace"],[30,35,35])
        self.assertEqual(grid.update([dict(row,inPit=True)],True)[0]["paceSamples"],0)
        self.assertEqual(grid.update([dict(row,laps=6)],True)[0]["paceSamples"],0)
        grid.update([],True)
        self.assertEqual(grid.entries,{})

    def test_outlier(self):
        grid=futam.Grid()
        for i in range(7):
            r=grid.update([dict(self.rival,laps=i,last=160 if i==4 else 100)],True)
        self.assertEqual(r[0]["last"],100)
        self.assertEqual(r[0]["paceSamples"],4)

    def test_windows_from_real_planner(self):
        self.st.update(me=dict(fuel=14,fuelCap=14,fuelPerLap=2),requiredStops=0)
        self.st["session"].update(name="VERSENY",maxLaps=15)
        laps=[dict(ido_s=100+i*.2,s1=30,s2=35,kor=i,allas_s=16) for i in range(5)]
        self.plan=tervezo.elemzes(self.st,self.car,laps,[],[],[])
        self.assertEqual(self.plan["pace"]["splits"],[30,35,35.4])
        self.assertEqual(self.plan["box"]["capacity"],6)
        self.assertEqual(len(self.forecast()["pick"]),2)
