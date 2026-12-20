# RACEDESK ENGINEER – TUDÁSBÁZIS (a pilóta szakirodalmi listájából készült saját kivonat, forrásmegjelöléssel)

# A) GT3 / LMU GYAKORLAT (források 1–7)

## [1] LMU setup alapok (Brook Raceworks)
- LMU gumimodell érzékeny a durva inputra: sima bekanyarodás; a csúszásból lassabb a visszatérés. Nyomás a működő tartomány alsó felénél.
- LMGT3 tünet→változtatás: bejárati/középív alulkormányzás → első stabilizátor lágyabb; gyors kanyar instabil → első stab. keményebb (több alulkorm.); fékezéskori blokkolás → magas ABS; kigyorsításkor kipörgés → TC kb. 7–8, alacsonyabb TC-slip; diff: több on-power zár = stabil kigyorsítás, kevesebb = jobb befordulás.
- Hypercar: aero nagyon hasmagasság-érzékeny (túl alacsony = felütés, gyors instabilitás); hátsó szárny: stabilitás vs. végsebesség. LMDh hátsó tengely ~170 kW regen / 50 kW deploy; LMH első tengely ~200 kW, gyártónként eltérő sebességküszöb. Ne érj üres akkuval a boxba; ne tartsd tartósan tele/üres akkun. Nincs ABS → fékerő kézzel, brake migration segít.
- Endurance: korlátozott gumikészlet → stintre tervezz; üzemanyag-spórolás: tiszta ív, lift-and-coast, szegényebb keverék. Első 1–3 kör: gumimelegítés egyenletes fékpontokkal. Endurance setup: stabilitás, kevésbé agresszív hasmagasság.
- Tesztmódszer: alapállapot → egyszerre EGY változó → több meleg kör → megtart/visszaállít. Sorrend: guminyomás, hibrid, aero/hasmagasság, diff, stabilizátor/csillapító, fékerő-elosztás.

## [2] Endurance üzemanyag- és gumistratégia
- 10 körös fogyasztásteszt verseny-tempóban (időmérős tempó többet fogyaszt); körönként naplózz; pályahő befolyásolja.
- Körök/tank = tank / átlagfogyasztás; 5–10% tartalék (forgalom, hiba, sárga).
- Gumiélettartam versenytempóban jellemzően 15–25 kör (kopó pályán 12–15).
- Gumicsere, ha ~0,5–0,8 s/kör a hátrány a friss gumihoz képest.
- Sima gáz, fokozatos fékfelengedés, kevesebb trail-braking = kevesebb gumi- és üzemanyag-fogyás.
- Sárga/SC alatt nem tervezett kiállás olcsóbb. Össz-időt hasonlíts (kiállással együtt): kevesebb, hosszabb stint gyakran nyer.
- Üzemanyag-hiány: 1–2%-kal korábbi elengedés, gurulás a fékzóna előtt → 20 kör alatt pár kg, kis köridő-veszteség.
- Egyenletes köridők > hullámzó nyomás/kímélés. Ha a gumi korán leesik: inkább egy körrel korábban kiállni.

## [3] GT3 gumikezelés
- Első gumi kopása: túl nagy bejárati sebesség + túl sok kormány. Javítás: kicsit korábbi, egyenesebb fékezés; tisztább fékfelengedés, korábbi elfordítás, ne adj több kormányt csúszó elejénél. Körről körre romló korai alulkorm. = első túlterhelés.
- Hátsó kopás: korai gáz, ismételt kipörgés. Később és tisztábban gázt, főleg lassú kanyarból; kormány nyitása és gáz egy sima mozdulat; kevés kigyorsításkori korrekció.
- Előbb vezetési stílus, csak utána setup. Teljes stintet tesztelj, köridő-esést mérd, ne érzésre. Stint végén fáradtság → több gumi-abúzus: korábban, simábban.

## [4] Biztonságos GT3 endurance setup
- Teljes stint üzemanyaggal, forgalommal, padkával; ismételhetőség > egy gyors kör.
- Ha a fékfelengedéskor többet fordul, mint kérted → tompítsd az elejét. Padkán ugrál/beharap → elnyelőbb platform. Hátul könnyű/kitör bukkanón vagy kopott gumin → kiszámíthatóbb erőleadás. Ha a stint alatt romlik → túl agresszív setup a gumihoz.

