"""A játék versenyirányítójának (Race Director / Race Control) üzenetei magyarul, a versenymérnök szavaival.

A kulcsok PONTOSAN a játék saját szövegei (Le Mans Ultimate, Support/Languages/*.dic – V1.5), a valóságban
is így megy: a versenyirányítás írásban dönt, a pilótának a mérnöke mondja el rádión.
A {} helyekre a játék számot / okot tesz; ezeket mi is kitöltjük."""
import re

# a büntetés okai (a játék „{}” helyére ezek kerülnek)
OKOK = {
    "exceeding track limits": "pályaelhagyásért",
    "a race start violation": "szabálytalan rajtért",
    "pit lane speeding": "gyorshajtásért a boxutcában",
    "overtaking a car off track": "pályán kívüli előzésért",
    "contact with another driver": "ütközésért egy másik autóval",
    "rejoining the circuit unsafely": "veszélyes visszatérésért a pályára",
    "exceeding the virtual energy level": "a virtuális energia túllépéséért",
    "ignoring yellow flags": "a sárga zászló figyelmen kívül hagyásáért",
    "ignoring blue flags": "a kék zászló figyelmen kívül hagyásáért",
    "a safety car procedure violation": "a biztonsági autós eljárás megsértéséért",
    "unsafe driving": "veszélyes vezetésért",
    "an unsafe pit release": "veszélyes boxkiengedésért",
    "all drivers didn't reach drive time requirement": "mert nem minden pilóta teljesítette a minimális vezetési időt",
    "misbehaving in pitlane": "szabálytalanságért a boxutcában",
    "a race director decision": "a versenyigazgató döntése alapján",
    "failing to serve a penalty": "mert nem töltöttünk le egy büntetést",
    "exceeding the lap limit": "a körlimit túllépéséért",
    "speeding in pitlane": "gyorshajtásért a boxutcában",
}


def _ok(s):
    s = (s or "").strip().rstrip(".")
    return OKOK.get(s.lower(), s)


# (minta, magyar mondat) – a minta a játék szövege; {} → csoport. Sorrend: a pontosabb előbb.
_SABLONOK = [
    ("{}s stop/go penalty for {} - stop in your pitbox to serve",
     lambda a, b: f"{a} másodperces stop-and-go büntetést kaptunk {_ok(b)}. A saját boxhelyünkön kell letölteni."),
    ("{} second time penalty for {}", lambda a, b: f"{a} másodperces időbüntetést kaptunk {_ok(b)}."),
    ("Drive-through penalty for {}", lambda a: f"Áthajtásos büntetést kaptunk {_ok(a)}. Hajts át a boxutcán."),
    ("Disqualified - {}", lambda a: f"Kizártak minket {_ok(a)}. Sajnálom."),
    ("Car {} has {} penalty removed by live steward", lambda a, b: f"A sportfelügyelő törölte a(z) {a}-es autó {b} büntetését."),
    ("Car {} has {}{} penalty mass applied", lambda a, b, c: f"A(z) {a}-es autó {b}{c} súlybüntetést kapott."),
    ("Car {}. 1 Lap Also Deducted", lambda a: f"A(z) {a}-es autótól egy kört is levontak."),
    ("Car {}. {} Laps Also Deducted", lambda a, b: f"A(z) {a}-es autótól {b} kört is levontak."),
    ("TURN ON YOUR HEADLIGHTS NOW: {}", lambda a: "Kapcsold fel a fényszórót most!"),
    ("Turn on your headlights: {}", lambda a: "Kapcsold fel a fényszórót."),
    ("Turn off speed limiter: {}", lambda a: "Kapcsold ki a sebességkorlátozót."),
    ("Press {} To Skip Formation Lap", lambda a: "A felvezető kör kihagyható."),
    ("Please Follow {}", lambda a: "Kövesd ezt az autót."),
    ("Please Pass {}", lambda a: "Előzd meg ezt az autót."),
    ("Please Allow {}", lambda a: "Engedd magad elé ezt az autót."),
    ("Please Catch Up To {}", lambda a: "Zárkózz fel ehhez az autóhoz."),
    ("{}. That's the end of the race", lambda a: "Vége a versenynek."),
    ("{} that's a good result. Good work", lambda a: "Ez jó eredmény. Szép munka."),
    ("{}! You can be happy with that result!", lambda a: "Örülhetsz ennek az eredménynek!"),
    ("You are the {} WINNER!", lambda a: "Te vagy a kategória győztese!"),
    ("Time Remaining: {}:{}:{}", None),          # csak kijelzés, nem mondjuk
]

