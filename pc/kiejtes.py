"""Rádiószöveg → felolvasható szöveg (ElevenLabs és a készülék hangja is ezt kapja).
A képernyőn a rövid alak marad (pl. "39 °C", "az 1. szektorban", "P3"), a hang viszont
"39 fok", "az első szektorban", "harmadik hely" formában mondja."""
import re

_EGY = ["", "első", "második", "harmadik", "negyedik", "ötödik", "hatodik", "hetedik", "nyolcadik", "kilencedik"]
_EGY_OSSZ = ["", "egyedik", "kettedik", "harmadik", "negyedik", "ötödik", "hatodik", "hetedik", "nyolcadik", "kilencedik"]
_TIZ_ELO = ["", "tizen", "huszon", "harminc", "negyven", "ötven", "hatvan", "hetven", "nyolcvan", "kilencven"]
_TIZ_KEREK = ["", "tizedik", "huszadik", "harmincadik", "negyvenedik", "ötvenedik", "hatvanadik", "hetvenedik", "nyolcvanadik", "kilencvenedik"]


def sorszam(n):
    """1 → első, 2 → második, 13 → tizenharmadik, 21 → huszonegyedik, 100 → századik."""
    if n == 100:
        return "századik"
    if 100 < n < 1000:
        return szam(n // 100 * 100, True) + (_EGY_OSSZ[n % 100] if n % 100 < 10 else sorszam(n % 100)) if n % 100 else szam(n // 100, True).replace("egy", "", 1) + "századik"
    if not 0 < n < 100:
        return f"{n}."
    t, e = divmod(n, 10)
    if t == 0:
        return _EGY[e]
    if e == 0:
        return _TIZ_KEREK[t]
    return _TIZ_ELO[t] + _EGY_OSSZ[e]


_EGYES = ["", "egy", "kettő", "három", "négy", "öt", "hat", "hét", "nyolc", "kilenc"]
_TIZES = ["", "tíz", "húsz", "harminc", "negyven", "ötven", "hatvan", "hetven", "nyolcvan", "kilencven"]


def szam(n, jelzo=False):
    """Egész szám betűvel: 926 → kilencszázhuszonhat; jelzőként (főnév előtt) a 2 → "két": 92 százalék → kilencvenkét."""
    n = int(n)
    if n < 0:
        return "mínusz " + szam(-n, jelzo)
    if n == 0:
        return "nulla"
    if n >= 1_000_000:
        m, r = divmod(n, 1_000_000)
        return szam(m, True) + "millió" + (("-" + szam(r, jelzo)) if r else "")
    if n >= 1000:
        e, r = divmod(n, 1000)
        eleje = "ezer" if e == 1 else szam(e, True) + "ezer"
        return eleje + ((("-" if n > 2000 else "") + szam(r, jelzo)) if r else "")
    sz, r = divmod(n, 100)
    ki = ("száz" if sz == 1 else ("két" if sz == 2 else _EGYES[sz]) + "száz") if sz else ""
    t, e = divmod(r, 10)
    egyes = ("két" if jelzo else "kettő") if e == 2 else _EGYES[e]
    if t == 0:
        ki += egyes
    elif e == 0:
        ki += _TIZES[t]
    else:
        ki += {1: "tizen", 2: "huszon"}.get(t, _TIZES[t]) + egyes
    return ki


def _tort(jegyek, jelzo=False):
    """A tizedesvessző utáni rész: 75 → hetvenöt, 05 → nulla öt."""
    nullak = len(jegyek) - len(jegyek.lstrip("0"))
    marad = jegyek.lstrip("0")
    return " ".join(["nulla"] * nullak + ([szam(int(marad), jelzo)] if marad else []))


# a szám utolsó tagja toldalékkal: tárgyeset (-t) és melléknév (-s): 12-es → tizenkettes, 809-et → nyolcszázkilencet
_T_ALAK = {"egy": "egyet", "kettő": "kettőt", "három": "hármat", "négy": "négyet", "öt": "ötöt", "hat": "hatot", "hét": "hetet",
           "nyolc": "nyolcat", "kilenc": "kilencet", "tíz": "tizet", "húsz": "húszat", "harminc": "harmincat", "negyven": "negyvenet",
           "ötven": "ötvenet", "hatvan": "hatvanat", "hetven": "hetvenet", "nyolcvan": "nyolcvanat", "kilencven": "kilencvenet",
           "száz": "százat", "ezer": "ezret", "nulla": "nullát"}
_S_ALAK = {"egy": "egyes", "kettő": "kettes", "három": "hármas", "négy": "négyes", "öt": "ötös", "hat": "hatos", "hét": "hetes",
           "nyolc": "nyolcas", "kilenc": "kilences", "tíz": "tízes", "húsz": "huszas", "harminc": "harmincas", "negyven": "negyvenes",
           "ötven": "ötvenes", "hatvan": "hatvanas", "hetven": "hetvenes", "nyolcvan": "nyolcvanas", "kilencven": "kilencvenes",
           "száz": "százas", "ezer": "ezres", "nulla": "nullás"}


def _toldalekkal(szoveg, tol):
    """A betűvel írt szám végére illeszti a toldalékot (a -t és az -s alakot nyelvtanilag helyesen)."""
    if not tol:
        return szoveg
    tabla, tovabb = None, ""
    if re.fullmatch(r"[aeoö]?t", tol):
        tabla = _T_ALAK
    else:
        m = re.fullmatch(r"[aeoö]?s([a-záéíóöőúüű]*)", tol)      # 7-es, 7-esnek, 3-asnál…
        if m:
            tabla, tovabb = _S_ALAK, m.group(1)
    if tabla:
        for veg in sorted(tabla, key=len, reverse=True):
            if szoveg.endswith(veg):
                return szoveg[: -len(veg)] + tabla[veg] + tovabb
    return szoveg + tol


_TOL = r"(?:-([a-záéíóöőúüű]{1,6})\b)?"
_FONEV_UTAN = r"\s+[a-záéíóöőúüű]"


def _tizedes(m):
    egesz, tort, tol = m.group(1), m.group(2), m.group(3)
    jelzo = not tol and bool(re.match(_FONEV_UTAN, m.string[m.end():]))
    if not tort.strip("0"):
        return _toldalekkal(szam(int(egesz), jelzo), tol)
    return szam(int(egesz)) + " egész " + _toldalekkal(_tort(tort), tol)


def _egesz(m):
    tol = m.group(2)
    jelzo = not tol and bool(re.match(_FONEV_UTAN, m.string[m.end():]))
    n = m.group(1)
    # vezető nulla (rajtszám: 007 → nulla nulla hetes)
    nullak = len(n) - len(n.lstrip("0")) if len(n) > 1 and n.lstrip("0") else 0
    return "nulla " * nullak + _toldalekkal(szam(int(n), jelzo), tol)


def _szamok_betuvel(s):
    # köridő: 1:49.469 → egy perc negyvenkilenc egész négyszázhatvankilenc
    s = re.sub(r"\b(\d{1,2}):(\d{2})[.,](\d{1,3})(?!\d)" + _TOL,
               lambda m: f"{szam(int(m.group(1)))} perc {szam(int(m.group(2)))} egész {_toldalekkal(_tort(m.group(3)), m.group(4))}", s)
    # kategóriák: betűzve, a szám betűvel
    s = re.sub(r"\bLMGT3\b", "el em gé té három", s)
    s = re.sub(r"\bLMP(\d)\b", lambda m: "el em pé " + szam(int(m.group(1))), s)
    s = re.sub(r"\bGT(\d)\b", lambda m: "gé té " + szam(int(m.group(1))), s)
    s = re.sub(r"\bGTE\b", "gé té e", s)
    s = re.sub(r"#\s*(?=\d)", "", s)                                     # #83 → 83
    s = re.sub(r"(\d+)[,.](\d+)" + _TOL, _tizedes, s)                    # 2,0 → két; 0,75 → nulla egész hetvenöt
    s = re.sub(r"(\d+)" + _TOL, _egesz, s)                                # 926 → kilencszázhuszonhat; 12-es → tizenkettes
    return s


def kiejtes(szoveg, nyelv="hu"):
    s = str(szoveg)
    if nyelv == "en":
        s = re.sub(r"\s*°\s*C\b", " degrees", s)
        s = re.sub(r"\s*°", " degrees", s)
        s = re.sub(r"(\d)\s*km/h", r"\1 kilometres per hour", s)
        s = re.sub(r"(\d)\s*%", r"\1 percent", s)
        s = re.sub(r"\bP(\d{1,2})\b", r"P \1", s)
        return s
    s = re.sub(r"\s*°\s*C\b", " fok", s)
    s = re.sub(r"\s*°", " fok", s)
    s = re.sub(r"(\d)\s*km/h", r"\1 kilométer per óra", s)
    s = re.sub(r"(\d)\s*%", r"\1 százalék", s)
    s = re.sub(r"(\d)\s*kPa\b", r"\1 kilopascal", s)
    s = re.sub(r"(\d)\s*deg\b", r"\1 fok", s)
    s = re.sub(r"(\d)\s*N/mm\b", r"\1 newton per milliméter", s)
    s = re.sub(r"(\d)\s*Nm\b", r"\1 newtonméter", s)
    s = re.sub(r"(\d)\s*kgf\b", r"\1 kilopond", s)
    s = re.sub(r"(\d)\s*cm\b", r"\1 centiméter", s)
    s = re.sub(r"(\d)\s*mm\b", r"\1 milliméter", s)
    s = re.sub(r"(\d)\s*L\b", r"\1 liter", s)
    s = re.sub(r"(\d)\s*m\b(?![/²³])", r"\1 méter", s)
    s = re.sub(r"(\d)\s*s\b", r"\1 másodperc", s)
    s = re.sub(r"\bkb\.", "körülbelül", s)
    s = re.sub(r"\s*/\s*kör\b", " körönként", s)
    s = re.sub(r"\bP(\d{1,3})\b", lambda m: sorszam(int(m.group(1))) + " hely", s)
    # sorszám: "az 1. szektorban", "a 3. helyen", "12. kör" → első / harmadik / tizenkettedik
    s = re.sub(r"\b(\d{1,3})\.(?=\s+[a-záéíóöőúüű])", lambda m: sorszam(int(m.group(1))), s)
    s = re.sub(r"(?<![\d,])\+(\d)", r"plusz \1", s)
    s = re.sub(r"(?<![\d\w])[-−](\d)", r"mínusz \1", s)
    return _szamok_betuvel(s)
