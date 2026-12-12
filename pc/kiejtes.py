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
    if not 0 < n < 100:
        return f"{n}."
    t, e = divmod(n, 10)
    if t == 0:
        return _EGY[e]
    if e == 0:
        return _TIZ_KEREK[t]
    return _TIZ_ELO[t] + _EGY_OSSZ[e]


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
    return s
