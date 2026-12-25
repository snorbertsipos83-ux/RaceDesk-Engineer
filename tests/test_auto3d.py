"""A hátsó szárny elvesztése a játék alkatrészjelzőiből, és a 3D-s autó fájljai."""
from pathlib import Path
import sys, unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc"))
import pitwall

F = next(c for c in vars(pitwall).values() if isinstance(c, type) and hasattr(c, "szarny_figyel"))


def w(*jel, aero=0):
    return dict(suspension=[0] * 4, body=dict(aero=aero, detachableParts=list(jel) + [False] * 12))


EP, NINCS = (True, True, True, True, False, True), (True, True, True, True, False, False)


class Szarny(unittest.TestCase):
    def setUp(self):
        self.f = type("X", (), dict(serules_menet=("monza", 10), szarny_figyel=F.szarny_figyel))()

    def lep(self, jel, levalt, auto="McLaren"):
        return self.f.szarny_figyel(w(*jel), dict(carName=auto, damage=dict(detached=levalt)))["szarnyLetort"]

    def test_letores_es_javitas(self):
        self.assertFalse(self.lep(EP, False))
        self.assertTrue(self.lep(NINCS, True))
        self.assertTrue(self.lep(NINCS, True))
        self.assertFalse(self.lep(EP, False))          # a boxban visszakerült

    def test_alapbol_hamis_jelzo(self):
        self.assertFalse(self.lep(NINCS, False, "Hypercar"))
        self.assertFalse(self.lep(NINCS, True, "Hypercar"))   # más esett le, ezt nem állítjuk

    def test_uj_menet_es_uj_auto(self):
        self.lep(EP, False)
        self.assertFalse(self.lep(NINCS, True, "Másik"))
        self.lep(EP, False)
        self.f.serules_menet = ("monza", 5)
        self.assertFalse(self.lep(NINCS, True))

    def test_hianyos_adat(self):
        for x in (None, {}, dict(body=None), dict(body=dict(detachableParts=[True]))):
            self.assertEqual(self.f.szarny_figyel(x, {}), x)


class Fajlok(unittest.TestCase):
    def test_sajat_modell(self):
        web, oldal = ROOT / "pc/web", (ROOT / "pc/web/index.html").read_text("utf8")
        self.assertIn("Auto3D", (web / "auto3d.js").read_text("utf8")[:400])
        self.assertEqual((web / "auto_racs.png").read_bytes()[:4], b"\x89PNG")
        self.assertFalse(list(web.glob("*bmw*")))          # idegen modell nem maradhat a csomagban
        for szo in ("Ddiaz", "auto_bmw", "BMW-modell"):
            self.assertNotIn(szo, oldal)

    def test_zonahatarok_egyeznek(self):
        src = (ROOT / "tools/auto3d/auto3d.src.js").read_text("utf8")
        self.assertIn("HATAR={elol:1.0,hatul:-.98,sarok:.56,oldal:.62}", src)
        self.assertIn("DMG_POLY=[[[.56,1],[-.56,1]", (ROOT / "pc/web/index.html").read_text("utf8"))


if __name__ == "__main__":
    unittest.main()
