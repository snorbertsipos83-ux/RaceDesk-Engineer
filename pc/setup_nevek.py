"""A garázsbeállítás (LMU CarSetupOverview garageValues) kulcsai emberi nyelven, és a beállítás-azonosításhoz
nem használt, menet közben magától változó tételek (tankolás, becsült körszám, kiállások száma)."""
import re

KEREK = {"FL": "bal első", "FR": "jobb első", "RL": "bal hátsó", "RR": "jobb hátsó"}

KEREK_TETEL = {
    "CAMBER": "dőlésszög", "PRESSURE": "guminyomás", "RIDEHEIGHT": "hasmagasság", "SPRING": "rugó",
    "TENDERSPRING": "segédrugó", "TENDERSPRINGTRAVEL": "segédrugó-út", "PACKERS": "ütközőbetét",
    "SLOWBUMP": "lassú nyomó csillapítás", "SLOWREBOUND": "lassú húzó csillapítás", "FASTBUMP": "gyors nyomó csillapítás",
    "FASTREBOUND": "gyors húzó csillapítás", "BRAKEDISC": "féktárcsa", "BRAKEPAD": "fékbetét", "COMPOUND": "gumikeverék",
}

NEVEK = {
    "REAR_WING": "hátsó szárny", "FRONT_WING": "első szárny", "BRAKE_BALANCE": "fékerő-elosztás", "BRAKE_PRESSURE": "fékerő",
    "BRAKE_MIGRATION": "fékmigráció", "BRAKE_DUCTS": "első fékhűtés", "BRAKE_DUCTS_REAR": "hátsó fékhűtés",
    "TRACTIONCONTROLMAP": "TC", "TRACTIONCONTROLPOWERCUTMAP": "TC cut", "TRACTIONCONTROLSLIPANGLEMAP": "TC slip",
    "ANTILOCKBRAKESYSTEMMAP": "ABS", "ENGINE_MIXTURE": "motortérkép", "ENGINE_BRAKEMAP": "motorfék", "REGEN_LEVEL": "visszatöltés",
    "ELECTRIC_MOTOR_MAP": "villanymotor-térkép", "REV_LIMITER": "fordulatszám-határ", "FRONT_ANTISWAY": "első stabilizátor",
    "REAR_ANTISWAY": "hátsó stabilizátor", "DIFF_PRELOAD": "differenciálmű előfeszítés", "DIFF_POWER": "diff gyorsításkor",
    "DIFF_COAST": "diff lassításkor", "FRONT_DIFF_PRELOAD": "első diff előfeszítés", "FRONT_DIFF_POWER": "első diff gyorsításkor",
    "FRONT_DIFF_COAST": "első diff lassításkor", "FRONT_DIFF_PUMP": "első diff pumpa", "FRONT_TOEIN": "első összetartás",
    "REAR_TOEIN": "hátsó összetartás", "FRONT_TIRE_COMPOUND": "első gumikeverék", "REAR_TIRE_COMPOUND": "hátsó gumikeverék",
    "OIL_RADIATOR": "olajhűtő", "WATER_RADIATOR": "vízhűtő", "RATIO_SET": "áttételsor", "STEER_LOCK": "kormányelfordulás",
    "TORQUE_SPLIT": "nyomatékelosztás", "FRONT_3RD_SPRING": "első 3. rugó", "REAR_3RD_SPRING": "hátsó 3. rugó",
}

# menet közben magától változik (tankolás, becsült körszám) – nem beállítás-változtatás
VALTOZO = re.compile(r"^(FUEL_|VIRTUAL_ENERGY|NUM_PITSTOPS|GEAR_AUTO|ANTILOCK_BRAKES$|TRACTION_CONTROL$)")


def nev(kulcs):
    m = re.match(r"^([A-Z_]+?)-W_(FL|FR|RL|RR)$", kulcs)
    if m and m.group(1) in KEREK_TETEL:
        return f"{KEREK[m.group(2)]} {KEREK_TETEL[m.group(1)]}"
    return NEVEK.get(kulcs, kulcs.replace("_", " ").lower())


