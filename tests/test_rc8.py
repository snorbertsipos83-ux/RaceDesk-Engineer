import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import lmu_line as line


class LineTests(unittest.TestCase):
    def setUp(self):
        self.points=[(i,0,i,1,0,6,5,-2) for i in range(0,1000,5)]
        self.road=dict(length=1000,current=[[i,-1,i,100,0,10,i/20] for i in range(1,995,5)],
                       ref=[[i,-2,i] for i in range(1,995,5)],
                       corners=[dict(apex=505,phases=[dict(lap={"speed":100},ref={"speed":100})])])

    def test_alignment(self):
        self.assertTrue(line.matches(self.points,self.road))
        geometry=line.compare(self.points,self.road)
        self.assertEqual(geometry[0],[0,-2,0,-6,0,5,0])
        self.assertEqual(self.road["current"][0][7:],[1,11])
        self.assertEqual(self.road["corners"][0]["phases"][0]["toAI"],[1,0])

    def test_single_lap(self):
        self.road["ref"]=[p[:] for p in self.road["current"]]
        line.compare(self.points,self.road)
        self.assertNotIn("toAI",self.road["corners"][0]["phases"][0])
        self.assertEqual(self.road["current"][0][7],1)

    def test_mismatch(self):
        self.assertFalse(line.matches(self.points,dict(self.road,length=800)))
        for p in self.road["current"]:
            p[2]+=100
        self.assertFalse(line.matches(self.points,self.road))
        self.assertIsNone(line.interpolate(self.points[:10]+self.points[20:],80))

    def test_pit_branch_excluded(self):
        raw=b"definepath=FASTEST\nwp_pos=(1,2,3)\nwp_branchID=(1)\n"
        self.assertEqual(line.parse(raw),[])
        with self.assertRaises(ValueError):
            line.parse(b"unrecognised")