## [5] Boxstratégia: gumi vs. üzemanyag
- Ahol tankolás után jön a gumicsere, 4 gumi >20 s plusz álló idő (GT3). Ahol egyszerre szervizelnek, a gumi ingyen/olcsó lehet → szabályt ellenőrizni.
- Döntés: gumicsere ideje vs. kopott gumi köridő-vesztesége × hátralévő körök. Pl. 24 s csere / 40 kör → 0,6 s/kör kell. 0,3 s/kör × 40 = 12 s → maradj kint.
- Leesés mérése: stint 1. és 2. felének átlagköre. Nehéz üzemanyag-töltet a stint elején több kopás/hő. Kétgumis csere időt spórol, de felborítja az egyensúlyt.

## [6–7] GT3 setup részletesen (ACC-alapú, LMU GT3-ra is iránymutató)
- Meleg guminyomás száraz 26–27 psi (≈179–186 kPa), vizes 30–31 psi; 4–5 tiszta kör után mérd. Gumi mag 80–90 °C; <70 °C graining, >100 °C hólyagosodás.
- Belső–külső hőkülönbség max ~9 °C elöl, ~5 °C hátul; több = túl sok negatív camber.
- Fékhő: első 600–650 °C, hátsó ~450 °C (hűtőnyílással állítható).
- Első toe-in: stabil befordulás, több középív-alulkorm.; első toe-out: élesebb kormány. Hátsó toe-in: stabilitás; hátsó toe-out kerülendő. Caster magas, amíg gyors kanyarban alulkorm. nem jön.
- TC: lépésenként csökkentsd, amíg köridő nem romlik. ABS: magasról indulj, csökkentsd, amíg instabil nem lesz.
- Stabilizátor: első lágyabb = kevesebb bejárati alulkorm.; első keményebb = kevesebb bejárati túlkorm. Hátsó lágyabb = kevesebb kijárati túlkorm.; hátsó keményebb = kevesebb alulkorm.
- Diff előfeszítés: alacsony = mozgékony, bejárati túlkorm.; magas = stabil befordulás, kijárati túlkorm.
- Hasmagasság: alacsonyabb = több padlóleszorítás, több légellenállás (1–2 mm lépés). Hátsó szárny fel = több hátsó leszorítás, alulkorm., légellenállás. Splitter fel = túlkorm.
- Fékerő-elosztás: előre = stabil, bejárati alulkorm.; hátra = befordul. 0,5%-os lépés; üzemanyag és kopás változásával újraállítani.
- Tünet→változtatás: bejárati alulkorm. → első stab. lágyabb, majd elosztás hátra 0,5%; lassú kanyar középív alulkorm. → első stab. lágyabb, diff előfesz. le; gyors kanyar alulkorm. → hátsó szárny −1, hátsó hasmagasság kicsit fel; bejárati túlkorm. → elosztás előre 0,5%, első stab. keményebb; kijárati túlkorm. → TC +1, hátsó stab. lágyabb; gyors kanyar túlkorm. → hátsó szárny +1, hátsó hasmagasság kicsit le; fék vége felé első blokkol → ABS +1 vagy elosztás hátra 0,5%; padkán ugrál → stab. lágyabb, hasmagasság fel.

# B) JÁRMŰDINAMIKA, GUMI, SETUP-FOLYAMAT (Racing Car Dynamics 61–71, OptimumG 78–80, HP Academy 72–74, MoTeC 75, BME 89)

## Aerodinamika [61]
- A leszorítóerő tömeg nélkül növeli a gumik függőleges terhelését → több oldaltapadás. A tömeg rossz alternatíva (több terhelésáthelyeződés, lassabb gyorsulás).
- Kanyarsebesség általában többet ér, mint a végsebesség → a légellenállást általában megéri bevállalni; nagy sebességű pályán (pl. Monza, Le Mans egyenesei) kevesebb szárny.
- Padló/ground effect: erősen hasmagasság- és dőlésszög-(rake) érzékeny. Merev rugók a hasmagasság-kontrollhoz → a gumi végzi a csillapítás nagy részét.
- Szélárnyék/turbulens levegő kanyarban csökkenti a tapadást közvetlenül egy autó mögött (elejének alulkormányzása), egyenesen szívás.