# pontos egyezések (kis-nagybetűtől és záró írásjeltől függetlenül)
PONTOS = {
    "blue flag - stay predictable": "Kék zászló. Maradj kiszámítható, engedd el.",
    "caution - slippery conditions": "Vigyázat, csúszós a pálya.",
    "chequered flag - race over": "Kockás zászló, vége a futamnak.",
    "track limits - lap deleted": "Pályaelhagyás, ezt a kört törölték.",
    "be careful when rejoining the circuit": "Óvatosan térj vissza a pályára.",
    "track is now wet": "A pálya most már vizes.",
    "excessive flashing of headlights is not permitted": "Ne villogtass ennyit, nem megengedett.",
    "penalty served": "Letöltötted a büntetést, rendben vagyunk.",
    "last lap": "Utolsó kör.",
    "leader has entered the last lap": "Az első helyen álló autó megkezdte az utolsó kört.",
    "minimum drive time achieved": "Megvan a minimális vezetési idő.",
    "pit lane closed during formation lap. you must drive through the pit lane": "A felvezető körben zárva a boxutca, át kell hajtanod rajta.",
    "pitlane open": "Nyitva a boxutca.",
    "pits open": "Nyitva a boxutca.",
    "pits closed": "Zárva a boxutca.",
    "pits open to lead lap vehicles": "A boxutca nyitva a vezető körben lévő autóknak.",
    "you must drive through the pit lane and wait for the green light at the pit exit.": "Hajts át a boxutcán, és a kijáratnál várd meg a zöld lámpát.",
    "you must drive through the pit lane": "Át kell hajtanod a boxutcán.",
    "wait at pit exit": "Várj a boxkijáratnál.",
    "slow down": "Lassíts!",
    "failed to drive formation lap": "Nem teljesítetted a felvezető kört.",
    "passed the lap line out of formation": "Formációból kilépve haladtál át a célvonalon.",
    "pitlane misbehaviour": "Szabálytalanság a boxutcában.",
    "penalty applied": "Büntetést kaptunk.",
    "wrong way": "Rossz irányba mész! Fordulj meg biztonságosan!",
    "speeding in pitlane": "Gyorshajtás a boxutcában!",
    "enter pits this lap to serve penalty": "Ebben a körben gyere be a boxba, és töltsd le a büntetést.",
    "enter pits to avoid exceeding lap allowance": "Gyere be a boxba, különben túlléped a megengedett körszámot.",
    "one lap to serve drive-thru penalty": "Egy köröd maradt az áthajtásos büntetés letöltésére.",
    "one lap to serve stop/go penalty": "Egy köröd maradt a stop-and-go büntetés letöltésére.",
    "ignored stop/go penalty": "Nem töltötted le a stop-and-go büntetést.",
    "ignored blue flags": "Figyelmen kívül hagytad a kék zászlót.",
    "entered closed pitlane (cannot make pitstop)": "Zárt boxutcába hajtottál, most nem tudunk kerékcserét csinálni.",
    "entering pits under red": "Piros zászló alatt hajtottál a boxba.",
    "exiting pits under red": "Piros zászló alatt hajtottál ki a boxból.",
    "pitted on closed pitlane": "Zárt boxutcában álltál meg.",
    "full-course yellow": "Teljes pályás sárga. Lassíts a megengedett tempóra!",
    "full-course yellow: green flag next time around": "Teljes pályás sárga: a következő körben zöld.",
    "green flag!": "Zöld zászló, mehetsz!",
    "red flag detected": "Piros zászló! Lassan a boxba.",
    "safety car": "Biztonsági autó a pályán.",
    "the safety car": "Biztonsági autó a pályán.",
    "lapped field under yellow": "Sárga alatt lekörözted a mezőnyt.",
    "illegally passed before green": "Szabálytalan előzés a zöld zászló előtt.",
    "illegally passed before pit entrance": "Szabálytalan előzés a boxbejárat előtt.",
    "illegally passed before start/finish": "Szabálytalan előzés a célvonal előtt.",
    "illegally passed before finish": "Szabálytalan előzés a cél előtt.",
    "illegal pass": "Szabálytalan előzés.",
    "warning: accelerating too early": "Figyelmeztetés: túl korán gyorsítottál.",
    "warning: driving too slow under yellow": "Figyelmeztetés: túl lassan mész a sárga alatt.",
    "skipping formation lap": "A felvezető kör kimarad.",
    "warning: driving too slow": "Figyelmeztetés: túl lassan mész.",
    "warning: you are ahead of the car you should be following": "Figyelmeztetés: előrébb vagy annál az autónál, amelyet követned kellene.",
    "driving too slow": "Túl lassan mész.",
    "driving too slow: moved to end of line": "Túl lassú voltál, a sor végére kerültél.",
    "driving in dark without headlights": "Sötétben mész fényszóró nélkül, kapcsold fel!",
    "headlights are now required": "Mostantól kötelező a fényszóró.",
    "headlights are to be switched on": "Kapcsold fel a fényszórót!",
    "headlights must be switched on": "Kapcsold fel a fényszórót!",
    "turn on headlights": "Kapcsold fel a fényszórót.",
    "crew is ready for pitstop": "A szerelők készen állnak a kiállásra.",
    "pitstop requested": "Kiállás kérve.",
    "pitstop unrequested": "Kiállás lemondva.",
    "cannot request pitstop before race start": "A rajt előtt nem lehet kiállást kérni.",
    "pit this lap": "Ebben a körben gyere be a boxba.",
    "return to pits": "Gyere vissza a boxba.",
    "drive back to the pits safely.": "Gyere vissza biztonságosan a boxba.",
    "return to the pits at reduced speed.": "Csökkentett tempóval gyere vissza a boxba.",
    "we're done, bring it back to the pits now please.": "Végeztünk, hozd vissza a boxba.",
    "ok, cooldown lap. into the pits at the end please.": "Levezető kör, a végén gyere be a boxba.",
    "slow lap in and box to finish please.": "Lassú kör, aztán be a boxba.",
    "back to the pits to celebrate!": "Gyere vissza a boxba ünnepelni!",
    "slow lap back to the pits, enjoy the moment!": "Lassú kör vissza a boxba, élvezd ki!",
    "well, that's the checkered flag. let's look forward to the next one.": "Kockás zászló. Irány a következő!",
    "not quite the win, but a great drive and a deserved podium!": "Nem lett meg a győzelem, de remek volt, megérdemelt dobogó!",
    "we think it's time to consider wet tires": "Szerintünk ideje esőgumira váltani.",
    "shift down to 1st gear to keep speed limiter engaged correctly": "Válts egyesbe, hogy rendesen működjön a sebességkorlátozó.",
    "your speed limiter is on but you haven't assigned a control to turn it off": "Be van kapcsolva a sebességkorlátozó, de nincs gomb a kikapcsolásához.",
    "pitlane speed limiter is not available on this vehicle": "Ebben az autóban nincs boxutcai sebességkorlátozó.",
    "anti-stall activated.": "Bekapcsolt a lefulladásgátló, nyomd be a kuplungot.",
    "select neutral or disengage clutch to start engine": "Tedd üresbe, vagy nyomd a kuplungot az indításhoz.",
    "penalty passed along with driver swap": "A büntetés a pilótacsere után is érvényes.",
    "disqualified": "Kizártak minket.",
    "begin formation lap": "Kezdődik a felvezető kör.",
    "formation lap": "Felvezető kör.",
    "leaving pits": "Elhagyod a boxot.",
    "slowing to pit": "Lassítás a boxhoz.",
    "has rejoined the race": "Visszatért a versenybe.",
    "speed limiter: on": "Sebességkorlátozó bekapcsolva.",
    "speed limiter: off": "Sebességkorlátozó kikapcsolva.",
    # a teljes nyelvi fájl (V1.5) átnézése után felvett szövegek
    "ignoring formation lap rules": "Megszegted a felvezető kör szabályait.",
    "out of position": "Nem a helyeden vagy.",
    "you are stopped on track. please continue driving or retire the car immediately.": "Állsz a pályán. Indulj tovább, vagy azonnal add fel a versenyt.",
    "let car pass": "Engedd el az autót!",
    "move over soon or be penalized": "Húzódj félre hamar, különben büntetést kapsz.",
    "please return position": "Add vissza a pozíciót.",
    "speed up": "Gyorsíts!",
    "catch up": "Zárkózz fel!",
    "hold speed": "Tartsd a tempót!",
    "pass slow car ahead": "Előzd meg az előtted lévő lassú autót.",
    "wait behind slow car": "Maradj a lassú autó mögött.",
    "out of line": "Nem a sorban vagy.",
    "go left": "Menj balra!",
    "go right": "Menj jobbra!",
    "lapped field multiple times": "Többször is lekörözted a mezőnyt.",
    "illegal passes": "Szabálytalan előzések.",
    "cannot wave green yet": "Még nem lehet zöld zászlót adni.",
    "session starting soon": "Hamarosan kezdődik a szakasz.",
    "start driving now": "Indulj el most!",
    "waiting on formation start": "Várunk a felvezető kör indulására.",
    "formation lap leader": "Te vezeted a felvezető kört.",
    "line up on left": "Sorakozz fel a bal oldalon.",
    "line up on middle": "Sorakozz fel középen.",
    "line up on right": "Sorakozz fel a jobb oldalon.",
    "stay left": "Maradj bal oldalon.",
    "stay middle": "Maradj középen.",
    "stay right": "Maradj jobb oldalon.",
    "false start": "Kiugrás a rajtnál.",
    "not lined up properly": "Nem álltál be rendesen a helyedre.",
    "be careful at the first corner": "Óvatosan az első kanyarban.",
    "one lap to go": "Még egy kör van hátra.",
    "race leader will finish this lap": "Az első helyen álló autó ebben a körben befejezi a versenyt.",
    "race is going longer than expected": "A verseny tovább tart a vártnál.",
    "second stop/go": "Második stop-and-go büntetés.",
    "unsportsmanlike driving": "Sportszerűtlen vezetés.",
    "erratic driving": "Kiszámíthatatlan vezetés.",
    "exceeded energy allowance limit.": "Túllépted a megengedett energiakeretet.",
    "lap will not count": "Ez a kör nem számít.",
    "this and next lap will not count": "Ez és a következő kör sem számít.",
    "incident": "Incidens a pályán.",
    "accident": "Baleset a pályán.",
    "you are stopped on track. please continue driving or retire the car immediately": "Állsz a pályán. Indulj tovább, vagy azonnal add fel a versenyt.",
    "stay in fast lane": "Maradj a gyors sávban.",
    "look out for approaching cars before driving into the fast lane.": "Figyeld a közeledő autókat, mielőtt a gyors sávba hajtasz.",
    "driver change": "Pilótacsere.",
    "preparing car": "Előkészítjük az autót.",
    "ready to drive": "Indulásra kész.",
    "we think it's time to consider dry tires": "Szerintünk ideje száraz gumira váltani.",
    "we think it's time to consider changing tires due to wear": "Szerintünk a kopás miatt ideje gumit cserélni.",
    "tire failure!": "Gumidefekt!",
    "low fuel": "Kevés az üzemanyag.",
    "overheating": "Túlmelegedés!",
    "fuel usage marginal": "A fogyasztás épp a határon van.",
    "final lap +1 fuel risk": "Ha eggyel több kör lesz, kifogyhat az üzemanyag.",
    "no pit scheduled": "Nincs betervezett kiállás.",
    "fuel usage critical!": "Kritikus a fogyasztás!",
    "pit lap": "Ez a kiállás köre.",
    "ok, let's get the car back to the garage.": "Rendben, vigyük vissza az autót a garázsba.",
    "don't forget to wave to the crowd on your cooldown lap!": "Ne felejts el integetni a közönségnek a levezető körön!",
    "enjoy your cooldown lap, we'll see you back here to celebrate.": "Élvezd a levezető kört, itt várunk az ünneplésre.",
    "not great, but at least we finished.": "Nem volt nagy szám, de legalább célba értünk.",
    "not a day to remember.": "Ezt a napot inkább felejtsük el.",
    "that was tough. better luck next time.": "Ez kemény volt. Legközelebb több szerencsénk lesz.",
    "good drive, just a shame the result doesn't tell the full story.": "Jól vezettél, kár, hogy az eredmény ezt nem mutatja.",
    "time to pack up and go again next time.": "Pakoljunk össze, legközelebb újra megpróbáljuk.",
    "this one was against us. let's put it behind us.": "Ez most nem nekünk kedvezett. Hagyjuk magunk mögött.",
    "top 10 let's go! great race!": "Top tíz, ez az! Remek verseny!",
    "that's a top 10 finish, we're happy with that!": "Top tízes befutó, örülünk neki!",
    "not a bad result, that's a solid drive mate.": "Nem rossz eredmény, stabilan vezettél.",
    "can't win them all, but we'll happily take a decent top 10 finish. well done.": "Nem lehet mindet megnyerni, de egy tisztes top tíznek örülünk. Szép volt.",
    "good drive, good result, thank you.": "Jó vezetés, jó eredmény, köszönjük.",
    "we'll take that, nice one.": "Ezt elfogadjuk, szép volt.",
    "top 10 in this field is something to be proud of. well done!": "Ebben a mezőnyben a top tízre büszke lehetsz. Szép volt!",
    "that's a podium mate, really good job.": "Ez dobogó, nagyon jó munka.",
    "class podium, very impressive drive.": "Dobogó a kategóriában, lenyűgöző vezetés.",
    "yes that's a podium! well done!": "Igen, ez dobogó! Szép volt!",
    "great race, enjoy your podium!": "Remek verseny, élvezd a dobogót!",
    "delighted with the podium, thanks for a great drive!": "Nagyon örülünk a dobogónak, köszönjük a remek vezetést!",
    "step on that podium mate, well done!": "Állj fel a dobogóra, szép volt!",
    "you are the winner! amazing drive!": "Te nyertél! Elképesztő vezetés!",
    "that's a class win, awesome drive!": "Ez kategóriagyőzelem, fantasztikus vezetés!",
    "that's an impressive win. well done!": "Lenyűgöző győzelem. Szép volt!",
    "that's a win, and you made it look easy!": "Győzelem, és könnyűnek tűnt!",
    "that's p1! well done!": "Ez az első hely! Szép volt!",
    "class win! nice one!": "Kategóriagyőzelem! Szép volt!",
    "you've won! proud of you!": "Nyertél! Büszkék vagyunk rád!",
    "final lap": "Utolsó kör.",
    "race is going a lap longer than expected": "A verseny tovább tart a vártnál.",
    "fuel use marginal": "A fogyasztás épp a határon van.",
}

