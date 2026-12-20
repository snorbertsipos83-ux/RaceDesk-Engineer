import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import radiotar as rt
from hang import Hang
from mernok import Mernok


class RadioMemory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        m = self.m = Mernok.__new__(Mernok)
        m.mappa = folder.name
        m.library = rt.Library(folder.name)
        self.addCleanup(m.library.db.close)
        m.beall = dict(nyelv="hu",anthropic_api_kulcs="test")
        m.naplo,m.utoljara,m.uzenetek,m.kov_id = Mock(),{},[],1
        m.radio_lock,m.q,m.trainer = threading.Lock(),queue.Queue(),None
        m.utolso_allapot = dict(me=dict(fuel=10,lap=4,fuelPerLap=2),session=dict(track="Glen"))
        m.last_live,m.variant = time.monotonic(),0

    def test_persistent_archive_includes_spotter(self):
        for i in range(220):
            self.m._kiad("Álló autó "+str(i),"spot")
        lib=rt.Library(self.m.mappa)
        self.addCleanup(lib.db.close)
        page=lib.snapshot(search="álló")
        self.assertEqual(page["total"],220)
        self.assertEqual(len(page["rows"]),30)
        self.assertEqual(lib.snapshot(page["rows"][-1]["seq"])["rows"][0]["seq"],190)
        self.assertEqual(len(self.m.uzenetek),60)

    def test_live_values(self):
        m=self.m
        for fuel in (10,8):
            m.utolso_allapot["me"]["fuel"]=fuel
            m.pilota_uzenet("Mennyi üzemanyag maradt?")
            self.assertIn(str(fuel)+",0 liter",m.uzenetek[-1]["text"])
        self.assertTrue(m.q.empty())
        m.last_live-=10
        m.pilota_uzenet("Hányadik vagyok?")
        self.assertEqual(m.uzenetek[-1]["text"],"Nincs friss adat.")
        m.pilota_uzenet("Milyen volt a köröm Daytonában?")
        self.assertEqual(m.q.get_nowait()[0],"kerdes")

    def test_offline_skips_ai(self):
        m=self.m
        m.beall["radio_offline"]=True
        m.pilota_uzenet("Milyen volt a köröm?")
        self.assertTrue(m.q.empty())
        m.pilota_uzenet("Mennyi üzemanyag maradt?")
        self.assertIn("10,0 liter",m.uzenetek[-1]["text"])
        self.assertFalse(m.api_kulcs())

    def test_archived_messages_not_reused_as_answers(self):
        m=self.m
        m._kiad("Üzemanyag 80 liter","engineer")
        m.pilota_uzenet("Mennyi üzemanyag maradt?")
        self.assertEqual(m.library.snapshot()["stats"]["avoided"],1)
        self.assertIn("10,0 liter",m.uzenetek[-1]["text"])

    def test_answers(self):
        st=self.m.utolso_allapot
        st["session"]["trackTemp"]=37.1
        self.assertEqual(rt.answer("range",st,{},{},'en')[-1],"5.0 laps.")
        self.assertEqual(rt.answer("trackTemp",st,{},{},'hu')[-1],"37 °C.")
        self.assertIsNone(rt.answer("window",st,{"box":{"target":2,"end":3}},{},'hu'))
        self.assertIsNone(rt.race({}, {}, 'hu',0))
        self.assertIn("közelít",rt.race({},{"behind":{"catch":2,"gain":1}},'hu',0)[0])

    def test_cached_definitions_are_context_free(self):
        m=self.m
        m.library.remember("definition:hu:abs","Blokkolásgátló.")
        m.pilota_uzenet("Mi az ABS?")
        self.assertEqual(m.uzenetek[-1]["source"],"memory")
        m.pilota_uzenet("Mi az ABS beállításom?")
        self.assertEqual(m.q.get_nowait()[0],"kerdes")
        m.beall["nyelv"]="en"
        m.pilota_uzenet("What is ABS?")
        self.assertEqual(m.q.get_nowait()[0],"definition")

    def test_exact_translations(self):
        lib=self.m.library
        lib.remember("rc:car 42","42-es autó")
        self.assertIsNone(lib.translation("rc:car 41"))
        self.assertEqual(lib.translation("rc:car 42"),"42-es autó")

    def test_merged_yellows(self):
        m=self.m
        for t,flags in [(1,[0,1,1]),(1.3,[0,1,1]),(1.6,[0,1,0])]:
            with patch("mernok.time.time",return_value=t):
                m._sarga({}, {}, flags,1,lambda i:i+1)
        self.assertEqual(m.uzenetek[0]["sectors"],[2,3])
        self.assertEqual(m.uzenetek[1]["sector"],2)
        m._kiad(m.T("yellow_car",m=100,mi="álló",hol=""),"flag")
        self.assertLess(m.uzenetek[-1]["priority"],-3)

    def test_number_fragments(self):
        self.assertEqual(rt.clock_parts("1:49.006","hu")[-3:],["nulla","nulla","hat"])
        self.assertEqual(rt.clock_parts("1:49.896","en")[-3:],["eight","nine","six"])
        self.assertEqual(rt.fragments(dict(kind="flag",code="lap"),"hu"),[])
        self.m._kiad(self.m.T("strat_window",a=2,b=5,hely=3,kihez=""),"strat")
        self.assertIn("második",rt.fragments(self.m.uzenetek[-1],"hu"))

    @patch("hang.urllib.request.urlopen")
    def test_cached_audio_and_missing_parts(self,url):
        url.return_value.__enter__.return_value.read.return_value=(Path(__file__).resolve().parents[1]/"pc/gyari/hang/hu_001.mp3").read_bytes()
        h=Hang(dict(elevenlabs_api_kulcs="test",elevenlabs_hang="voice"),self.m.mappa)
        h.library=self.m.library
        def call(value):
            m=dict(kind="pb",code="pb",text="Új legjobb kör: "+value+"!")
            return h.clips(m,m["text"],"hu","voice",5)
        first=call("1:49.896")
        self.assertEqual(len(first),3)
        self.assertEqual(url.call_count,3)
        self.assertEqual(call("1:49.896"),first)
        call("1:49.897")
        self.assertEqual(url.call_count,4)
        h.beall["radio_offline"]=True
        self.assertEqual(call("1:49.896"),first)
        self.assertFalse(call("1:49.893"))
        self.assertEqual(url.call_count,4)
        self.assertEqual(h.library.snapshot()["stats"]["hit"],2)

    @patch("hang.urllib.request.urlopen")
    def test_full_clip_first_and_isolation(self,url):
        h=Hang(dict(elevenlabs_api_kulcs="test",elevenlabs_hang="voice",radio_offline=True),self.m.mappa)
        m=dict(kind="pb",code="pb",text="Új legjobb kör: 1:49.896!")
        f=h._kulcs_fajl(m["text"],"hu","voice")
        Path(f).write_bytes(b"existing")
        self.assertEqual(h.clips(m,m["text"],"hu","voice",5),[f])
        self.assertFalse(h.clips(m,m["text"],"hu","other",5))
        self.assertFalse(h.clips(m,m["text"],"en","voice",5))
        h.hangok_frissit()
        with self.assertRaises(RuntimeError):
            h.atir(b"data","audio/wav","hu")
        url.assert_not_called()
