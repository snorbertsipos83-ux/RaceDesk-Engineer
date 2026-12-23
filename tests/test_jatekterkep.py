import math, pathlib, sys, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "pc"))
import jatekterkep as jt
import pitwall

R = 800.0
L = 2 * math.pi * R


def kor(fok0=90, irany=1, box=True, r=R):
    """Kör alakú pálya: a pontsor nem a célvonalnál (0 fok) kezdődik."""
    n = int(2 * math.pi * r // 5)
    p = [dict(type=0, x=r * math.cos(a), y=0.0, z=r * math.sin(a))
         for a in (math.radians(fok0) + irany * 2 * math.pi * i / n for i in range(n))]
    if box:
        p += [dict(type=1, x=780.0, y=0.0, z=-200.0 + 5 * i) for i in range(80)]
    return p + [dict(type=17, x=1.0, y=0.0, z=2.0)] * 2


def auto(d):
    a = d / R
    return [R * math.cos(a), R * math.sin(a), d]


class T(unittest.TestCase):
    def test_igazitas(self):
        t = jt.Terkep(jt.elemez(kor(), L), L)
        self.assertEqual(len(t.adat["box"]), 41)
        self.assertTrue(t.igazit([auto(d) for d in range(0, 5000, 100)], True))
        self.assertTrue(t.biztos)
        self.assertLess(abs(t.eltolas - L / 4), 5)
        for x, z, d in t.palya:
            self.assertLess(math.dist((x, z), auto(d)[:2]), 6)
        self.assertEqual([p[2] for p in t.palya], sorted(p[2] for p in t.palya))
        self.assertLess(t.palya[0][2], 20)

    def test_mellekut_kimarad(self):
        a = jt.elemez(kor() + [dict(type=1, x=-300.0, y=0.0, z=5.0 * i) for i in range(30)], L)
        self.assertEqual(len(a["box"]), 41)
        self.assertTrue(all(p[0] == 780.0 for p in a["box"]))

    def test_egy_auto_is_eleg(self):
        t = jt.Terkep(jt.elemez(kor(), L), L)
        self.assertTrue(t.igazit([auto(1234)]))
        self.assertFalse(t.biztos)

    def test_rossz_palya_es_irany(self):
        for adat, pontok in ((kor(), [[x + 200, z, d] for x, z, d in map(auto, range(0, 5000, 100))]),
                             (kor(irany=-1), [auto(d) for d in range(0, 5000, 100)])):
            t = jt.Terkep(jt.elemez(adat, L), L)
            self.assertFalse(t.igazit(pontok, True))
            self.assertTrue(t.rossz)
            self.assertIsNone(t.palya)

    def test_hibas_valasz(self):
        for rossz in (None, [], {}, "x", [1] * 100, [dict(type=0, x=float("nan"), z=1)] * 100,
                      [dict(type=0, x="1", z=1)] * 100, kor()[:300]):
            self.assertIsNone(jt.elemez(rossz, L))
        self.assertIsNone(jt.elemez(kor(), L * 1.3))
        self.assertEqual(jt.elemez(kor(box=False), L)["box"], [])

    def test_valaszt(self):
        a, b, c = "a" * 40, "b" * 40, "c" * 40
        lista = [dict(id=a, name="6 Hours of Monza", shortName="Autodromo Nazionale Monza 1.33", length="5.793"),
                 dict(id=b, name="Monza Curva Grande Circuit", shortName="Autodromo Nazionale Monza 1.33", length="5.793"),
                 dict(id=c, name="Livery Showroom", shortName="Showroom 0.15", length="0.0 KM / 0.0 Miles"),
                 dict(id="../x", name="Autodromo Nazionale Monza", length="5.793")]
        self.assertEqual(jt.valaszt(lista, "Autodromo Nazionale Monza", 5783), a)
        self.assertEqual(jt.valaszt(lista, "Monza Curva Grande Circuit", 5783), b)
        self.assertIsNone(jt.valaszt(lista, "Autodromo Nazionale Monza", 3000))
        self.assertIsNone(jt.valaszt(None, "x", 1))

    def szal(self, valaszok):
        fd = pitwall.Feldolgozo({})
        fd.palya_most = ("Korpalya", round(L, 1))
        fd.terkep_pontok = ([auto(d) for d in range(0, 5000, 100)], True)
        kert = []
        def get(key, path, period, force=False):
            kert.append(path)
            return valaszok.get(path)
        pitwall.terkep_tick(fd, get)
        return fd, kert, get

    def test_szal(self):
        fd, kert, get = self.szal({"watch/trackmap": kor()})
        self.assertEqual(kert, ["watch/trackmap"])
        self.assertTrue(fd.jatek_terkep[1].palya)
        pitwall.terkep_tick(fd, get)
        self.assertEqual(len(kert), 1)               # pályánként egyszer
        fd.palya_most = ("Masik", 3000.0)
        pitwall.terkep_tick(fd, get)
        self.assertEqual(fd.jatek_terkep[0][0], "Korpalya")   # más pályához nem fogadja el

    def test_tartalek(self):
        az = "d" * 40
        fd, kert, _ = self.szal({"race/track": [dict(id=az, name="Korpalya", length=str(L / 1000))],
                                 f"race/track/{az}/trackmap": kor()})
        self.assertTrue(fd.jatek_terkep[1].palya)


if __name__ == "__main__":
    unittest.main()
