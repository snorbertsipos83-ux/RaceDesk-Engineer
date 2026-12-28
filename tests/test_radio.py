import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from mernok import Mernok
from pitwall import Feldolgozo
from versenyiranyitas import esemeny_kulcs, esemeny_mondat, radio_kulcs


class RadioTeszt(unittest.TestCase):
    def setUp(self):
        m = self.m = Mernok.__new__(Mernok)
        m.beall, m.utoljara, m.mogotte_tav = {}, {}, {}
        m._kiad = Mock()
        m._nyers_naplo = Mock()
        self.me = dict(me=True, cls="GT3", id=0, lapDist=1000, total=1000)
        self.other = dict(id=1, cls="HY", num=35, lapDist=909, total=909)
        self.st = dict(trackLen=5700, me=dict(speed=180), cars=[self.me, self.other])

    def test_forgalom_nem_zaszlo(self):
        for d in (909, 913, 920, 925):
            self.other["lapDist"] = d
            self.m._kek(self.st, self.me, False)
        self.m._kiad.assert_called_once()
        u, kind, _ = self.m._kiad.call_args.args
        self.assertEqual(kind, "traffic")
        self.assertIn("35", u.hu)
        self.assertNotIn("zászló", u.hu.lower())
        self.assertNotIn("flag", u.en.lower())
        self.m._kek(self.st, self.me, True)
        self.assertEqual(self.m._kiad.call_args.args[1], "blue")

    def test_hivatalos_elso(self):
        self.m._kek(self.st, self.me, False)
        self.other["lapDist"] += 5
        self.m._kek(self.st, self.me, True)
        self.m._jatek_uzenet("Blue Flag - Stay Predictable")
        with patch("mernok.time.time", return_value=self.m.utoljara["kek"]+31):
            self.m._kek(self.st, self.me, True)
        self.m._kiad.assert_called_once()
        self.assertEqual(self.m._kiad.call_args.args[1], "blue")

    def test_sarga_masik_szektor(self):
        # Daytona: 9 másodperc sárga a harmadikban, a pilóta még a másodikban van.
        for t in (100,101,108):
            with patch("mernok.time.time", return_value=t):
                self.m._sarga(self.st, self.me, [11,11,1], 2, lambda i: i+1)
        self.m._kiad.assert_called_once()
        self.assertEqual(self.m._kiad.call_args.args[0].hu,"Sárga zászló a 3. szektorban!")
        self.assertEqual(self.m._kiad.call_args.args[1],"flag")
        self.assertEqual(self.m.sarga_szektorok,[3])
        for t, sz in [(109,2),(111,2),(114,3)]:
            with patch("mernok.time.time",return_value=t):
                self.m._sarga(self.st,self.me,[11,11,11],sz,lambda i:i+1)
        self.assertEqual(self.m.sarga_szektorok,[])
        self.m._kiad.assert_called_once()

    def test_sarga_belepes(self):
        for t,sz in [(100,2),(101,2),(102,3),(103,3),(104,3)]:
            with patch("mernok.time.time",return_value=t):
                self.m._sarga(self.st,self.me,[11,11,1],sz,lambda i:i+1)
        # távoli sárga, belépéskor azonnal „Sárga zászló!”, és ha megmarad, a részlet
        self.assertEqual([h.args[0].code for h in self.m._kiad.call_args_list],["sector_yellow","sector_yellow_most","sector_yellow_here"])
        self.assertIn("te szektorodban",self.m._kiad.call_args.args[0].hu)

    def test_sarga_szures(self):
        for t,box,phase in [(100,True,5),(102,True,5),(103,False,6),(104,False,6),(105,False,5)]:
            with patch("mernok.time.time",return_value=t):
                self.m._sarga(self.st,dict(self.me,inPit=box),[11,11,1],2,lambda i:i+1,fazis=phase)
        self.m._kiad.assert_not_called()

    def test_sarga_egyeni_jelzessel(self):
        for t in (100,101,102):
            with patch("mernok.time.time",return_value=t):
                self.m._jatek_sarga_volt=True
                self.m._sarga(self.st,self.me,[1,11,1],1,lambda i:i+1,jatek_mod=True)
        self.m._kiad.assert_called_once()
        self.assertEqual(self.m._kiad.call_args.args[0].hu,"Sárga zászló a 3. szektorban!")
        self.assertEqual(self.m.sarga_szektorok,[1,3])

    def test_palyahatar(self):
        for raw, expected in [("No Further Action","nem kaptál büntetést"),
                              ("Warning","figyelmeztetést"), ("Drive Through Penalty","áthajtásos"),
                              ("Invalid Lap Off Track","érvénytelenítették"),
                              ("Invalid Lap Cut Track","Levágtad")]:
            line = f'<TrackLimits Driver="Teszt" ID="0" CurrentPoints="0.25">{raw}</TrackLimits>'
            hu, en = esemeny_mondat(line,"Teszt",0)
            self.assertEqual(raw,en)
            self.assertIn(expected,hu)
            self.assertIn("0,25",hu)
            self.assertIsNone(esemeny_mondat(line,"Más",1))

    def test_kontakt(self):
        for t, ero, partner in [(100,16.22,46),(100.004,64.55,46),(100.1,14,47),(103,17,46)]:
            s = f'<Incident et="{t}">Teszt(0) reported contact ({ero}) with another vehicle Pilot({partner})</Incident>'
            hu, en = esemeny_mondat(s,"Teszt",0)
            with patch("mernok.time.time",return_value=t):
                self.m.mond(hu,"rc",*radio_kulcs(s,esemeny_kulcs(s)),rc=en)
        self.assertEqual(self.m._kiad.call_count,3)


class FogyasztasTeszt(unittest.TestCase):
    def test_tankolas(self):
        f = Feldolgozo.__new__(Feldolgozo)
        f.fogyasztasok = []
        f.uzema_kor_eleje, f.uzema_ref_d = 98.09, 0
        for liter, d in [(98,210),(101,228),(100.9,500)]:
            self.assertEqual(f._fogyasztas(liter,d,5700,True),0)
        self.assertEqual(f._fogyasztas(100.8,600,5700,False),0)
        self.assertAlmostEqual(f._fogyasztas(99.2,3350,5700,False),3.4)
        self.assertAlmostEqual(f._fogyasztas(98.01,5300,5700,False),3.431875)
        f.fogyasztasok = [3.3,3.5]
        self.assertAlmostEqual(f._fogyasztas(101,228,5700,True),3.4)
