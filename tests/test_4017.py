import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc"))
sys.path.insert(0, str(ROOT / "telepito"))
import archivum
import frissites
import mernok
import pitwall
with patch.dict(sys.modules, {"_fuggosegek": Mock()}):
    import inditas


class Regression4017(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"RACEDESK_PREVIEW": "", "RACEDESK_TELEPITES": ""})
        env.start()
        self.addCleanup(env.stop)
        self.m = mernok.Mernok.__new__(mernok.Mernok)
        self.m.beall, self.m.utoljara, self.m.mond = {"nyelv": "hu"}, {}, Mock()

    def test_partial_repair(self):
        fd = pitwall.Feldolgozo.__new__(pitwall.Feldolgozo)
        for pit, sus, aero in [(False,.32,.09),(True,.32,.09),(False,.32,.09),
                                (True,.32,0),(False,.32,0),(False,0,0)]:
            fd.serules_rest = dict(suspension=[sus,0,0,0],body=dict(aero=aero))
            data = fd.serules_friss({"damage":{"dent":[0]*8}}, [dict(me=True,inPit=pit)])
            self.assertEqual((data["suspension"][0],data["body"]["aero"]),(sus,aero))

    def test_different_vehicle(self):
        for t, vehicle, result in [(100,0,True),(102,7,True),(103,7,False)]:
            with patch("mernok.time.monotonic",return_value=t):
                self.assertEqual(self.m._slow_call(vehicle,"sp_slow"),result)

    def test_yellows(self):
        for t in (101,102,103,106,108,109,110):
            with patch("mernok.time.time",return_value=t):
                self.m._sarga({"cars":[]},{},[0,0,0] if t in (103,106) else [0,1,1],
                              2 if t==110 else 1,lambda i:i+1)
        self.assertEqual([x.args[0].code for x in self.m.mond.call_args_list],
                         ["multi_yellow","sector_yellow_most"])

    def test_full_trace_outside_first_page(self):
        a = archivum.Archivum(self.root)
        self.addCleanup(a.db.close)
        a.db.execute("insert into szakaszok(id,palya) values(1,'Monza')")
        a.db.executemany("insert into korok(szakasz_id,kor,ido,ervenyes,box) values(1,?,?,1,0)",
                         [(i,120-i) for i in range(1,16)])
        folder = self.root/"archivum"/"nyom"/"1"
        folder.mkdir()
        (folder/"15.json.gz").write_bytes(b"\x1f\x8b")
        import gzip
        with gzip.open(folder/"1.json.gz","wt") as f:
            json.dump([dict(t=119*i/30) for i in range(31)],f)
        self.assertEqual(a.legjobb_nyom("Monza")["kor"],1)
        self.assertEqual(len(a.szakasz_nyomai(1)),1)

    def test_invalid_manifest_cancels_stale_update(self):
        u = frissites.Frissito("4.0.16")
        u.app = str(self.root)
        u.terv, u.jegyzek = (["pitwall.py"],[]), {"verzio":"4.0.17"}
        with patch.object(frissites,"telepitett",return_value=True), patch.object(
                frissites,"_letolt",return_value=b'{"verzio":"4.0.17","forras":"local:"}'):
            with self.assertRaises(ValueError):
                u.ellenoriz()
        self.assertIsNone(u.terv)
        self.assertFalse(u.frissit(False))

    def test_launcher_failure_before_ready(self):
        (self.root/"app").mkdir()
        old = self.root/"app"/"pitwall.py"
        old.write_text("pass")
        var = self.root/"frissites_var"
        (var/"fajlok").mkdir(parents=True)
        (var/"fajlok"/"pitwall.py").write_text("raise RuntimeError('test')")
        (var/"kesz.json").write_text(json.dumps(dict(verzio="4.0.17",fajlok=["pitwall.py"])))
        cwd = os.getcwd()
        try:
            with patch.object(inditas,"telepites_mappa",return_value=str(self.root)), patch.object(
                    inditas,"adat_mappa",return_value=str(self.root)),patch.object(
                    inditas,"naplo_beallit"),patch.object(sys,"argv",["test"]),patch.object(sys,"path",sys.path.copy()):
                with self.assertRaises(RuntimeError):
                    inditas.main()
        finally:
            os.chdir(cwd)
        self.assertEqual(old.read_text(),"pass")

    def test_migration_log_only(self):
        source = self.root/"Downloads"/"RaceDesk-Engineer"/"RaceDesk_adatok"
        source.mkdir(parents=True)
        target = self.root/"profile"
        target.mkdir()
        (target/"naplo.txt").touch()
        with patch.object(os.path,"expanduser",return_value=str(self.root)):
            for v in ("first","second"):
                (source/"settings").write_text(v)
                inditas.regi_adatok_atvetele(target)
                self.assertEqual((target/"settings").read_text(),"first")
