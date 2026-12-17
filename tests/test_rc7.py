import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import edzo
from pitwall import vehicle_identity, radio_hang


class RC7(unittest.TestCase):
    def test_vehicle(self):
        car=dict(manufacturer="McLaren",displayProperties=dict(displayName="Team #8",fullTreePath="Challenge, GT3, McLaren 720S LMGT3 Evo"))
        g={"/rest/garage/summary":dict(car=car,activeSetup="<Fixed Setup>")}
        self.assertEqual(vehicle_identity(g,"Team #8","GT3"),dict(category="GT3",maker="McLaren",model="McLaren 720S LMGT3 Evo",fixed=True))
        self.assertIsNone(vehicle_identity(g,"Team #9","GT3")["fixed"])

    def test_radio(self):
        msg=dict(code="track_limits",rc="Lap deleted",text="detail")
        self.assertEqual(radio_hang(msg,"hu"),"Érvénytelen kör.")
        self.assertEqual(msg["text"],"detail")

    def test_gap(self):
        trace=[dict(t=i*.1,d=i*5) for i in range(20)]
        trace[10]["t"]+=1
        self.assertIsNone(edzo.phase_metrics(trace,0,100))

    def test_memory(self):
        t=edzo.Trainer.__new__(edzo.Trainer)
        t.sid,t.memory=1,{}
        data=dict(lap=5,patterns=[dict(key="phase-20-exit-traction")])
        for lap in [5,5,6]:
            data["lap"]=lap
            t.remember_patterns(data)
        self.assertEqual(data["patterns"][0]["seen"],2)

    def test_inference(self):
        ref=dict(turn=.3,speed=100,steering=.2,tc=0,power=.2)
        self.assertEqual(edzo.phase_hint(dict(ref,turn=.2,steering=.4),ref),"front")
        self.assertIsNone(edzo.phase_hint(dict(ref,turn=.2,steering=.4,speed=130),ref))
        self.assertEqual(edzo.phase_hint(dict(ref,tc=.6),ref),"traction")
