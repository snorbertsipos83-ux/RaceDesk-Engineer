"""4.0.3: gyári adatok bemásolása és a részleges pályarajz OSM-illesztése. Offline."""
import json, math, os, random, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import muhold
import pitwall


class GyariAdatok(unittest.TestCase):
    def test_nem_irja_felul_a_sajatot(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "tudasbazis.md").write_text("sajat", encoding="utf-8")
            Path(d, "kanyarnevek.json").write_text('{"Sajat": []}', encoding="utf-8")
            pitwall.gyari_adatok(d); pitwall.gyari_adatok(d)
            self.assertEqual(Path(d, "tudasbazis.md").read_text(encoding="utf-8"), "sajat")
            k = json.loads(Path(d, "kanyarnevek.json").read_text(encoding="utf-8"))
            self.assertIn("Sajat", k); self.assertIn("Circuit de Spa-Francorchamps", k)
            self.assertTrue(Path(d, "Circuit_de_Spa-Francorchamps__gyari.json").exists())
            with mock.patch.object(pitwall, "adatmappa", return_value=d):
                r = pitwall.archiv_palyarajz("Circuit de Spa-Francorchamps")
            self.assertGreater(len(r["track"]), 500)

    def test_nincs_szemelyes_adat_a_gyari_rajzokban(self):
        for f in Path(pitwall.eroforras("gyari"), "palyak").glob("*__gyari.json"):
            self.assertEqual(set(json.loads(f.read_text(encoding="utf-8"))), {"palya", "szektorhatar"})


class ReszlegesIllesztes(unittest.TestCase):
    def test_fel_palyabol_is_jo(self):
        random.seed(3)
        R = [random.uniform(300, 900) for _ in range(14)]
        base = []
        for i in range(14):
            a1, a2 = i * 2 * math.pi / 14, (i + 1) * 2 * math.pi / 14
            p1 = (R[i] * math.cos(a1), R[i] * math.sin(a1)); p2 = (R[(i + 1) % 14] * math.cos(a2), R[(i + 1) % 14] * math.sin(a2))
            base += [[p1[0] + (p2[0] - p1[0]) * k / 30, p1[1] + (p2[1] - p1[1]) * k / 30] for k in range(30)]
        c, s = math.cos(2.1), math.sin(2.1)
        jat = [[c * (e - 500) + s * (n + 200), -s * (e - 500) + c * (n + 200)] for e, n in base]
        h, M = muhold.illesztes_reszleges(jat[:len(jat) // 2], muhold.utak_pontok([base]))
        self.assertLess(h, 10)
        hib = [math.hypot(*(a - b for a, b in zip(muhold.vissza(M, *p), q))) for p, q in zip(base, jat)]
        self.assertLess(sum(hib) / len(hib), 15)


if __name__ == "__main__":
    unittest.main()


class GyariHangok(unittest.TestCase):
    def test_szoveg_szerint_felismeri(self):
        import hang
        with tempfile.TemporaryDirectory() as d:
            for modell in ("eleven_flash_v2_5", "eleven_multilingual_v2"):
                h = hang.Hang({"elevenlabs_api_kulcs": "", "elevenlabs_hang": "bIHbv24MWmeRgasZH58o",
                               "elevenlabs_modell": modell}, d)
                ut = h._kulcs_fajl("Autó balról!", "hu", "bIHbv24MWmeRgasZH58o")
                self.assertTrue(os.path.getsize(ut) > 1000)
                masik = h._kulcs_fajl("Autó balról!", "hu", "masik-hang")
                self.assertFalse(os.path.exists(masik))       # más hanghoz nem keverjük
            self.assertGreaterEqual(len(h.gyari), 40)
