from pathlib import Path
import tempfile,unittest,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import race_signal as r

class Signals(unittest.TestCase):
    def test_flag_is_not_result(self):
        for pos in (7,8):
            s=r.Signals()
            self.assertEqual(s.step(dict(phase=8,pos=pos,finishStatus=0),True),["flag_end"])
            self.assertEqual(s.step(dict(phase=8,pos=11,finishStatus=1),True),["finished"])
            self.assertEqual(s.step(dict(phase=8,pos=10,finishStatus=1),True),[])
            self.assertIsNone(s.official)

    def test_pit(self):
        s=r.Signals()
        self.assertEqual(s.step(dict(phase=5,yellowState=4),False),[])
        for y,code in [(2,"pit_closed"),(3,"lead_only"),(4,"pit_open")]:
            self.assertEqual(s.step(dict(phase=6,yellowState=y),True),[code])
        self.assertEqual(s.step(dict(phase=6,yellowState=4),True),[])
        self.assertIsNone(r.parse("Pit window open"))
        self.assertEqual(r.parse("Pit lane is now open!"),"pit_open")
        self.assertEqual(r.parse("Pit exit closed"),"exit_closed")
        self.assertTrue(s.accept("pit_open",1))
        self.assertFalse(s.accept("pit_open",2))
        self.assertTrue(s.accept("pit_closed",3))
        self.assertTrue(s.accept("pit_open",4))

    def test_start(self):
        s=r.Signals()
        self.assertEqual(r.parse("2 minutes until the race start"),"count_120")
        self.assertEqual(r.parse("Race starts in 30 seconds"),"count_30")
        self.assertEqual(s.step(dict(phase=3,startLight=0),True),[])
        self.assertEqual(s.step(dict(phase=3,startLight=1,redLights=5),True),["lights"])
        self.assertEqual(s.step(dict(phase=4),True),[])
        self.assertEqual(r.Signals().step(dict(phase=4),True),["lights"])
        self.assertEqual(r.Signals().step(dict(phase=4),False),[])
        s.step(dict(phase=5),True)
        self.assertFalse(s.accept("count_30",9))

    def test_result(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"race.xml"
            f.write_text('<!DOCTYPE rF [\n<!ENTITY rFEnt "rFactor Entity">\n]>'+"<root><TrackCourse>Test</TrackCourse><TrackLength>5000</TrackLength><Race><DateTime>900</DateTime><Driver><Name>A</Name><Position>1</Position><ClassPosition>1</ClassPosition><Laps>7</Laps><FinishStatus>Finished Normally</FinishStatus></Driver></Race></root>")
            self.assertEqual(r.result(f,"Test",5000,"A",901,1900)["position"],1)
            for args in [("Test",5000,"A",1200),("Test",5000,"B",901),("Other",5000,"A",901),("Test",4500,"A",901)]:
                self.assertIsNone(r.result(f,*args,1900))
            f.write_text('<!DOCTYPE rF [\n<!ENTITY rFEnt "rFactor Entity">\n]>'+"<root>")
            self.assertIsNone(r.result(f,"Test",5000,"A",901,1900))