def azonosito_resz(setup):
    """A beállítás azon része, ami a beállítást azonosítja (a változó tételek és a körszám-becslések nélkül)."""
    ki = {}
    for k, v in (setup or {}).items():
        if VALTOZO.match(k):
            continue
        ki[k] = re.sub(r"\s*\([\d.,]+\s*laps?\)", "", str(v)).strip()
    return ki


def kulonbseg(a, b):
    """Mi változott a-ról b-re: [{"kulcs", "nev", "regi", "uj"}] – a négy keréken egyformán állított tétel egy sorba vonva."""
    a, b = azonosito_resz(a), azonosito_resz(b)
    ki, kesz = [], set()
    for k in sorted(set(a) | set(b)):
        if k in kesz or a.get(k) == b.get(k):
            continue
        m = re.match(r"^([A-Z_]+?)-W_(FL|FR|RL|RR)$", k)
        if m:
            tetel = m.group(1)
            parok = {kk: (a.get(f"{tetel}-W_{kk}"), b.get(f"{tetel}-W_{kk}")) for kk in KEREK}
            for tengely, kk2 in (("első", ("FL", "FR")), ("hátsó", ("RL", "RR"))):
                p1, p2 = parok[kk2[0]], parok[kk2[1]]
                if p1 == p2 and p1[0] != p1[1]:
                    ki.append({"kulcs": f"{tetel}-{tengely}", "nev": f"{tengely} {KEREK_TETEL.get(tetel, tetel.lower())}",
                               "nev_en": en_nev(f"{tetel}-{tengely}"), "regi": p1[0], "uj": p1[1]})
                    kesz |= {f"{tetel}-W_{x}" for x in kk2}
            if k in kesz:
                continue
        ki.append({"kulcs": k, "nev": nev(k), "nev_en": en_nev(k), "regi": a.get(k), "uj": b.get(k)})
        kesz.add(k)
    return ki


EN = {"TRACTIONCONTROLMAP": "TC", "TRACTIONCONTROLPOWERCUTMAP": "TC cut", "TRACTIONCONTROLSLIPANGLEMAP": "TC slip",
      "ANTILOCKBRAKESYSTEMMAP": "ABS", "ENGINE_MIXTURE": "engine map", "FRONT_ANTISWAY": "front anti-roll bar",
      "REAR_ANTISWAY": "rear anti-roll bar", "FRONT_TOEIN": "front toe", "REAR_TOEIN": "rear toe", "BRAKE_BALANCE": "brake bias"}
_TENGELY_EN = {"első": "front", "hátsó": "rear"}


def en_nev(kulcs):
    m = re.match(r"^([A-Z_]+?)-(első|hátsó)$", kulcs)
    if m:
        return f"{_TENGELY_EN[m.group(2)]} {m.group(1).lower().replace('_', ' ')}"
    m = re.match(r"^([A-Z_]+?)-W_(FL|FR|RL|RR)$", kulcs)
    if m:
        return f"{m.group(2)} {m.group(1).lower().replace('_', ' ')}"
    return EN.get(kulcs, kulcs.replace("_", " ").lower())


def szovegesen(valtozasok, db=None, nyelv="hu"):
    """Rádióba (felolvasható): „hátsó szárny 3.8 deg, eddig 3.3 deg”."""
    eddig = "eddig" if nyelv == "hu" else "was"
    def label(value):
        if nyelv=="hu" and value:
            match=re.fullmatch(r"P(\d+)(?:\s*\([^)]*\))?",str(value).strip(),re.I)
            if match:
                from kiejtes import sorszam
                return sorszam(int(match[1]))+" fokozat"
        return value or "–"
    t = [f"{v['nev'] if nyelv == 'hu' else en_nev(v['kulcs'])} {label(v['uj'])}, {eddig} {label(v['regi'])}" for v in valtozasok[:db] if v]
    if db and len(valtozasok) > db:
        t.append(f"és még {len(valtozasok) - db}" if nyelv == "hu" else f"and {len(valtozasok) - db} more")
    return ", ".join(t)