# előtag + szöveg (pl. "Stop/Go Penalty: Speeding In Pitlane", "Blue Flag Warning: ...")
ELOTAGOK = {
    "stop/go penalty:": "Stop-and-go büntetést kaptunk",
    "drive-thru penalty:": "Áthajtásos büntetést kaptunk",
    "time penalty:": "Időbüntetést kaptunk",
    "longest line penalty:": "Hosszú út büntetést kaptunk",
    "disqualified:": "Kizártak minket",
    "blue flag warning:": "Kék zászló figyelmeztetés",
    "warning:": "Figyelmeztetés",
    "penalty in": "Büntetés",
}

# zaj: a játék kezelőfelületének üzenetei, amelyeket a mérnök nem mond be
CSENDES = re.compile(r"^(pit ready|pit requested|autopit active|pitstop:?|pit speed limit:|pit timer:|time remaining|speed limiter:$|"
                     r"press clutch to deactivate|syncing|waiting for server|vote|\*\*\*|game information)", re.I)


def _sablon_regex(minta):
    r = re.escape(minta).replace(r"\{\}", "(.+?)")
    return re.compile("^" + r + r"\.?$", re.I)


_SABLON_RE = [(_sablon_regex(m), f) for m, f in _SABLONOK]


def mernok_mondat(eredeti):
    """A játék üzenete → (mit mondjon a mérnök magyarul, egyezett-e a játék szövegkészletével).
    None, ha nem kell bemondani (kezelőfelületi zaj)."""
    t = " ".join(str(eredeti).split()).strip()
    if not t or CSENDES.search(t):
        return None, True
    kulcs = t.lower().rstrip("!. ")
    for k, v in PONTOS.items():
        if kulcs == k.rstrip("!. "):
            return v, True
    for rx, f in _SABLON_RE:
        m = rx.match(t)
        if m:
            return (f(*m.groups()) if f else None), True
    for e, v in ELOTAGOK.items():
        if t.lower().startswith(e):
            maradek = t[len(e):].strip()
            ok = _ok(maradek)
            if ok == maradek:   # ismert ok szövege a PONTOS listából (pl. "Speeding In Pitlane")
                pm = PONTOS.get(maradek.lower().rstrip("!. "))
                ok = pm.rstrip(".!") if pm else maradek
            return (f"{v}: {ok}." if ok else f"{v}."), True
    return None, False


