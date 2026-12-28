"""A pilóta szóbeli visszajelzése az autó viselkedéséről (alul- / túlkormányzottság, a kanyar melyik részén,
lassú vagy gyors kanyarban), és az ehhez tartozó szokásos beállítás-irányok egy versenymérnöki szabálytárból.

A felismerés kulcsszavas (magyarul és angolul), szándékosan egyszerű: ha nem biztos, nem talál semmit, és akkor
a mérnök a szokásos módon (az LLM-mel) válaszol. A szabálytár csak irányt ad (melyik beállítást merre); a konkrét
lépést a mérnök az aktuális beállításból, a gumihőkből és a korábbi visszajelzésekből választja.
"""
import re
import unicodedata


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# (minta, jelleg) – ékezet nélkül, kisbetűvel illesztve
_JELLEG = [
    # a szűkebb jelentésűek elöl („wheelspin” ne túlkormányzottság legyen)
    (r"blokkol|beall a kerek|beallnak a kerek|lockup|lock(s|ing)? up|lapos(ra)? fek", "blokkolas"),
    (r"kiporog|porog|kerekcsusz|wheelspin|wheel spin|spin(s|ning)? the (rear|wheels)", "kiporges"),
    (r"alulkormanyz|alul kormanyz|orrat tol(ja|ta)|tol(ja|ta) az orrat|tolja az eleje|tol az eleje|kitol az eleje|nem fordul|nem akar fordulni|nem kanyarodik|"
     r"egyenesen megy|elmegy az eleje|csuszik az eleje|elejet tolja|understeer|push(es|ing)? (wide|on)|front (washes|slides|pushes)|"
     r"won.?t turn|doesn.?t turn|no front", "alulkormanyzott"),
    (r"tulkormanyz|tul kormanyz|kijon a hatulja|kijon a fara|kicsuszik a hat|kicsuszik a far|kifarol|farol|forog|megpordul|"
     r"elmegy a hatulja|elmegy a fara|ideges a hat|laza a hat|instabil a hat|csuszik a hat|oversteer|loose|rear (steps|slides|goes|is loose)|"
     r"snap|spin", "tulkormanyzott"),
    (r"pattog|ugral|ugrik|rugos|kemeny a padk|felul a padk|bottom|bounc|kerb|curb|harsh|stiff", "kemeny"),
    (r"lusta|lassan reagal|hintazik|imbolyog|ringat|lazy|wallow|floaty|roll(s|ing)? (a lot|too much)", "lagy"),
]

_FAZIS = [
    (r"bejarat|bejovet|befordul|fekezes(kor|nel)?|fekezve|fekpont|kanyar elej|turn.?in|entry|on entry|under braking|braking", "bejarat"),
    (r"kijarat|kigyorsit|gazadas|gazt ad|gazra|kifele|kanyar vege|exit|on (the )?throttle|power|traction", "kijarat"),
    (r"kanyar kozep|kozepen|apex|kozepe|mid.?corner|middle|apex", "kozep"),
]

_SEB = [
    (r"lassu kanyar|hajtu|lassu reszek|slow corner|hairpin|low speed", "lassu"),
    (r"gyors kanyar|nagy sebesseg|gyors reszek|fast corner|high speed|high.?speed", "gyors"),
]


def felismer(szoveg):
    """{"jelleg", "fazis", "sebesseg"} ha a szöveg az autó viselkedéséről szól, különben None."""
    t = _norm(szoveg)
    # „már nem csúszik”, „nincs alulkormányzottság”: ez javulás, nem hiba (a „nem fordul” viszont maga a panasz)
    tagadott = re.sub(r"\b(?:mar |most |egyaltalan )?(?:nem|sem|nincs|nincsen|megszunt|elmult|no longer|no more|not|no)\b(?: is| mar| annyira| a| az| any)? "
                      r"(?!(?:akar )?fordul|kanyarod|reagal|turn|front)[^,.;!?]*", " ", t)
    jelleg = next((j for m, j in _JELLEG if re.search(m, tagadott)), None)
    if not jelleg:
        return None
    fazis = next((f for m, f in _FAZIS if re.search(m, t)), None)
    seb = next((s for m, s in _SEB if re.search(m, t)), None)
    if jelleg == "blokkolas":
        fazis = "bejarat"
    if jelleg == "kiporges":
        fazis = "kijarat"
    return {"jelleg": jelleg, "fazis": fazis, "sebesseg": seb}


