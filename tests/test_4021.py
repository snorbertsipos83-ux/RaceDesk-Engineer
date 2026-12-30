"""Race numbers, missing data and comparable setup samples."""
import re
import sys
import unittest
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from archivum import Archivum
import ket_hang
import pitwall
import tervezo


class RaceNumbers(unittest.TestCase):
    def setUp(self):
        self.fd = pitwall.Feldolgozo.__new__(pitwall.Feldolgozo)
        self.fd.beall = {"jatek": "lmu"}
        self.car = SimpleNamespace(mID=6, mDriverName=b"Driver", mIsPlayer=True)
        self.paint = re.search(r"#(\d+)", "McLaren #8")

    def test_mclaren_radio(self):
        clips = {("igazgato", f"{i}-es autó."): bytes([i]) for i in (8,15,16)}
        pack = ket_hang.Csomag(clips, {}, [])
        msg = dict(kind="rc", rc="10s stop/go penalty for pit lane speeding - stop in your pitbox to serve")
        for i in (15, 16, 8):
            self.fd.allas_rest = pitwall.allas_feldolgoz([
                dict(driverName="Driver", slotID=6, carNumber=f"#{i}", player=True)])
            num = self.fd.verseny_szam(self.car, self.paint)
            self.assertEqual(num, str(i))
            self.assertEqual(pack.darabok(msg, num)[0][3], bytes([i]))

    def test_delayed_number_in_archive(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Archivum(root)
            with closing(archive.db):
                args = ("Spa", "VERSENY", "McLaren")
                sid = archive.szakasz(*args)
                self.assertEqual(archive.szakasz(*args, rajtszam="15"), sid)
                self.assertEqual(archive.db.execute("SELECT rajtszam FROM szakaszok WHERE id=?", (sid,)).fetchone()[0], "15")

    def test_live_only(self):
        self.fd.beall["sajat_rajtszam"] = "8"
        self.fd.grid_generation = 1
        self.fd.allas_rest = {}
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "")
        self.fd.allas_rest = dict(pitwall.allas_feldolgoz([dict(isPlayer=True, vehicleNumber=16)]), generation=1)
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "16")
        self.fd.grid_generation += 1
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "")

    def test_stale_standings(self):
        self.fd.allas_rest = dict(pitwall.allas_feldolgoz([dict(player=True, carNumber=8)]), received=-100)
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "")

    def test_name_and_slot(self):
        self.fd.allas_rest = pitwall.allas_feldolgoz([
            dict(driverName="Driver", slotID=6, carNumber=15),
            dict(driverName="Driver", slotID=7, carNumber=8)])
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "15")

    def test_no_unverified_paint(self):
        for grid in ([], [dict(driverName="Driver", carNumber=397)],
                     [dict(driverName="Other", slotID=6, carNumber=8)]):
            self.fd.allas_rest = pitwall.allas_feldolgoz(grid)
            self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "")
        self.fd.demo = True
        self.assertEqual(self.fd.verseny_szam(self.car, self.paint), "8")


class Strategy(unittest.TestCase):
    def test_capacity(self):
        me = dict(fuel=15, fuelPerLap=4, ve=1)
        st = dict(session=dict(name="VERSENY", maxLaps=30), trackLen=5000, me=me)
        for cap, stops in [(None,None),(70,2),(100,1)]:
            me["fuelCap"] = cap
            plan = tervezo.boxterv(st, dict(laps=5), 100, .02)
            self.assertEqual(plan.get("stops"), stops)
            self.assertEqual(bool(plan.get("unknown")), cap is None)

    def test_no_save_until_energy_measured(self):
        me = dict(fuel=20, fuelPerLap=2, fuelCap=70, ve=.2)
        st = dict(session=dict(name="VERSENY", maxLaps=10), trackLen=5000, me=me)
        self.assertIsNone(tervezo.boxterv(st, {}, 100, None).get("savePct"))
        self.assertGreater(tervezo.boxterv(st, {}, 100, .01)["savePct"], 0)

    def test_setup_conditions(self):
        laps = [dict(ido_s=100, gumi_hok_BE_JE_BH_JH=[[80,85,80]], compound=["S"],
                     setupTrack=30, nyomas=[p]) for p in (161,163,162)]
        self.assertEqual(tervezo.beallitas(laps,None)["pressureKPa"],162)
        for change in (dict(setupTrack=35),dict(compound=["M"]),dict(wetSetup=True),
                       dict(nyomas=[171]),dict(setupKey="other")):
            self.assertIsNone(tervezo.beallitas(laps[:2]+[dict(laps[2],**change)],None))
