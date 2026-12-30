import ctypes
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import lmu_nativ as lm


class NativeTest(unittest.TestCase):
    def test_native(self):
        raw = bytearray(lm.SIZE)
        info = type(lm.rF2Scoring().mScoringInfo)
        struct.pack_into("<i", raw, 1632 + info.mNumVehicles.offset, 1)
        struct.pack_into("<i", raw, 2192, 42)
        raw[128464:128467] = bytes([1, 0, 1])
        struct.pack_into("<i", raw, 128468, 42)
        struct.pack_into("<dd", raw, 128468+696, -2, 0.75)
        buf = ctypes.create_string_buffer(bytes(raw))
        result = lm.olvas(ctypes.addressof(buf))
        self.assertEqual(result["allas"].mVehicles[0].mID, 42)
        car = result["telemetria"].mVehicles[0]
        self.assertEqual(car.mID, 42)
        self.assertEqual(car.mBatteryChargeFraction, 0.75)
        self.assertIsNone(lm.mintak(bytes(raw[:-1])))
        raw[128464] = 105
        self.assertIsNone(lm.mintak(bytes(raw)))

    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            p = base / "UserData/player/CustomPluginVariables.JSON"
            p.parent.mkdir(parents=True)
            data = {lm.DLL: {" Enabled": 0, "UnsubscribedBuffersMask": 7}, "other": {}}
            old = json.dumps(data).encode()
            p.write_bytes(old)
            lm.konfiguracio(d)
            self.assertEqual(p.read_bytes(), old)
            (base / "Plugins").mkdir()
            (base / "Plugins" / lm.DLL).touch()
            lm.konfiguracio(d)
            data[lm.DLL] = {" Enabled": 1, "UnsubscribedBuffersMask": 4}
            self.assertEqual(json.loads(p.read_bytes()), data)
            self.assertEqual(lm.konfiguracio(d), "")
            self.assertEqual([x.read_bytes() for x in p.parent.glob("*.bak")], [old])
            p.write_bytes(b"{")
            lm.konfiguracio(d)
            self.assertEqual(p.read_bytes(), b"{")