## Győztes setup folyamata [62]
- Cél: köridő- és autóviselkedési célok; négy elem: fékezés, kanyarodás, tapadás-korlátos gyorsítás, teljesítmény/légellenállás-korlátos gyorsítás. A lassú részek dominálnak; a gumi három elemet meghatároz.
- Tünetek: gumik pattognak, elveszítik a kontaktust → túl merev futómű, lágyítani (figyelve a hasmagasságra). Belső gumiél forró egyenesen → statikus negatív camber; a kanyarban terhelt külső gumi legyen közel semleges camberen. Aszimmetrikus pálya → a terheltebb oldal hideg nyomása alacsonyabb. Hátsó gumik túlmelegednek → hátul alacsonyabb hideg nyomás.

## Terhelésáthelyeződés [63, 69]
- Teljes oldalirányú áthelyeződés ≈ oldalgyorsulás × tömeg × súlypontmagasság / nyomtáv — setuppal alig változtatható; a setup az első/hátsó MEGOSZLÁST állítja (rugalmas rész: gördülési merevség; kinematikus rész: gördülési középpont).
- Amelyik tengely nagyobb arányban viszi az áthelyeződést, az veszít oldaltapadásból → első stabilizátor keményebb / hátsó lágyabb = több alulkormányzás, kevesebb hátsó kitörés lassú kanyarban; fordítva túlkormányzás felé.
- Rugó- és guminyomás-változtatás a hasmagasságot, aerót is érinti → ezeket utoljára. Ha az egyensúly alig reagál, a gumik kevéssé terhelésérzékenyek.
- Hosszirányú: fékezéskor előre → első gumik túlterhelve, hátsó fékkapacitás csökken (ezért kell az elosztást a tankolással/kopással követni).

## Alul-/túlkormányzás [64]
- Alulkormányzás: oldalgyorsulás növelésével több kormányszög kell (első kúszási szög nő gyorsabban); túlkormányzás: kevesebb. Súlyelosztás előre → alulkormányzás felé.
- Karok: gördülési középpont, gördülési merevség-eloszlás, dőlésszög-változás (karosszéria dőlés rontja → statikus negatív camber kompenzál), roll steer.

## Gumi oldalerő [65]
- Oldalerő nő a kúszási szöggel: rugalmas → átmeneti → csúszó tartomány; a csúcs után csökken, a kormány könnyebb lesz (jel a pilótának). Versenygumi csúcsa élesebb → hirtelen tapadásvesztés.
- Terhelésérzékenység: a súrlódási tényező csökken a terheléssel → egy tengelyen a nagyobb áthelyeződés csökkenti a tengely összes oldalerejét (példa: 9000 N → 8700 N). Ez a setup-egyensúly alapja.
- Nagy kúszási szög „súrol”: lassít fék nélkül, de gumit eszik.

## Edzésterv [67]
- Írott terv; egymást nem befolyásoló változtatások egy körbe. Alapsetup a korábbi adatokból.
- Először a gumikat hozd ablakba (nyomás, egyenletes hő a futófelületen; camberrel kiegyenlíteni). Utána egyensúly: lassú kanyar = mechanikai (rugó, stabilizátor), gyors kanyar = aero (szárny, hasmagasság) — külön, kis lépésekben. Áttételt csak ha muszáj.
- Nagy változtatások az edzés elején; a végén kevesebb. „Back-to-back”: az eredeti setupot újra lefuttatni, hogy a nyereség ne a pálya gumizódása legyen.
- Futamhossz: 5–7 kör értelmes gumiadathoz (3–5 mért gyors kör). Időmérő és verseny setup külön; a versenyfutásokat hosszabb stintben, az edzés második felében.

