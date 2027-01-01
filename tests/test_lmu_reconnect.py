import ctypes
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import pitwall as p


class Reconnect(unittest.TestCase):
    def setUp(self):
        self.mem = m = p.MegosztottMemoria.__new__(p.MegosztottMemoria)
        m.nezetek = {}
        m.Open = lambda access, inherit, name: self.buffers.get(name)
        m.Map = lambda buf, *args: ctypes.addressof(buf)
        m.Close = lambda handle: None
        self.closed = []
        m.Unmap = self.closed.append
        self.load(b"Monza")

    def load(self, track):
        self.buffers = {name: ctypes.create_string_buffer(p.VB + ctypes.sizeof(t))
                        for name, t in p.PUFFEREK.values()}
        buf = self.buffers[p.PUFFEREK["allas"][0]]
        self.header = p.rF2MappedBufferVersionBlock.from_buffer(buf)
        p.rF2Scoring.from_buffer(buf, p.VB).mScoringInfo.mTrackName = track

    def tick(self, now, version):
        self.header.mVersionUpdateBegin = self.header.mVersionUpdateEnd = version
        with patch.object(p.time, "monotonic", return_value=now):
            return self.mem.csatlakozas()

    def test_stale_then_new_game(self):
        self.assertFalse(self.tick(0, 40))
        self.assertTrue(self.tick(1, 41))
        self.assertEqual(self.mem.olvas("allas").mScoringInfo.mTrackName, b"Monza")
        self.mem.lmu_cim = 123
        self.assertFalse(self.tick(9, 41))
        self.assertEqual(len(self.closed), 3)
        self.assertFalse(self.tick(10, 41))
        self.assertFalse(self.tick(18, 41))
        self.load(b"Le Mans")
        self.assertFalse(self.tick(19, 1))
        self.assertTrue(self.tick(20, 2))
        self.assertEqual(self.mem.olvas("allas").mScoringInfo.mTrackName, b"Le Mans")

    def test_paused_clock_with_active_writer(self):
        self.assertFalse(self.tick(0, 4294967295))
        self.assertTrue(self.tick(1, 0))
        for t in range(2, 20):
            self.assertTrue(self.tick(t, t))
        self.assertFalse(self.closed)
