import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import coach
import edzo
import radiotar
from versenyiranyitas import mernok_mondat
from mernok import Mernok


class RC4(unittest.TestCase):
    def setUp(self):
        m=self.m=Mernok.__new__(Mernok)
        m.beall={"nyelv":"hu"}
        m.utoljara={}
        m.mond=Mock()
        m._nyers_naplo=Mock()

    def test_pit_edge(self):
        m=self.m
        for t,state in [(0,1),(.1,1),(.2,0),(.3,1),(.4,0),(1,0),(1.2,1)]:
            with patch("mernok.time.monotonic",return_value=t):
                m._boxkeres(86,dict(pitState=state))
        self.assertEqual([x.args[0].code for x in m.mond.call_args_list],["pit_request","pit_cancel","pit_request"])
        for state in [2,3,4,5,1]:
            m._boxkeres(86,dict(pitState=state,inPit=True))
        self.assertEqual(m.mond.call_count,3)

    def test_pit_entry_is_not_cancellation(self):
        for t,state in enumerate([1,0,2,3,4,0,0,0]):
            with patch("mernok.time.monotonic",return_value=t):
                self.m._boxkeres(90,dict(pitState=state))
        self.m.mond.assert_called_once()

    def test_two_detectors(self):
        m=self.m
        m.spot=dict(bal=False,jobb=False,valt=0,off=False,mogott=False)
        with patch("mernok.time.monotonic",return_value=100):
            m._slow_call(0,"slow_ahead",m=200,nev="A",hol="")
        with patch("mernok.time.monotonic",return_value=104.76):
            m._spotter(dict(spd=130,cars=[dict(x=0,z=-45,spd=20,id=i) for i in (0,7)]))
            m._slow_call(0,"stopped_ahead",m=50,nev="A",hol="")
        self.assertEqual([(x.args[0].code,x.args[0].vehicle) for x in m.mond.call_args_list],
                         [("slow_ahead",0),("sp_slow",7),("stopped_ahead",0)])

    def test_short_sector(self):
        import pitwall
        for n in (1,2,3):
            msg=dict(kind="flag",code="sector_yellow_here",sector=n)
            for lang in ("hu","en"):
                self.assertEqual(pitwall.radio_hang(msg,lang),getattr(self.m.T("sector_yellow",s=n),lang))

    def test_delta(self):
        for value,expected in [("2,2","két másodperc és két tized"),("3,0","három másodperc"),("0,2","két tized")]:
            msg=dict(kind="lap",code="lap",text=f"Köridő 1:52.863, +{value} a legjobbhoz.")
            self.assertEqual(radiotar.fragments(msg,"hu")[-1],expected+" a hátrányod.")

    def test_headlights(self):
        m=self.m
        m._my_number="83"
        m._lights={"en":False}
        m._jatek_uzenet("Car 42 turn on your headlights")
        m.mond.assert_not_called()
        m._jatek_uzenet("Car 83 turn on your headlights")
        self.assertEqual(m.mond.call_args.args[0].code,"lights_required")
        m._lights["en"]=True
        m._jatek_uzenet("TURN ON YOUR HEADLIGHTS NOW: B1")
        m.mond.assert_called_once()
        self.assertIn("villogtass",mernok_mondat("Excessive flashing of headlights is not permitted")[0])
        self.assertIn("kötelező",mernok_mondat("Headlights are now required")[0])

    def test_darkness(self):
        m=self.m
        def step(t,light,on=False,pit=False):
            with patch("mernok.time.time",return_value=t):
                m._fenyszoro({"me":{"speed":100}},{"inPit":pit,"me":True},
                             dict(en=on,feny=light,masok=1,masokDb=25))
        for t in (100,110,120):
            step(t,.6)
        step(130,None)
        step(140,.1,pit=True)
        step(145,.1)
        step(147,.1)
        m.mond.assert_not_called()
        step(148,.1)
        step(150,.1)
        step(190,.1,True)
        step(220,.1,True)
        m.mond.assert_called_once()
        self.assertNotIn("versenyirányítás",str(m.mond.call_args.args[0]))

    def test_pedals(self):
        def sample(g):
            return [dict(t=i*.05,brk=50 if i<10 else 0,thr=60 if i>=g else 0) for i in range(25)]
        self.assertEqual(coach.pedal_transition(sample(6)),-.2)
        self.assertEqual(coach.pedal_transition(sample(16)),.3)
        self.assertIsNone(coach.pedal_transition(sample(24)))
        e=dict(ido_kul=.3,gurulas_kul_m=14,most=dict(pedal_s=1.42),ref=dict(pedal_s=1.66),min_seb_kul=-12)
        self.assertEqual(edzo.reason(e),"speed")
        e["most"]["pedal_s"]=2
        self.assertEqual(edzo.reason(e),"coast")

    def test_lap(self):
        def parts(lap):
            return radiotar.fragments(dict(kind="pb",code="pb",text="Új legjobb kör: "+lap+"!"),"hu")
        self.assertEqual(parts("1:50.674"),["egy perc ötven másodperc és","hatszázhetvennégy ezred.","Új legjobb kör!"])
        self.assertEqual(parts("2:03.002")[:4],["két perc három másodperc és","két ezred.","Új legjobb kör!"])

    def test_coach(self):
        m=self.m
        m._mode="practice"
        m._veszely={}
        m._elfoglalt=lambda:False
        m._jatek_sarga_volt=m._kek_aktiv=False
        m.sarga_szektorok=[]
        m._zavar=set()
        m._track_length=5400
        m._lap_dist=100
        trainer=m.trainer=edzo.Trainer.__new__(edzo.Trainer)
        trainer.sid=86
        trainer.map={"corners":[dict(n=9,name="T11")]}
        self.assertEqual(trainer.turn_title(9),("Tizenegyes kanyar","Turn 11"))
        trainer.battle=0
        trainer.advice=lambda lap:("Tanács","Tip",None)
        for lap in (3,4,5,6):
            m._edzo_radio({"me":dict(speed=120,lap=lap)}, {}, 5)
        m.mond.assert_called_once()
        m._edzo_radio({"me":dict(speed=120,lap=7)}, {}, 5)
        self.assertEqual(m.mond.call_count,2)
