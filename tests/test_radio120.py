import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import coach
import pitwall
from hang import Hang
from mernok import Mernok


class Radio120(unittest.TestCase):
    def setUp(self):
        self.m = Mernok.__new__(Mernok)
        self.m.beall = {"nyelv": "hu"}
        self.m.utoljara = {}
        self.m.kov_id = 1
        self.m.uzenetek = []
        self.m.naplo = Mock()

    def test_sarga_utan_egyszer_tiszta(self):
        for t, f in [(100, 1), (101, 1), (102, 0), (105, 0)]:
            with patch("mernok.time.time", return_value=t):
                if t == 102:
                    self.m.mond(self.m.T("yellow_passed"), "flag", "sargaelhagy", 10)
                self.m._sarga({}, {}, [0, 0, f], 3, lambda i: i+1)
        self.assertEqual([x["code"] for x in self.m.uzenetek], ["sector_yellow_here", "yellow_passed"])
        self.assertEqual(self.m.uzenetek[0]["sector"], 3)

    def test_elore(self):
        with patch.object(pitwall, "MERNOK", self.m), patch.object(pitwall, "HANG") as h:
            for ny in ("hu", "en"):
                self.m.beall["nyelv"] = ny
                pitwall.hang_elokeszit()
                lista = h.elore.call_args.args[0]
                self.assertEqual({l for _, l in lista}, {ny})
                self.assertIn((str(self.m.T("sector_yellow", s=3)), ny), lista)
                self.assertIn((pitwall.radio_hang({"kind": "traffic"}, ny), ny), lista)
                self.assertFalse(any("{" in s for s, _ in lista))

    def test_kanyar(self):
        auto = dict(id=1, lapDist=1000)
        st = dict(trackLen=5700, cars=[auto, dict(id=2, lapDist=990)],
                  me=dict(lap=5, tyres=[dict(carcass=45)], damage=dict(impactAgo=1, impactMag=12, dent=[1])))
        self.m._korulmeny(st, auto, dict(mySector=3, sectorFlags=[0, 0, 1]), lambda i:i+1)
        self.assertEqual(self.m._zavarok[5][40], {"yellow", "traffic", "cold", "damage", "incident"})
        st["me"] = dict(lap=6)
        st["cars"] = [auto]
        self.m._korulmeny(st, auto, dict(mySector=2, sectorFlags=[0,0,1]), lambda i:i+1)
        self.assertFalse(self.m._zavar)
        nyom = [{"excluded":{"40":["yellow"], "0":["traffic"]}}]
        self.assertTrue(coach.zavart(nyom, 800, 1200, 5700))
        self.assertTrue(coach.zavart(nyom, 5500, 5800, 5700))
        self.assertFalse(coach.zavart(nyom, 1400, 1800, 5700))

    def test_ket_szal_es_cache(self):
        with tempfile.TemporaryDirectory() as d, patch("hang.urllib.request.urlopen") as url:
            ketto = threading.Event()
            tovabb = threading.Event()
            calls = []
            def adat():
                calls.append(1)
                if len(calls) == 2:
                    ketto.set()
                tovabb.wait(3)
                return b"ID3"+b"x"*800
            url.return_value.__enter__.return_value.read.side_effect = adat
            h = Hang(dict(elevenlabs_api_kulcs="test", elevenlabs_hang="test"), d)
            h.elore([("A", "en"), ("B", "en"), ("A", "en"), ("C", "en")])
            try:
                self.assertTrue(ketto.wait(2))
                self.assertEqual(len(calls), 2)
            finally:
                tovabb.set()
            h.q.join()
            self.assertTrue(h.fajl("A", "en"))
            self.assertEqual(url.call_count, 3)