# ---------------------------------------------------------------------------------------------
# Az LMU eseménynaplója (results stream) – valódi minta a játékból (2026-12-12, Watkins Glen):
#   <Penalty Driver="Example Driver" ID="3" Penalty="Drive Thru" Time="10" Laps="0" Reason="Speeding In Pitlane" et="523.4">
#       Example Driver received Drive Thru penalty, 10s, 0laps for Speeding In Pitlane. Result: penalties=1, 1st=Drive Thru,10s</Penalty>
#   <TrackLimits Driver="Example Driver" ID="3" Lap="0" WarningPoints="0" CurrentPoints="0" Resolution="6" et="572.8">Invalid Lap Off Track</TrackLimits>
#   <Incident et="455.3">Example Driver(3) reported contact (4.83) with Immovable</Incident>
# ---------------------------------------------------------------------------------------------
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_TAG = re.compile(r"^<(\w+)([^>]*)>(.*?)(?:</\1>)?$", re.S)

BUNTETES_TIPUS = {
    "drive thru": "áthajtásos büntetést", "drive through": "áthajtásos büntetést", "drive-thru": "áthajtásos büntetést",
    "stop/go": "stop-and-go büntetést", "stop go": "stop-and-go büntetést", "stop and go": "stop-and-go büntetést", "stop-go": "stop-and-go büntetést",
    "time": "időbüntetést", "time penalty": "időbüntetést", "longest line": "hosszú út büntetést",
}


