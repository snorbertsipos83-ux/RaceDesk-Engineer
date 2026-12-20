import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pc'))
from mernok import LightLog, Mernok
from lmu_ocr import Reader

class ScreenTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        m=self.m=Mernok.__new__(Mernok)
        m.beall={'nyelv':'hu'}
        m.mond=Mock()
        m._nyers_naplo=Mock()
        m.ocr_reader=self.reader=Reader(m.beall)
        m.light_log=LightLog(folder.name,1,'Watkins')
        self.t=int(time.time()*1000)-500
        m._lights=dict(en=False,feny=.374,gameTime=79577,sampleTime=self.t/1000-.3)
        m.light_log.update(m._lights,False,0)
        self.st=dict(lights=m._lights,game='lmu')

    def test_game_clock_and_dedupe(self):
        m=self.m
        m.light_log.update(dict(m._lights,sampleTime=self.t/1000+.1,feny=.37),False,0)
        self.reader.result(1,'lights '+str(self.t))
        m._screen_lights(self.st,1)
        self.assertEqual(m.light_log.first['ocr']['level'],.374)
        self.assertEqual(m.light_log.first['ocr']['gameTime'],79577)
        self.assertNotIn('game',m.light_log.first)
        m._jatek_uzenet('Turn on your headlights')
        self.assertIn('game',m.light_log.first)
        m.mond.assert_called_once()
        self.assertEqual(m.mond.call_args.args[0].code,'lights_required')

    def test_inactive(self):
        for st in [dict(self.st,game='gt7'),dict(self.st,paused=True),dict(self.st,garageMenu=True),dict(self.st,lights={'en':True})]:
            self.reader.pending=(1,self.t/1000)
            self.m._screen_lights(st,1)
            self.assertIsNone(self.reader.request)
        self.m.mond.assert_not_called()

    def test_stale_disabled_other_session(self):
        for sid,stamp,on in [(2,self.t,True),(1,self.t-6000,True),(1,self.t,False)]:
            self.reader.pending=(sid,stamp/1000)
            self.m.beall['lights_ocr']=on
            self.m._screen_lights(self.st,1)
        self.m.mond.assert_not_called()

    def test_held(self):
        self.reader.result(1,'lights '+str(self.t))
        self.reader.pending=None
        self.reader.result(1,'lights '+str(self.t+20000))
        self.assertIsNone(self.reader.pending)
        for _ in range(3):self.reader.result(1,'scanning')
        self.reader.result(1,'lights '+str(self.t+21000))
        self.assertIsNotNone(self.reader.pending)
