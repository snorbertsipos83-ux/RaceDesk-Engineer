"""4.0.18: a teljes körű vizsgálat bizonyított hibáinak regressziós tesztjei."""
import gzip, json, math, os, random, shutil, sqlite3, sys, tempfile, time, unittest
from unittest.mock import Mock, patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pc"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "telepito"))
import archivum, erzes, hang, ket_hang, kiejtes, mernok, pitwall, strategia, tervezo
with patch.dict(sys.modules, {"_fuggosegek": Mock()}):
    import inditas


def futam(elso, en, ido, uza, fogy=3.0, L=5000):
    st = {"session": {"name": "VERSENY", "timeLeft": ido}, "trackLen": L, "me": {"fuel": uza, "fuelPerLap": fogy, "fuelCap": 100},
          "cars": [dict(elso, pos=1, id=1), dict(en, pos=5, id=2, me=True)]}
    return tervezo.boxterv(st, st["cars"][1], en["last"], None)


class Regresszio4018(unittest.TestCase):
    def setUp(self):
        self.m = m = mernok.Mernok.__new__(mernok.Mernok)
        m.beall, m.utoljara, m.mond = {"nyelv": "hu"}, {}, Mock()

    def kodok(self):
        return [getattr(x.args[0], "code", None) for x in self.m.mond.call_args_list]

    def test_idore_meno_futam_korszama_az_elso_autotol_fugg(self):
        r = random.Random(4)
        for _ in range(3000):
            tL, tE, ido = r.uniform(95, 120), r.uniform(105, 125), r.uniform(200, 4000)
            fL, fE = r.random(), r.random()
            tE = max(tE, tL * .9)
            if not .6 * tE < tL < 1.15 * tE:
                continue
            veg = (math.ceil(ido / tL + fL) - fL) * tL              # az első autó első áthaladása az idő lejárta után
            vart = max(1, math.ceil(max(veg, ido) / tE + fE - 1e-9))
            b = futam({"last": tL, "lapDist": fL * 5000}, {"last": tE, "lapDist": fE * 5000, "laps": 3}, ido, 400)
            self.assertEqual(b["finish"], 4 + vart - 1)

    def test_ha_te_vezetsz_a_regi_szamitas_marad(self):
        st = {"session": {"name": "VERSENY", "timeLeft": 1000}, "trackLen": 5000, "me": {"fuel": 400, "fuelPerLap": 3},
              "cars": [{"id": 2, "me": True, "pos": 1, "last": 110, "lapDist": 2500, "laps": 0}]}
        self.assertEqual(tervezo.boxterv(st, st["cars"][0], 110, None)["finish"], math.ceil(1000 / 110 + .5))

    def fcy(self, ablak, kor, y):
        self.m.strat = {"kiallas": 1, "ablak": ablak}
        self.m._strat_fcy({}, {"laps": kor - 1, "lapsBehind": 0}, y)

    def test_fcy_csak_ablakban_es_nyitott_boxnal_hiv(self):
        self.fcy([10, 14], 8, 4)
        self.assertEqual(self.kodok(), ["strat_fcy_info"])
        self.m.mond.reset_mock(); self.m._fcy_mondva = None
        self.fcy([10, 14], 11, 2)
        self.assertEqual(self.kodok(), [])
        for _ in range(5):
            self.fcy([10, 14], 11, 4)
        self.assertEqual(self.kodok(), ["strat_fcy_box"])

    def test_serulten_is_szol_a_boxablak(self):
        self.m._veszely = {"hold": True, "critical": False}
        self.assertFalse(self.m._tiltott("flag", "strat_last"))
        self.assertTrue(self.m._tiltott("strat", "strat_save"))
        self.m._veszely["critical"] = True
        self.assertTrue(self.m._tiltott("flag", "strat_last"))

    def test_boxveszteseg_nem_tanul_sarga_alatt(self):
        k = [dict(ido=100, box=False)] * 4 + [dict(ido=130, box=True, allas=0), dict(ido=125, box=True, allas=0, zavart=True)]
        self.assertIsNone(strategia.boxveszteseg(k))
        k[-1] = dict(k[-1], zavart=False)
        self.assertEqual(strategia.boxveszteseg(k), 55)

    def test_tagadas_nem_panasz(self):
        for s in ("már nem csúszik a hátulja", "nincs alulkormányzottság", "megszűnt a túlkormányzottság"):
            self.assertIsNone(erzes.felismer(s), s)
        for s, j in (("nem fordul be a kanyarba", "alulkormanyzott"), ("nem akar fordulni", "alulkormanyzott"), ("csúszik a hátulja a kijáraton", "tulkormanyzott"), ("the car won't turn", "alulkormanyzott"),
                     ("nem jó, kijön a hátulja", "tulkormanyzott")):
            self.assertEqual((erzes.felismer(s) or {}).get("jelleg"), j, s)

    def test_szamok(self):
        self.assertEqual([mernok.fmt_kor(x) for x in (59.9999, 119.9996, 110.141, 45.5)], ["1:00.000", "2:00.000", "1:50.141", "45.500"])
        self.assertEqual([kiejtes.sorszam(x) for x in (99, 100, 101, 113, 120, 200, 201)],
                         ["kilencvenkilencedik", "századik", "százegyedik", "száztizenharmadik", "százhuszadik", "kétszázadik", "kétszázegyedik"])

    def test_edzes_vegen_nem_futam(self):
        c = ket_hang.betolt()
        t = mernok.Mernok._szakasz_vege({"session": {"name": "IDŐMÉRŐ"}}, {})[0]
        self.assertEqual([x[1] for x in c.reszek({"kind": "rc", "code": "lmu_flag_end", "hu": t})], ["Kockás zászló."])
        self.assertEqual([x[1] for x in c.reszek({"kind": "rc", "code": "lmu_flag_end", "hu": "Kockás zászló."})], ["Kockás zászló, vége a futamnak."])