def esemeny_bontas(nyers):
    """(címke, attribútumok, szöveg) – vagy None, ha nem esemény."""
    m = _TAG.match(nyers.strip())
    if not m:
        return None
    return m.group(1), dict(_ATTR.findall(m.group(2))), m.group(3).strip()


def esemeny_mondat(nyers, sajat_nev, sajat_id):
    """Az eseménynapló egy sora → (a mérnök magyar mondata, a hivatalos szöveg), ha rád vonatkozik; különben None."""
    b = esemeny_bontas(nyers)
    if not b:
        return None
    cimke, a, szoveg = b
    nev_sor = a.get("Driver", "").strip().lower().split("#")[0].strip()
    nev_egyezik = bool(sajat_nev) and (nev_sor == sajat_nev.lower() or szoveg.lower().startswith(sajat_nev.lower() + "("))
    # a játék az autó-azonosítót (ID) szakaszonként újraosztja: ha a sorban más pilóta neve áll, az nem rólad szól
    masik_nev = bool(sajat_nev) and bool(nev_sor) and not nev_egyezik
    rolam = nev_egyezik or (not masik_nev and a.get("ID") is not None and str(a.get("ID")) == str(sajat_id))
    if not rolam:
        return None
    if cimke == "Penalty":
        tipus = a.get("Penalty", "").strip()
        ok = _ok(a.get("Reason", ""))
        mp = a.get("Time", "").strip()
        lsz = szoveg.lower()
        if "served" in lsz:
            return "Letöltötted a büntetést, rendben vagyunk.", szoveg
        if "removed" in lsz or "cancel" in lsz:
            return "Törölték a büntetésünket.", szoveg
        if tipus.lower() in ("disqualify", "disqualified", "dq", "black flag"):
            return "Kizártak minket a futamból. Gyere be a boxba.", szoveg
        nev = BUNTETES_TIPUS.get(tipus.lower())
        if nev and mp and mp not in ("0", "0.0") and nev != "áthajtásos büntetést":
            nev = f"{mp} másodperces {nev}"
        mondat = f"{(nev or (tipus + ' büntetést')).capitalize()} kaptunk {ok}." if ok else f"{(nev or (tipus + ' büntetést')).capitalize()} kaptunk."
        if nev == "áthajtásos büntetést":
            mondat += " Hajts át a boxutcán, amint lehet."
        elif nev and "stop-and-go" in nev:
            mondat += " Gyere be, és állj meg a boxhelyünkön."
        return mondat, szoveg
    if cimke == "TrackLimits":
        pont = a.get("CurrentPoints", "0")
        try:
            p = float(pont)
        except ValueError:
            p = 0.0
        dontes = " ".join(szoveg.lower().split()).rstrip(".!")
        if dontes == "no further action":
            mondat = "Pályaelhagyás, de ezért nem kaptál büntetést."
        elif dontes == "warning":
            mondat = "Pályaelhagyás miatt figyelmeztetést kaptál."
        elif dontes in ("drive through penalty", "drive-through penalty"):
            mondat = "Pályaelhagyásért áthajtásos büntetést kaptál."
        elif "cut" in dontes and ("invalid" in dontes or "deleted" in dontes):
            mondat = "Levágtad a pályát, ezt a kört érvénytelenítették."
        elif "invalid" in dontes or "lap deleted" in dontes:
            mondat = "Pályaelhagyás, ezt a kört érvénytelenítették."
        else:
            mondat = "Pályaelhagyás."
        if p > 0:
            mondat += f" Pályaelhagyási pontjaid: {str(round(p, 2)).replace('.', ',')}."
        return mondat, szoveg
    if cimke == "Incident":
        m = re.search(r"contact \(([\d.]+)\) with (.+)$", szoveg)
        if m and "immovable" not in m.group(2).lower() and float(m.group(1)) >= 8:
            return "Ütközés, figyelj az autóra. Megnézzük a sérülést.", szoveg
        return None
    return None


def radio_kulcs(nyers, kulcs):
    """Egy kontakt több impulzusát összevonjuk, másik ellenfelet külön jelzünk."""
    b = esemeny_bontas(nyers)
    if b and b[0] == "Incident":
        _, _, partner = b[2].casefold().partition(") with ")
        if partner:
            return "kontakt:" + partner.strip(), 2
    if b and b[0] == "TrackLimits" and "no further action" in b[2].casefold():
        return "rc:palyaelhagyas-kovetkezmeny-nelkul", 180      # nincs teendő vele: elég ritkán hallani
    return "rc:" + kulcs, 5


def esemeny_kulcs(nyers):
    """Egy esemény azonosítója (ugyanaz a sor többször is megjelenhet a naplóban)."""
    b = esemeny_bontas(nyers)
    if not b:
        return nyers
    cimke, a, szoveg = b
    et = a.get("et") or (re.search(r'et="([^"]+)"', nyers) or [None, ""])[1]
    return f"{cimke}|{et}|{a.get('ID', '')}|{szoveg[:60]}"