# Szokásos irányok (GT / prototípus, rF2 / LMU beállításnevek szerint). Sorrend = prioritás.
_SZABALY = {
    ("alulkormanyzott", "bejarat"): ["fékerőelosztás kicsit hátrébb (fékezéskor a hátsó segít fordulni)",
                                     "első stabilizátor puhábbra", "első rugó / bump puhábbra",
                                     "motorfék (engine braking) kevesebb, ha a hátsó nem nyugtalan"],
    ("alulkormanyzott", "kozep"): ["első stabilizátor puhábbra vagy a hátsó keményebbre",
                                   "első szárny / splitter több (gyors kanyarban), vagy hátsó szárny kevesebb",
                                   "első hasmagasság kicsit lejjebb (gyors kanyarban több első leszorítás)",
                                   "első negatív kerékdőlés több, ha a gumi külső széle sokkal hidegebb"],
    ("alulkormanyzott", "kijarat"): ["differenciál (power / gázadás) zár kevesebb",
                                     "hátsó stabilizátor keményebbre", "első rugó puhább",
                                     "kipörgésgátló (TC) eggyel több, ha közben a hátsó is csúszik"],
    ("tulkormanyzott", "bejarat"): ["fékerőelosztás előrébb", "motorfék (engine braking) több (stabilabb hátsó)",
                                    "differenciál előfeszítés (preload) / coast zár több",
                                    "hátsó stabilizátor puhábbra"],
    ("tulkormanyzott", "kozep"): ["hátsó stabilizátor puhábbra vagy az első keményebbre",
                                  "hátsó szárny több (gyors kanyarban)", "hátsó hasmagasság kicsit lejjebb (rake kevesebb)",
                                  "hátsó rugó puhább"],
    ("tulkormanyzott", "kijarat"): ["kipörgésgátló (TC) eggyel több", "differenciál (power) zár kevesebb",
                                    "hátsó rugó / stabilizátor puhábbra", "hátsó szárny több"],
    ("blokkolas", "bejarat"): ["fékerő (fék nyomás) kevesebb, vagy ABS eggyel több (ha van)",
                               "ha az első blokkol: fékerőelosztás hátrébb; ha a hátsó: előrébb",
                               "a fékezés végén engedd fokozatosabban (trail braking)"],
    ("kiporges", "kijarat"): ["kipörgésgátló (TC) eggyel több", "differenciál (power) zár kevesebb",
                              "hátsó rugó puhább", "rövidebb gázadás az apex után, egyenesebb kormánnyal"],
    ("kemeny", None): ["bump (lassú összenyomódás) puhábbra", "rugó puhább azon a tengelyen, ahol pattog",
                       "hasmagasság kicsit feljebb, ha leér (bottoming)", "a padkán gyors bump puhábbra"],
    ("lagy", None): ["stabilizátorok keményebbre", "rugók keményebbre", "rebound / bump keményebbre"],
}


def tanacs(e):
    """A felismert érzéshez tartozó beállítás-irányok (prioritási sorrendben). Ha a fázis ismeretlen, a kanyarközép
    szabályait adjuk, mert az a leggyakoribb."""
    if not e:
        return []
    j, f = e["jelleg"], e.get("fazis")
    lista = _SZABALY.get((j, f)) or _SZABALY.get((j, None)) or _SZABALY.get((j, "kozep")) \
        or _SZABALY.get((j, "bejarat")) or _SZABALY.get((j, "kijarat")) or []
    lista = list(lista)
    if e.get("sebesseg") == "lassu":
        lista = [x for x in lista if "szárny" not in x] + [x for x in lista if "szárny" in x]   # lassúban a szárny alig számít
    return lista


_JELLEG_HU = {"alulkormanyzott": "alulkormányzott", "tulkormanyzott": "túlkormányzott", "blokkolas": "blokkol a kerék",
              "kiporges": "kipörög", "kemeny": "kemény, pattog", "lagy": "lusta, puha"}
_FAZIS_HU = {"bejarat": "kanyarbejáratnál", "kozep": "a kanyar közepén", "kijarat": "kanyarkijáratnál"}
_JELLEG_EN = {"alulkormanyzott": "understeer", "tulkormanyzott": "oversteer", "blokkolas": "lock-ups",
              "kiporges": "wheelspin", "kemeny": "harsh, bouncy", "lagy": "lazy, soft"}
_FAZIS_EN = {"bejarat": "on entry", "kozep": "mid-corner", "kijarat": "on exit"}


def leiras(e, nyelv="hu"):
    if not e:
        return ""
    if nyelv == "hu":
        r = _JELLEG_HU[e["jelleg"]] + (" " + _FAZIS_HU[e["fazis"]] if e.get("fazis") else "")
        return r + (", lassú kanyarban" if e.get("sebesseg") == "lassu" else ", gyors kanyarban" if e.get("sebesseg") == "gyors" else "")
    r = _JELLEG_EN[e["jelleg"]] + (" " + _FAZIS_EN[e["fazis"]] if e.get("fazis") else "")
    return r + (", slow corners" if e.get("sebesseg") == "lassu" else ", fast corners" if e.get("sebesseg") == "gyors" else "")