class Adatbiztonsag4018(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)

    def irj(self, nev, adat):
        ut = os.path.join(self.t, nev)
        os.makedirs(os.path.dirname(ut), exist_ok=True)
        with open(ut, "wb") as f:
            f.write(adat)
        return ut

    def olvas(self, nev):
        with open(os.path.join(self.t, nev), "rb") as f:
            return f.read()

    def test_serult_beallitas_nem_viszi_el_a_kulcsot(self):
        ut = self.irj("beallitasok.json", b'\xef\xbb\xbf{"anthropic_api_kulcs":"TESZT","frissites_hz":0}')
        with patch("pitwall.adatmappa", return_value=self.t):
            b = pitwall.beallitasok()
            self.assertEqual((b["anthropic_api_kulcs"], b["frissites_hz"]), ("TESZT", 10))
            for rossz in (b'{"anthropic_api_kul', b"[1]", b""):
                self.irj("beallitasok.json", rossz)
                self.assertEqual(pitwall.beallitasok()["anthropic_api_kulcs"], "TESZT", rossz)
                for name in ("beallitasok.json","beallitasok.json.bak"):
                    saved=json.loads(self.olvas(name))["anthropic_api_kulcs"]
                    self.assertTrue(saved.startswith("dpapi:"))
                    self.assertNotIn("TESZT",saved)
        self.assertTrue([f for f in os.listdir(self.t) if ".serult-" in f])

    def test_serult_archivum_felre_es_indul(self):
        self.irj("archivum/archivum.db", b"nem adatbazis" * 500)
        self.irj("archivum/nyom/1/1.json.gz", b"regi nyom")
        a = archivum.Archivum(self.t)
        self.assertTrue(a.serult)
        self.assertTrue(a.szakasz("Monza", "VERSENY", "BMW"))
        self.assertEqual(self.olvas(f"archivum/{a.serult}-nyom/1/1.json.gz"), b"regi nyom")
        a.db.close()

    def test_zarolt_archivum_kore_nem_vesz_el(self):
        a = archivum.Archivum(self.t)
        sid = a.szakasz("Monza", "VERSENY", "BMW")
        m = sqlite3.connect(os.path.join(self.t, "archivum", "archivum.db"), isolation_level=None)
        m.execute("BEGIN EXCLUSIVE")
        self.assertIsNone(a.kor({"kor": 1, "ido_s": 113.1}))
        m.execute("COMMIT"); m.close()
        a.kor({"kor": 2, "ido_s": 112.2})
        self.assertEqual([tuple(r) for r in a.db.execute("select kor,ido from korok where szakasz_id=? order by kor", (sid,))], [(1, 113.1), (2, 112.2)])
        a.db.close()

    def test_serult_kornyom_nem_all_meg(self):
        a = archivum.Archivum(self.t)
        jo = bytearray(gzip.compress(json.dumps([{"d": i, "t": i} for i in range(3000)]).encode()))
        jo[len(jo) // 2:len(jo) // 2 + 40] = b"\xff" * 40
        self.irj("archivum/nyom/1/1.json.gz", bytes(jo))
        self.assertIsNone(a.nyom_olvas(1, 1))
        a.db.close()

    def test_serult_mentett_hang_ujra_elkeszul(self):
        for adat in (b"", b"x" * 900):
            ut = self.irj("h.mp3", adat)
            self.assertFalse(hang.Hang._ep(ut) if hasattr(hang, "Hang") else True)
            self.assertFalse(os.path.exists(ut))

    def telepites(self):
        for f in ("a.py", "b.py"):
            self.irj("app/" + f, b"regi")
            self.irj("frissites_var/fajlok/" + f, b"uj")
        self.irj("frissites_var/fajlok/c.py", b"uj")

    def test_felbeirt_jelzofajl_utan_is_indul(self):
        self.telepites()
        self.irj("frissites_var/kesz.json", b'{"verzio": "4.0')
        self.assertIsNone(inditas.frissites_alkalmaz(self.t))
        self.assertEqual(self.olvas("app/a.py"), b"regi")
        self.assertFalse(os.path.exists(os.path.join(self.t, "frissites_var")))

    def test_csere_kozbeni_leallas_visszaall(self):
        self.telepites()
        self.irj("frissites_var/kesz.json", json.dumps({"verzio": "9", "fajlok": ["a.py", "c.py", "b.py"], "torol": []}).encode())
        eredeti, n = os.replace, []

        class Aramszunet(BaseException):
            pass

        def csere(a, b):
            n.append(b)
            if len(n) == 3:
                raise Aramszunet
            eredeti(a, b)
        with patch.object(inditas.os, "replace", csere), self.assertRaises(Aramszunet):
            inditas.frissites_alkalmaz(self.t)
        self.assertEqual(self.olvas("app/a.py"), b"uj")
        self.assertIsNone(inditas.frissites_alkalmaz(self.t))
        self.assertEqual((self.olvas("app/a.py"), self.olvas("app/b.py")), (b"regi", b"regi"))
        self.assertFalse(os.path.exists(os.path.join(self.t, "app", "c.py")))

    def test_ep_frissites_tovabbra_is_megy(self):
        self.telepites()
        self.irj("frissites_var/kesz.json", json.dumps({"verzio": "9", "fajlok": ["a.py", "b.py", "c.py"], "torol": []}).encode())
        self.assertEqual(inditas.frissites_alkalmaz(self.t), "9")
        self.assertEqual([self.olvas("app/" + f) for f in ("a.py", "b.py", "c.py")], [b"uj"] * 3)
        self.assertFalse(os.path.exists(os.path.join(self.t, "frissites_csere.json")))

    def test_idegen_weboldal_nem_parancsolhat(self):
        for o, vart in ((None, False), ("http://127.0.0.1:8765", False), ("https://gonosz.example", True), ("null", True)):
            h = Mock(server=Mock(server_port=8765),headers={k2: v for k2, v in (("Origin", o), ("Host", "127.0.0.1:8765")) if v})
            f = next(getattr(c, "_idegen_oldal") for c in vars(pitwall).values() if hasattr(c, "_idegen_oldal"))
            self.assertEqual(f(h), vart, o)

    def test_proba_beallitasok_kulcs_nelkul(self):
        import proba
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            with open(os.path.join(a, "beallitasok.json"), "w", encoding="utf-8") as f:
                json.dump({"nyelv": "hu", "radio_gomb": {"gomb": 3}, "spotter": False, "anthropic_api_kulcs": "TESZT",
                           "elevenlabs_api_kulcs": "TESZT", "port": 8765}, f)
            self.assertEqual(proba.snapshot(a, b), {"nyelv": "hu", "radio_gomb": {"gomb": 3}, "spotter": False})

    def test_regi_korok_tomoritve(self):
        minta = [{"d": i * 1.7, "t": i / 30, "spd": 200.5} for i in range(3000)]
        k = {"n": 3, "minta": list(minta)}
        self.assertEqual(pitwall.kor_minta(k), minta)
        pitwall.kor_tomorit(k)
        self.assertNotIn("minta", k)
        self.assertEqual(pitwall.kor_minta(k), minta)
        self.assertIsNone(pitwall.kor_minta({"n": 1}))

    def test_nincs_minusz_273(self):
        f = pitwall.Feldolgozo.__new__(pitwall.Feldolgozo)
        nev = next(n for n in vars(pitwall.Feldolgozo) if "fek" in n and "kelvin" not in n)
        for jatek, ertek, vart in (("iracing", 0, 0), ("lmu", 0, 0), ("lmu", 693.15, 420)):
            f.beall = {"jatek": jatek, "fek_kelvin": True}
            self.assertAlmostEqual(getattr(f, nev)(ertek, 20), vart, 2)


class EloProba1228(unittest.TestCase):
    """A 2026-12-28-i élő próba (Monza) mért helyzetei."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.m = m = mernok.Mernok(dict(nyelv="hu", jatek="lmu"), self.d)
        m.naplo = Mock()
        self.auto = dict(me=True, pos=3, cls="GT3", id=0)
        self.st = dict(me=dict(damage={}, lap=5), session=dict(name="SZABADEDZÉS"), trackLen=5780.6, cars=[self.auto])
        m._biztonsag(self.st, self.auto, 5)

    def tearDown(self):
        shutil.rmtree(self.d, True)

    def serul(self, rest, lapos):
        d = dict(impactAgo=.1, impactMag=7233.8, dent=[1, 1, 0, 0, 0, 1, 0, 1],
                 wheels=[dict(flat=i in lapos, detached=False) for i in range(4)])
        regi = dict(dent=[1, 1, 0, 0, 0, 0, 0, 1], wheels=[dict(flat=False, detached=False)] * 4)
        self.st["me"]["damage"] = d
        self.st["damageRest"] = rest
        self.m._serules(d, regi)
        self.m._biztonsag(self.st, self.auto, 5)
        return [x["code"] for x in self.m.uzenetek]

    def test_egy_defekt_boxba_hiv(self):
        kod = self.serul(dict(tires=[.974, .975, .964, 0], suspension=[0, 0, 0, .264], body=dict(aero=.194)), {3})
        self.assertIn("flat", kod)
        self.assertNotIn("critical", kod)
        self.assertFalse(self.m._veszely["critical"])
        self.assertTrue(self.m._veszely["hold"])

    def test_tobb_kerek_tovabbra_is_vegzetes(self):
        kod = self.serul(dict(tires=[0, .9, .9, 0], suspension=[.3, 0, 0, .3]), {0, 3})
        self.assertIn("critical", kod)

    def test_utkozes_utan_csend(self):
        m = self.m
        self.serul(dict(tires=[1] * 4, suspension=[0] * 4), set())
        elotte = len(m.uzenetek)
        for kod in ("sector_yellow_here", "sector_yellow", "sector_clear"):
            m.mond(m.T(kod, s=1), "flag")
        self.assertEqual(len(m.uzenetek), elotte)
        m.mond(m.T("sp_left"), "spot")
        self.assertEqual(m.uzenetek[-1]["code"], "sp_left")
        m._utkozes -= 11
        m.mond(m.T("sector_yellow_here", s=1), "flag")
        self.assertEqual(m.uzenetek[-1]["code"], "sector_yellow_here")

    def test_kovetkezmeny_nelkuli_palyaelhagyas_ritkan(self):
        import versenyiranyitas as v
        nfa = '<TrackLimits Driver="N" ID="1" Lap="1" WarningPoints="0" CurrentPoints="0" Resolution="7" et="350.2">No Further Action</TrackLimits>'
        fig = nfa.replace("No Further Action", "Warning")
        self.assertEqual(v.radio_kulcs(nfa, "a"), v.radio_kulcs(nfa.replace("350.2", "360.2"), "b"))
        self.assertGreaterEqual(v.radio_kulcs(nfa, "a")[1], 120)
        self.assertEqual(v.radio_kulcs(fig, "a"), ("rc:a", 5))

    def test_egy_autora_egy_figyelmeztetes(self):
        m = self.m
        m._slow_call(7, "slow_ahead", m=400, nev="X", hol="")
        cars = [dict(id=0, me=True, lapDist=1000.0, pos=3), dict(id=7, lapDist=1300.0, total=1300.0, name="X", pos=4)]
        st = dict(self.st, cars=cars, sectors=[1900, 3850], me=dict(self.st["me"], speed=200))
        m._slow_calls[7] = (time.monotonic(), "slow_ahead")
        elotte = [x["code"] for x in m.uzenetek]
        for i in range(6):
            with patch("mernok.time.time", return_value=1000 + i * .5):
                m._lassu_elottem(st, cars[0], (1, 1, 1), 5)
        self.assertEqual([x["code"] for x in m.uzenetek], elotte)

    def test_privat_idomero(self):
        m = self.m
        extra = dict(spot=dict(cars=[dict(id=5, x=2, z=0, spd=100)]))
        with patch("mernok.lmu_telemetria.lmu_mappa", return_value=None):
            self.assertFalse(m._privat_idomero(self.st, extra))           # szabadedzés: látszanak
            self.st["session"]["name"] = "IDŐMÉRŐ"
            self.assertTrue(m._privat_idomero(self.st, extra))
            self.st["me"]["damage"] = dict(impactAgo=.1, impactMag=500)
            self.assertFalse(m._privat_idomero(self.st, extra))           # valódi ütközés: mégis látszanak
            self.assertFalse(m._privat_idomero(self.st, dict(spot=None)))
        os.makedirs(os.path.join(self.d, "UserData", "player"))
        with open(os.path.join(self.d, "UserData", "player", "Settings.JSON"), "w") as f:
            f.write('{"PrivateQualifying": 0,}')
        m._privat = None
        self.st["me"]["damage"] = {}
        with patch("mernok.lmu_telemetria.lmu_mappa", return_value=self.d):
            self.assertFalse(m._privat_idomero(self.st, extra))
        self.st["session"]["name"] = "VERSENY"
        self.assertFalse(m._privat_idomero(self.st, extra))

    def test_tavoli_sarga_nem_beszel_ra_a_kozelire(self):
        m = self.m
        m.mond(m.T("yellow_car", m=50, mi="lassú", hol=""), "flag")
        m.mond(m.T("sector_yellow", s=1), "flag")
        self.assertEqual([x["code"] for x in m.uzenetek], ["yellow_car"])
        m.mond(m.T("sector_yellow_here", s=3), "flag")
        self.assertEqual(m.uzenetek[-1]["code"], "sector_yellow_here")


if __name__ == "__main__":
    unittest.main()
