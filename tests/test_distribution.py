import sys,unittest,tempfile,os
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"pc"),str(ROOT/"telepito")]
import pitwall,korhang,hang,boxfal,app_csomag

class Distribution(unittest.TestCase):
    def test_no_external_pack(self):
        self.assertFalse(any(p.name.lower()=="lovely-lmu.json" for p in (ROOT/"pc/gyari").rglob("*")))
        with tempfile.TemporaryDirectory() as d:
            pitwall.gyari_adatok(d)
            f=Path(d)/"lovely-lmu.json"
            self.assertFalse(f.exists())
            f.write_text("custom")
            pitwall.gyari_adatok(d)
            self.assertEqual(f.read_text(),"custom")

    def test_profile(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,RACEDESK_ADAT=d):
            pitwall.gyari_adatok()
            knowledge=Path(d)/"tudasbazis.md"
            self.assertGreater(knowledge.stat().st_size,1000)
            self.assertGreaterEqual(len(list(Path(d).glob("*__gyari.json"))),5)
            knowledge.write_text("custom")
            pitwall.gyari_adatok()
            self.assertEqual(knowledge.read_text(),"custom")
            b=pitwall.beallitasok()
            self.assertFalse(b.get("anthropic_api_kulcs") or b.get("elevenlabs_api_kulcs"))
            with patch("pitwall.os.replace",side_effect=PermissionError()):
                self.assertFalse(pitwall.beallitas_ment(dict(b,nyelv="en")))
            self.assertEqual(pitwall.beallitasok()["nyelv"],"hu")

    def test_protect(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("app.py","gyari/hang/test.mp3","private/save.json","PitWall_adatok/test.json","web/index.html"):
                p=Path(d)/name
                p.parent.mkdir(exist_ok=True,parents=True)
                p.touch()
            self.assertEqual(set(app_csomag.app_fajlok(d)),{"app.py","gyari/hang/test.mp3","web/index.html"})
            (Path(d)/"web/beallitasok.json").touch()
            with self.assertRaises(ValueError):
                app_csomag.app_fajlok(d)

    def test_pack(self):
        with tempfile.TemporaryDirectory() as d,patch("hang.urllib.request.urlopen") as url:
            h=hang.Hang(dict(elevenlabs_api_kulcs="fake",ket_hang=False),d)
            self.assertGreaterEqual(len(h.gyari),47)
            self.assertTrue(h.hang_id())
            url.return_value.__enter__.return_value.read.return_value=Path(next(iter(h.gyari.values()))).read_bytes()
            for i in range(2):
                pack=pitwall.lap_pack(h,"hu")
                self.assertEqual(len(pack["missing"]),120 if i==0 else 0)
                h.elore([(w,"hu") for w in korhang.inventory()])
                h.q.join()
                self.assertEqual(url.call_count,120)
            h.beall["radio_offline"]=True
            for value in ("1:52.143","1:51.561","1:50.141"):
                words=korhang.compose(value,"pb")
                self.assertTrue(words)
                self.assertTrue(all(h.fajl(w,"hu") for w,_ in words))
            self.assertEqual(url.call_count,120)
            h.beall["radio_offline"]=False
            url.return_value.__enter__.return_value.read.return_value=b"x"*800
            self.assertIsNone(h.fajl("invalid-test","hu"))
            self.assertIn("MP3",h.hiba)

    def test_comparison(self):
        rows=[dict(szakasz_id=1,setup_id=i//3+1,ido=99+i,trace=[dict(t=j/10,tcOn=j<5,absOn=False) for j in range(31)]) for i in range(6)]
        a=boxfal.setup_trial(rows)
        self.assertEqual(a["medians"],[100,103])
        self.assertEqual(a["controls"]["tcOn"],[.5,.5])
        rows[0]["trace"][0].pop("tcOn")
        self.assertNotIn("tcOn",boxfal.setup_trial(rows)["controls"])