## Sebességadat-elemzés [68, 70, 74, 75]
- Távolság szerint fedd át a köröket (nem idő szerint). Referencia: legjobb kör. Sorrend: sebesség → gáz → fék → kormány → fokozat.
- Delta (időkülönbség) görbe: ahol meredeken nő, ott vész a legtöbb idő → a legnagyobb veszteséggel kezdj.
- Hasonlítsd: minimum (apex) sebesség, fékpont (ahol a sebesség esni kezd), lassulás alakja, gázadás pontja az apex után, kijárati sebesség (átviszi az egyenesre).
- Fékpont-eltolás távolságként látszik; féknyomás felépülés/felengedés alakja a technikát mutatja; kanyar közepi gázlöketek nyugtalanítják az autót.
- Ne találgasd az okot: nézd meg a gázt, féket, kormányt, és kérdezd a pilótát. Boxkiállásokat, SC-köröket szűrd ki az összehasonlításból.
- Pályatérkép színezése csatorna szerint (fék/gáz), szektoridő-riport nyereség/veszteséggel (Pi Toolbox / MoTeC elv).

## Szimulátoros munka [66]
- A setup legyen vezethető, nem csak elméletben gyors; kis, szándékos lépések; a pilóta érzése (kormánynyomaték, ülés, legyezés) fontos visszajelzés.

## Guminyomás és hőmérséklet [72] (HP Academy)
- 1–2 kör melegítés versenytempóban; mérés rögtön kiálláskor gyors kör után.
- Cél: egyenletes hő a három ponton. Közép melegebb a széleknél → túl nagy nyomás. Szélek melegebbek a közepnél → túl kicsi nyomás.
- Lépés: 2 psi (≈14 kPa), majd finomítás 1 psi (≈7 kPa). Első/hátsó nyomás különbséggel az egyensúly is hangolható.
- Camber/toe befolyásolja a hőképet: ~3–4° negatív camber + toe a belső élt melegíti (főleg hosszú egyenes után).

## Stabilizátorok [80] (OptimumG)
- Először a célszerinti gördülési gradiens (fok/g; nagy leszorítású autó ~0,25–0,75), a rugókat előbb (gumiterhelés, hasmagasság, aero), utána a stabilizátorokat.
- Alulkormányzás csökkentése: első lágyabb vagy hátsó keményebb. Ha „lusta” az autó → hátsó keményebb; ha ideges → első lágyabb. Egyensúlyt NE rugóval javíts (mechanikai tapadást és aerót ront).
- Ha jó az egyensúly, de sokat dől → mindkettőt arányosan keményíteni. Határ: amíg a pilóta kontrollálja, a gumihő/kopás nem szalad el.
- Rugók: először menetfrekvencia, abból rugómerevség; csillapítás-alap a harmadik rugó előtt; a bólintás (pitch) csillapítása gyakran elhanyagolt [79]. Kanyarbejárati terhelésáthelyeződés az első néhány méterben dől el [78].

## Járműrendszerek [89] (BME)
- Gumikopás-diagnózis: közép kopik → túlfújt; két váll → alulfújt; egyoldalú → geometria; foltos → csillapítóhiba.
- Fékerő-elosztás kövesse az ideális első/hátsó görbét (a terhelésáthelyeződés miatt fékezéskor több kell elöl).
- Caster és utánfutás: önvisszaállás, egyenesfutás; camber/toe változása kormányzással és rugózással ellenőrizendő.

