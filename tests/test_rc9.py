import sys
import unittest
from unittest.mock import Mock
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import rc9
from mernok import Mernok
from versenyiranyitas import mernok_mondat


class RC9(unittest.TestCase):
    def test_stop_once(self):
        w=rc9.StopWatch()
        events=[i for i in range(22) if w.update(1,i,100 if i==0 else 0,True)]
        self.assertEqual(events,[4])
        self.assertFalse(w.update(1,22,50,True))
        self.assertEqual([i for i in range(23,30) if w.update(1,i,0,True)],[26])

    def test_sparse_stop(self):
        w=rc9.StopWatch()
        samples=[(0,40),(.2,1),(2.56,.5),(3.3,.1),(5.84,0)]
        self.assertEqual([t for t,v in samples if w.update(1,t,v,True)],[3.3])

    def test_no_grid_pit_stale_or_session_switch(self):
        for sid,active,start in [(1,False,1),(2,True,1),(1,True,5)]:
            w=rc9.StopWatch()
            w.update(1,0,100,True)
            self.assertFalse(any(w.update(sid,i,0,active) for i in range(start,20)))

    def test_rejoin_recipient_and_cooldown(self):
        m=Mernok.__new__(Mernok)
        m._my_number="8"
        m._nyers_naplo=Mock()
        m._kiad=Mock()
        m.beall={"nyelv":"hu"}
        m.utoljara={}
        m._jatek_uzenet("Car #7: Be careful when rejoining the circuit")
        m._kiad.assert_not_called()
        m._rejoin()
        m._jatek_uzenet("Car #8: Be careful when rejoining the circuit")
        m._kiad.assert_called_once()
        self.assertEqual(m._kiad.call_args.args[0].code,"rejoin_local")
        self.assertTrue(mernok_mondat("Skipping Formation Lap ...")[1])

    def test_release_channel(self):
        tag="v3.0.0-rc.10"
        asset=dict(size=200,browser_download_url=f"https://github.com/{rc9.REPO}/releases/download/{tag}/RaceDesk-3.0-RC10.zip")
        item=dict(tag_name=tag,prerelease=True,assets=[asset])
        ver="3.0.0-rc.9"
        self.assertEqual(rc9.next_release([item],ver)["uj"],tag[1:])
        self.assertFalse(rc9.next_release([item],tag[1:]))
        self.assertFalse(rc9.next_release([item],"2.1.0"))
        for bad in [dict(item,draft=True),dict(item,prerelease=False),dict(item,assets=[dict(asset,browser_download_url="https://invalid.example")])]:
            self.assertFalse(rc9.next_release([bad],ver))

    def test_setup_variation(self):
        rows=[dict(setup_id=k,trace=[{}],ido=t) for k,t in [(1,90),(1,91),(1,92),(2,89),(2,90),(2,91)]]
        self.assertEqual(rc9.setup(rows)["choice"],"repeat")
        for r in rows[3:]:
            r["ido"]-=2
        self.assertEqual(rc9.setup(rows)["choice"],"current")

    def test_history(self):
        rows=[dict(szakasz_id=n,datum="day",ido=t) for n,t in [(3,95),(3,97),(1,99)]]
        self.assertEqual([x["pace"] for x in rc9.history(rows)],[99,96])

    def test_clean_sector(self):
        def lap(n,scale):
            return dict(kor=n,szakasz_id=1,ido=20*scale,trace=[dict(d=i,t=i*.02*scale,x=i,z=0,brk=0,thr=100,spd=180/scale) for i in range(1000)])
        a,b=lap(1,1),lap(2,1.1)
        c=dict(apex=500)
        self.assertEqual(rc9.line_and_loss([a,b],[c],1000)["lap"],1)
        self.assertAlmostEqual(sum(c["lossParts"]),.52)
        self.assertLess(c["evidence"]["changes"][0],0)
        a["trace"][0]["excluded"]={"20":["yellow"]}
        c=dict(apex=500)
        rc9.line_and_loss([a,b],[c],1000)
        self.assertNotIn("lossParts",c)
