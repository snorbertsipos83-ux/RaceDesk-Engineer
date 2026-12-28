"""A versenyigazgató és a versenymérnök külön hangja: előre elkészített darabokból, kulcs és internet nélkül."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import hang
import ket_hang
import mernok
import versenyiranyitas as vi


class KetHang(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = ket_hang.betolt()

    def r(self, szam="8", szoveg=None, **m):
        return self.c.reszek(m, szam, szoveg)

    def szovegek(self, *a, **k):
        return [t for _, t, _ in self.r(*a, **k)]

    def test_minden_fajl_megvan(self):
        self.assertEqual(set(self.c.hangok), {"igazgato", "mernok"})
        self.assertNotEqual(*self.c.hangok.values())
        for f in self.c.fajlok.values():
            self.assertTrue(f[:3] == b"ID3" or f[0] == 255)
        self.assertGreaterEqual(len(self.c.norm), 660)      # felvételek és az azonos értelmű, összevont mondatok

    def test_a_jatek_minden_ismert_szovege_osszerakhato(self):
        for k in vi.PONTOS:
            self.assertTrue(self.r(kind="rc", rc=k, hu=vi.mernok_mondat(k)[0]), k)

    def test_buntetes_darabokbol(self):
        vart = ["8-es autó.", "10 másodperces stop-and-go büntetés", "gyorshajtásért a boxutcában.",
                "Gyere vissza a boxutcába, és állj meg a boxhelyeden."]
        for rc in ("Example Driver received Stop/Go penalty, 10s, 0laps for Speeding In Pitlane.",
                   "10s stop/go penalty for pit lane speeding - stop in your pitbox to serve"):
            self.assertEqual(self.szovegek(kind="rc", rc=rc, hu=""), vart)

    def test_nem_mond_hibas_szamot(self):
        # nincs 7 másodperces felvétel és ismeretlen az ok: inkább élőben szóljon a teljes mondat
        self.assertEqual(self.r(kind="rc", rc="7 second time penalty for exceeding track limits", hu=""), [])
        self.assertEqual(self.r(kind="rc", rc="5 second time penalty for something new", hu=""), [])

    def test_letoltott_buntetes_nem_uj_buntetes(self):
        rc = "Example Driver served Drive Thru penalty, 10s, 0laps for Speeding In Pitlane."
        self.assertNotIn("Áthajtásos büntetés", self.szovegek(kind="rc", rc=rc, hu="Letöltötted a büntetést, rendben vagyunk."))

    def test_rajtszam(self):
        self.assertEqual([t for t, _ in self.c.rajtszam("721")], ["700", "21-es autó."])
        self.assertEqual(self.c.rajtszam("721")[0][1], 0)
        self.assertEqual([t for t, _ in self.c.rajtszam("007")], ["7-es autó."])
        self.assertEqual([t for t, _ in self.c.rajtszam("100")], ["100-as autó."])
        self.assertEqual(self.c.rajtszam("") + self.c.rajtszam("1234") + self.c.rajtszam("0"), [])
        for n in range(1, 1000):
            for t, _ in self.c.rajtszam(n):
                self.assertIn(("igazgato", t), self.c.fajlok, n)

    def test_mas_auto_szama(self):
        self.assertEqual(self.szovegek(kind="rc", rc="Car 51: Drive-through penalty for unsafe driving", hu="")[0], "51-es autó.")

    def test_hatranyok_darabokbol(self):
        t = "Előtted 3,4 másodperc (rajtszám 51), mögötted 2 kör (Example)."
        self.assertEqual(self.szovegek(kind="gaps", code="gaps", hu=t),
                         ["Előtted", "három", "egész", "négy", "másodperc.", "Mögötted", "két", "kör."])
        t = "Előtted –, mögötted 0,4 másodperc (Example)."
        self.assertEqual(self.szovegek(kind="gaps", code="gaps", hu=t), ["Mögötted", "négy", "tized."])
        t = "Előtted 75,0 másodperc (Example), mögötted –."
        self.assertEqual(self.szovegek(kind="gaps", code="gaps", hu=t), ["Előtted", "egy", "perc", "tizenöt", "másodperc."])
        self.assertTrue(all(s == "mernok" for s, _, _ in self.r(kind="gaps", code="gaps", hu=t)))

    def test_minden_lehetseges_hatrany(self):
        for n in range(0, 6000, 1):
            s = f"{n / 10:.1f}".replace(".", ",")
            self.assertTrue(self.r(kind="gaps", code="gaps", hu=f"Előtted {s} másodperc (X), mögötted –."), s)

    def test_egyeb_szamos_uzenetek(self):
        self.assertEqual(self.szovegek(kind="fuel", code="fuel_low", hu="Az üzemanyag még 5,2 körre elég."),
                         ["Az üzemanyag még", "öt", "egész", "két", "körre elég."])
        self.assertEqual(self.szovegek(kind="rc", code="time_left", hu="Még 5 perc van a futamból."), ["Még", "öt", "perc van a futamból."])
        self.assertEqual(self.szovegek(kind="dmg", code="tyre_wear", hu="A bal első gumi már csak 38 százalékos."),
                         ["A bal első gumi már csak", "harmincnyolc", "százalékos."])
        self.assertEqual(self.r(kind="rc", code="half_time", hu="Féltáv! Még 7,5 perc."), [])     # tört perc: élőben

    def test_szektorok_es_leintes(self):
        for i in (1, 2, 3):
            self.assertEqual(self.r(kind="flag", code="sector_yellow", sector=i, hu="")[0][0], "igazgato")
            self.assertTrue(self.r(kind="flag", code="sector_clear", sector=i, hu=""))
        r = self.r(kind="flag", code="chk", hu="Kockás zászló, leintés! Helyezés: P3.")
        self.assertEqual([x[0] for x in r], ["igazgato", "mernok"])

    def test_minden_allando_mernokmondat(self):
        for k, v in mernok.SZOVEG["hu"].items():
            if v and "{" not in v and k not in ("radio_sys", "lang_name", "pilot_nokey", "pilot_err"):
                self.assertTrue(self.r(kind="info", code=k, hu=v), k)

    def test_uj_mondatok(self):
        for m, v in ((dict(kind="dmg", code="dmg", hu="Kontakt! Sérülés: bal elöl."), ["Kontakt! Sérülés: bal elöl."]),
                     (dict(kind="dmg", code="dmg", hu="Kontakt! Sérülés: elöl, bal elöl."), ["Kontakt! Több helyen is megsérült az autó."]),
                     (dict(kind="flag", code="stopped_ahead", hu="Álló autó előtted, kb. 200 méterre! (X)"), ["Álló autó előtted, vigyázz!"]),
                     (dict(kind="rival", code="", hu="Az előtted lévő 51-es kiállt a boxba."), ["Az előtted lévő autó kiállt a boxba."]),
                     (dict(kind="rival", code="", hu="A 7-es kijött a boxból, kb. 3,2 másodperccel mögötted."), ["Rajtszám", "hét", "kijött a boxból, mögötted."]),
                     (dict(kind="rc", code="half_time", hu="Féltáv! Még 7 és fél perc. Az első 12 másodperccel van előtted."),
                      ["Féltáv!", "Még", "hét", "és fél perc.", "Az első helyezett előnye", "tizenkét", "másodperc."]),
                     (dict(kind="info", code="warmup", hu="Még hidegek a gumik."), ["Még hidegek a gumik."])):
            r = self.r(**m)
            self.assertEqual([t for _, t, _ in r], v)
            self.assertTrue(all(s == "mernok" for s, _, _ in r))

    def test_hivatalos_mondat_az_igazgato_hangjan(self):
        for t in ("Érvénytelen kör.", "Nincs büntetés.", "Sárga zászló! Lassíts, ne előzz!", "Ez a kör érvénytelen."):
            for kind in ("rc", "flag"):
                self.assertEqual([(s, x) for s, x, _ in self.r(kind=kind, hu=t)], [("igazgato", t)])
        self.assertEqual(self.szovegek(kind="flag", code="sector_yellow_here", sector=2, hu=""), ["Sárga a te szektorodban, a 2. szektorban! Ne előzz!"])

    def test_szabad_szoveg_elo_marad(self):
        self.assertEqual(self.r(kind="engineer", code="", hu="A mögötted lévő autó gyorsabb a második szektorban."), [])


class HangValasztas(unittest.TestCase):
    def hang(self, **b):
        return hang.Hang(b, tempfile.mkdtemp())

    def test_kulcs_nelkul_is_szol(self):
        h = self.hang()
        self.assertTrue(h.aktiv() and h.hang_id() == h.csomag.hangok["mernok"])
        self.assertIsNone(h.fajl("Olyan mondat, amihez nincs felvétel.", "hu", varj=.01))

    def test_a_gyorsitotarba_kerul(self):
        h = self.hang()
        ut = h._kulcs_fajl("Autó balról!", "hu", h.hang_id())
        self.assertEqual(Path(ut).read_bytes(), h.csomag.fajlok[("mernok", "Autó balról!")])

    def test_kikapcsolhato(self):
        h = self.hang(ket_hang=False)
        self.assertFalse(h.ket_hang() or h.aktiv())

    def test_torolt_hang_helyett_a_csomag_mernoke(self):
        h = self.hang(elevenlabs_api_kulcs="x", elevenlabs_hang="regi")
        self.assertEqual(h.hang_id(), "regi")
        h.hangok = [{"id": "masik", "name": "M"}, {"id": h.csomag.hangok["mernok"], "name": "Versenymérnök"}]
        h.halott.add("regi")
        self.assertEqual(h.hang_id(), h.csomag.hangok["mernok"])
        h.hangok = [{"id": "masik", "name": "M"}]
        self.assertEqual(h.hang_id(), "masik")       # akinek nincs meg ez a hang, annál a sajátja generál

    def test_regi_beallitott_hang_nem_lesz_harmadik(self):
        """A 4.0.17-ben beállított, azóta törölt hangok helyett az új csomag hangja szól, hanglista nélkül is."""
        h = self.hang(elevenlabs_api_kulcs="x", elevenlabs_hang="mQaconZLT409sWICDfCF", elevenlabs_hang_igazgato="ksVQQfTFzAeU9NdPYEiJ")
        c = h.csomag.hangok
        self.assertFalse(set(c.values()) & hang.REGI_HANGOK)
        self.assertEqual((h.hang_id(), h.hang_id("igazgato")), (c["mernok"], c["igazgato"]))
        h.hangok = [{"id": x, "name": x} for x in c.values()]
        self.assertEqual((h.hang_id(), h.hang_id("igazgato")), (c["mernok"], c["igazgato"]))

    def test_kulon_igazgato_hang(self):
        h = self.hang(elevenlabs_api_kulcs="x", elevenlabs_hang="m", elevenlabs_hang_igazgato="i")
        h.hangok = [{"id": x, "name": x} for x in ("m", "i", h.csomag.hangok["igazgato"])]
        self.assertEqual((h.hang_id(), h.hang_id("igazgato")), ("m", "i"))
        h.beall["elevenlabs_hang_igazgato"] = ""
        self.assertEqual(h.hang_id("igazgato"), h.csomag.hangok["igazgato"])
        h.hangok = [{"id": "m", "name": "m"}]
        self.assertEqual(h.hang_id("igazgato"), "m")

    def test_elo_hang_kikapcsolva_nincs_keres(self):
        with patch("hang.urllib.request.urlopen") as url:
            h = self.hang(elevenlabs_api_kulcs="x", elevenlabs_hang="m", elo_hang=False)
            self.assertIsNone(h.fajl("Ehhez nincs felvétel.", "hu", varj=.05))
            self.assertEqual(h.clips(None, "Ehhez sincs felvétel.", "hu", "m", .05), [])
            self.assertTrue(h.aktiv() and h.csomag.reszek({"kind": "spot", "code": "sp_left", "hu": "Autó balról!"}))
            url.assert_not_called()

    def test_ki_beszel(self):
        c = self.hang().csomag
        for m, sz in (({"kind": "rc", "rc": "7 second time penalty for exceeding track limits"}, "igazgato"),
                      ({"kind": "rc", "rc": "Some brand new message"}, "igazgato"), ({"kind": "rc", "rc": "Low fuel"}, "mernok"),
                      ({"kind": "flag", "code": "sector_yellow"}, "igazgato"), ({"kind": "engineer", "code": ""}, "mernok")):
            self.assertEqual(c.szerep(m), sz, m)
        d = c.darabok({"kind": "rc", "rc": "7 second time penalty for exceeding track limits", "hu": ""}, "8")
        self.assertEqual([(t, bool(a)) for _, t, _, a in d],
                         [("8-es autó.", True), ("7 másodperces időbüntetés", False), ("pályaelhagyásért.", True)])


if __name__ == "__main__":
    unittest.main()