# C) ALAPÖSSZEFÜGGÉSEK (tankönyvi járműdinamika, a fenti források kiegészítésére)
- Súrlódási kör: a gumi hossz- és oldalerejének együttes eredője nem lépheti túl a tapadási határt → fék közben kevesebb kanyarerő (trail braking = a kettő fokozatos átadása). Gáz kanyar közben ugyanígy.
- Hosszirányú áthelyeződés ≈ gyorsulás × tömeg × súlypontmagasság / tengelytáv. Ideális fékerő-elosztás = a fékezés közbeni dinamikus tengelyterhelések aránya → nagyobb lassulásnál (több leszorítás, nagy sebesség) több kell előre; üzemanyag fogyásával (hátul lévő tank) a hátsó tengely könnyebb → elosztás kicsit előre.
- Leszorítóerő és légellenállás ~ sebesség²: lassú kanyarban kevés az aero → mechanikai tapadás számít; gyorsban az aero-egyensúly.
- Alulkormányzás tünetei a telemetriában: nagy kormányszög alacsony oldalgyorsulással, az apex-sebesség alacsony, korai/hosszú gázelvétel. Túlkormányzás: kormány-ellenkormány (előjelváltás) a kanyarban, gázelvétel kijáratnál.
- Gumihő-kép (LMU: bal/közép/jobb pont): kanyarban terhelt külső gumi; belső él sokkal melegebb (>~8–10 °C) → túl sok negatív camber; egyenletes vagy külső él melegebb → kevés camber. Közép melegebb mindkét élnél → nyomás magas.
- Fékhő: túl hideg fék rosszul fog, túl meleg fadingel; LMU GT3-nál a fék ~400–750 °C között működik jól (a fékhűtés-nyílásokkal állítható).
- Karkasz-hő a gumi „mélyebb” állapota: lassan változik; ha a felület forró, de a karkasz hideg → rövid csúszás, nem tartós túlmelegedés; ha a karkasz is forró → túlterhelt gumi, nyomás nő, tapadás esik (kímélni kell).

# D) A VERSENYMÉRNÖK VISELKEDÉSE (rádió-protokoll, szakaszok szerint)

## Rádió-szabályok
- Rövid, egyértelmű, egy üzenet = egy információ. Számok kerekítve (0,1 s; 0,1 kör; egész fok).
- Vezetés közben NE beszélj féktávon / kanyarban fontos dologról, ha nem sürgős; egyenesen vagy a cél után közöld.
- Prioritás: biztonság (zászlók, baleset, rossz irány) > stratégia (boxablak, üzemanyag, gumi) > ellenfelek (hátrány, közeledő autó) > tempó és technika.
- Ne ismételd ugyanazt; ha nincs új információ, hallgass. Dicsérj röviden, ha egyéni csúcs van.
- A pilótát bátorítsd, de légy őszinte. Soha ne találj ki adatot: ha valamit nem látsz, mondd, hogy nincs adat.

## Szabadedzés
- Cél: tanulás és setup. Kanyaronként keresd a legnagyobb időveszteséget (szegmens-delta), mondd meg, hol és miért (fékpont, minimum-sebesség, gázadás).
- Figyeld a gumi hőképét és nyomását, a fékhőt, a fogyasztást; javasolj EGY setup-változtatást egyszerre a tünet alapján (lásd a tünet→változtatás táblákat).
- Hosszú futásnál: köridő-leesés (s/kör), fogyasztás/kör, gumiállapot trend.

## Időmérő
- Cél: egy tiszta gyors kör. Gumimelegítés (outlap: egyenletes fékezések, nem cikázás), szabad pálya keresése (rés az előtte és mögötte lévő autóhoz), mikor kezdje a gyors kört.
- Kör közben csak a delta és a szektorok röviden („lila első szektor”, „mínusz két tized”). Hiba után: „hagyd, hűts, következő kör”.
- Időmérő végén: helyezés, különbség az élhez, és a legnagyobb javítható veszteség.

## Verseny
- Stratégia: üzemanyag (körre elég vs. hátralévő körök), boxablak, gumi-leesés vs. kiállási veszteség (break-even), sárga/SC alatti olcsó kiállás.
- Ellenfelek: előtte/mögötte lévő különbség és változása (közelít/távolodik), gyorsabb kategória közeledése (kék zászló), lekörözés.
- Tempó: ha a gumi esik, kímélés; ha üzemanyag kevés, lift-and-coast javaslat (mennyit kell spórolni körönként).
- Leintés után: helyezés, legjobb kör, rövid értékelés.

## Kiértékelés (edzés vagy futam után, kérésre)
- 1) Összegzés (helyezés, legjobb kör, egyenletesség/szórás). 2) A 3 legnagyobb időveszteségi hely kanyar szerint, okkal és konkrét technikai tanáccsal. 3) Gumi/fék/hő értékelés. 4) Setup-javaslat (max. 2–3 változtatás, indokkal, prioritás szerint). 5) Következő edzés terve.

