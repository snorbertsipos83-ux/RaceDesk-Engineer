import sqlite3
import json, tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch
from mernok import LightLog, Mernok
import sys
import threading
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import archivum, edzo, radiotar, setup_nevek, frissites, pitwall


class Release30(unittest.TestCase):
    def test_precision(self):
        for value,expected in [("762","hétszázhatvankét ezred."),("042","negyvenkét ezred."),
                               ("010","egy század."),("200","két tized."),("059","ötvenkilenc ezred.")]:
            text="Köridő 1:50."+value+", +1,2 a legjobbhoz."
            self.assertEqual(radiotar.fragments(dict(code="lap",text=text),"hu"),
                             ["egy perc ötven másodperc és",expected,"egy másodperc és két tized a hátrányod."])
        self.assertEqual(radiotar.fragments(dict(code="pb",text="Új legjobb kör: 1:50.000!"),"hu"),
                         ["egy perc ötven másodperc.","Új legjobb kör!"])

    def test_settings_are_not_positions(self):
        state=setup_nevek.szovegesen([dict(nev="hátsó stabilizátor",uj="P2",regi="P1 (soft)")],1)
        self.assertEqual(state,"hátsó stabilizátor második fokozat, eddig első fokozat")

    def test_filtered_setup_median(self):
        a=archivum.Archivum.__new__(archivum.Archivum)
        a.lock=threading.Lock()
        a.db=sqlite3.connect(":memory:")
        self.addCleanup(a.db.close)
        a.db.row_factory=sqlite3.Row
        a.db.execute("CREATE TABLE korok(szakasz_id,setup_id,ido,ervenyes,box)")
        for setup,times in [(1,[91.8,90.5,98.1,90.2,90.9,89.7]),(2,[90.665,90.610,90.721])]:
            a.db.executemany("INSERT INTO korok VALUES(17,?,?,1,0)",[(setup,x) for x in times])
        self.assertEqual(a.szakasz_setup_hatas(17,2,1,details=True),(.165,True,True))

    def test_line(self):
        e=dict(ido_kul=.3,kijarat_kul=-4,kanyar=9,apex_m=450,most=dict(ido=20),vonal_m=-1.5)
        self.assertIn("1,5 méterrel kijjebb",edzo.focus_for([[e],[e]],{})["hu"])
        self.assertIsNone(edzo.focus_for([[e],[dict(e,vonal_m=1.5)]],{}))

    def test_version(self):
        self.assertGreater(frissites.verzio_tuple(pitwall.VERZIO),frissites.verzio_tuple("3.0.0"))
        for old in ("2.1.0","3.0.0-rc.9"):
            self.assertGreater(frissites.verzio_tuple(pitwall.VERZIO),frissites.verzio_tuple(old))

    def test_stationary_warning_only_on_track(self):
        m=Mernok.__new__(Mernok)
        m.mond=Mock()
        m.beall={"nyelv":"hu"}
        with patch("mernok.time.time") as clock:
            for i,(pit,paused) in enumerate([(True,False),(True,False),(False,True),(False,True),(False,False),(False,False)]):
                clock.return_value=100+i*4
                m._fenyszoro(dict(me={"speed":0},paused=paused),dict(inPit=pit,me=True),dict(en=False,feny=.35))
                self.assertEqual(m.mond.call_count,int(i==5))

    def test_light_log(self):
        with tempfile.TemporaryDirectory() as d,patch("mernok.time.time") as clock:
            log=LightLog(d,17,"Demo")
            m=Mernok.__new__(Mernok)
            m.mond=Mock()
            m.beall={"nyelv":"hu"}
            m._nyers_naplo=Mock()
            m.light_log=log
            m._my_number="83"
            clock.return_value=100
            lights=dict(feny=.35904,sampleTime=99.5,en=False)
            log.update(lights,False,0)
            log.update(lights,False,0)
            m._jatek_uzenet("Car 42 Turn on your headlights")
            self.assertFalse(log.first)
            m.pilota_uzenet("Lámpa most!")
            self.assertNotIn("game",log.first)
            m._jatek_uzenet("TURN ON YOUR HEADLIGHTS NOW: B1")
            clock.return_value=102
            log.update(dict(lights,feny=.35,sampleTime=102),False,0)
            m._jatek_uzenet("Turn on your headlights")
            self.assertEqual(log.first["game"]["level"],.35904)
            self.assertEqual([json.loads(s)["source"] for s in Path(log.path).read_text("utf8").splitlines()],
                             ["sample","pilot","game","sample"])
            clock.return_value=109
            self.assertFalse(log.event("pilot"))
            log.event("relay")
            self.assertIsNone(log.first["relay"]["level"])

    def test_capture_and_stale_rest(self):
        f=pitwall.Feldolgozo({})
        e=pitwall.rF2Extended()
        self.assertEqual(f.jatek_uzenetek(e),[])
        e.mDisplayedMessageUpdateCapture=b"Turn on your headlights"
        self.assertEqual(f.jatek_uzenetek(e),["Turn on your headlights"])
        self.assertEqual(f.jatek_uzenetek(e),[])
        cw={"lightLevel":.35904049}
        f.garazs_rest={"/rest/garage/UIScreen/CarSetupOverview":{"currentWeather":cw}}
        f.light_sample=(100,99,4,cw)
        with patch("pitwall.time.monotonic",return_value=101) as clock:
            self.assertEqual(f.fenyszoro_adat(None,None,0,None)["feny"],.35904)
            clock.return_value=105
            self.assertIsNone(f.fenyszoro_adat(None,None,0,None)["feny"])
