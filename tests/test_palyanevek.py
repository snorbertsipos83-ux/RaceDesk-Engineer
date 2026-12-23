import json, math, os, pathlib, re, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "pc"))
import palyak
import palyanevek as pn


def gyari(nev):
    ut = pathlib.Path(__file__).resolve().parents[1] / "pc" / "gyari" / "palyak" / f"{nev}__gyari.json"
    p = json.loads(ut.read_text(encoding="utf8"))["palya"]
    return p, p[-1][2] + 10


class T(unittest.TestCase):
    def test_adat(self):
        self.assertEqual(len(pn.adat()), 20)
        for k, v in pn.adat().items():
            re.compile(v["minta"])
            self.assertTrue(v["egyenesek"], k)

    def test_a_felhasznalo_korabban_mert_kanyarhelyei(self):
        """A korábban a saját körökből mért kanyarhelyek ugyanazt a nevet kapják, mint amit eddig."""
        for nev, fajl, vart in (
                ("Circuit de Spa-Francorchamps", "Circuit_de_Spa-Francorchamps",
                 {268: "La Source", 2403: "Les Combes", 2523: "Malmedy", 2939: "Rivage", 3160: "T9", 3714: "Pouhon", 6122: "Blanchimont", 6665: "Bus Stop"}),
                ("Autodromo Nazionale Monza", "Autodromo_Nazionale_Monza",
                 {961: "Rettifilo", 2138: "Roggia", 2525: "első Lesmo", 2868: "második Lesmo", 3932: "Ascari", 5164: "Parabolica"}),
                ("Watkins Glen International", "Watkins_Glen_International",
                 {360: "Ninety", 1945: "Inner Loop", 2340: "Outer Loop", 2780: "Laces", 3309: "Toe", 3985: "Heel", 4298: "T9", 5054: "T11"}),
                ("Daytona International Speedway Road Course", "Daytona_International_Speedway_Road_Course",
                 {928: "International Horseshoe", 1759: "West Horseshoe", 3954: "Bus Stop"})):
            p, L = gyari(fajl)
            h = pn.helyek(nev, p, L)
            for d, n in vart.items():
                self.assertEqual(pn.kanyar_nev(h, d, L), n, (nev, d))

    def test_egyenes(self):
        p, L = gyari("Circuit_de_Spa-Francorchamps")
        h = pn.helyek("Circuit de Spa-Francorchamps", p, L)
        self.assertEqual(pn.egyenes_nev(h, 1800, L), "Kemmel-egyenes")
        self.assertEqual(pn.egyenes_nev(h, 5, L), "célegyenes")
        self.assertIsNone(pn.egyenes_nev(h, 4000, L))

    def test_ismeretlen(self):
        p, L = gyari("Autodromo_Nazionale_Monza")
        self.assertIsNone(pn.helyek("Demo-ring", p, L))
        self.assertIsNone(pn.helyek("Autodromo Nazionale Monza", None, L))
        self.assertEqual(pn.helyek("Fuji Speedway", [[x + 9e5, z, d] for x, z, d in p], L)["corners"], [])

    def test_kezi_nev_az_elso(self):
        p, L = gyari("Autodromo_Nazionale_Monza")
        nev = "Autodromo Nazionale Monza"
        with tempfile.TemporaryDirectory() as m:
            k = palyak.KanyarNevek(m)
            k.adat = {nev: [{"d": 2525, "nev": "régi", "forras": "beepitett"}]}
            k.rajz_forras = lambda: (nev, p)
            k.kezi(nev, 961, "Első féktáv", L)
            self.assertEqual(k.nevek(nev, [961, 2525], [], L), {1: "Első féktáv", 2: "első Lesmo"})
            self.assertEqual(k.nevek("Más pálya", [961], [], L), {})


if __name__ == "__main__":
    unittest.main()
