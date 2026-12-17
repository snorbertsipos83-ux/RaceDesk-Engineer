# RaceDesk Engineer 3.0 · fejlesztési napló

A 3.0.0-rc.6 helyi PC-s tesztverzió. Az RC1 referenciája a 1053852 commit. A 2.1-es kiindulópont a 62c50de commit. A main ág kiadási folyamata változatlan.

## RC6 · visszatérés a garázsba

Az LMU-ban a Return to Garage után az autó álló helyzete, a box és a garázshely jelzése, valamint a vezetőnézet elhagyása együtt indítja a jelentés módot. A jelzéseknek 0,75 másodpercig fenn kell állniuk. A program nem olvassa a kiválasztott menüfület. A Start Driving után a játék vezetésjelzése visszakapcsolja az adott szakasz üzemmódját.

A Mérnök panelen az új etap mért köreinek száma, az etap legjobb ideje és a kategória legjobb edzésidejéhez viszonyított eltérés látható. A puszta boxmegállás és az üres garázslátogatás nem indít Claude-kérést. Legalább egy érvényes, boxon kívüli mért kör után az engedélyezett Claude automatikusan készíthet részletes kiértékelést, ami kreditet használ. A leintés és a kézi kérés külön megmaradt.

## RC5 · rádiópróba

- Boxkérés után vond vissza a kérést. Fél másodpercnyi folyamatos törlés után várható a nyugtázás. A boxba érkezés önmagában nem törlés.
- Az azonos autóra érkező két lassulásjelzést összevonjuk. A megállás és egy másik autó külön veszély lehet.
- A saját szektor rövid sárga bemondása a szektorszámot tartalmazza. A teljes utasítás a kijelzőn marad. A már megszűnt sárgát nem indítjuk el utólag.
- A köridőkülönbséget magyarul másodpercben és tizedben hallod. A megpördülésjelzés kontakt után legfeljebb négy másodpercig várhat a lejátszásra.

## RC4 · élő próba

- Azonos szövegű edzői tanács után három kör szünet. A köridő után legalább 0,8 másodperc teljen el az új edzői mondatig. A veszélyjelzés továbbra is elsőbbséget élvez.
- Magyar ElevenLabs köridő például „Egy ötven, hat-hét-négy. Új legjobb kör!” A demóban hiányzó hangrészlet esetén a korábbi teljes hang is megszólalhat.
- Kérj boxkiállást, majd vond vissza. A kérés nyugtázása csak a játéktól érkező kérésre vonatkozik. A szerelők készenlétét nem igazolja.
- Fényszórópróba sötétben. A saját becsléshez kikapcsolt lámpa, 30 km/h vagy gyorsabb haladás és legalább három másodperc kell. Más autók világítása önmagában nem elég. Külön figyelj a játék saját felszólítására és a lámpa felkapcsolására.
- A pedálok együttes használatát a szűrt minták arányaként látod. A hosszabb szünetről csak akkor adunk tanácsot, ha a két pedál közötti idő és a gurulási távolság is nőtt, és idővesztést mértünk.

## RC6 · használat

A RaceDesk-3.0-RC6 mappában a Demo.cmd játék nélkül indít, az LMU.cmd később az élő játékhoz való. Egyszerre csak az egyik fusson. A tesztpéldány a saját Tesztadat mappáját, a helyi 18768-as portot és a korábban elkészült hangokat használja. A demó offline marad. Az LMU.cmd a RACEDESK_LIVE_PROFILE változóval adja át a telepített profil mappáját. A Claude és az ElevenLabs használatához mindkét kulcs, a mérnökhang azonosítója és a külön tesztmappában a tudasbazis.md szükséges. A kulcsokat a tesztpéldány csak memóriában használja. A Claude a szakirodalmi kivonatot és az elemzéshez összeállított adatokat is megkapja. Az ElevenLabs szükség esetén új hangot készít. Az élő használat kreditet fogyaszthat. A Rádiómemória lap a helyi konfigurációt jelzi. Az automatikus frissítés és az induláskori tömeges hangkészítés le van tiltva. A telepített program és az RC1 külön marad.

1. A PC-n a Mérnök panel 3.0 gombjával nyisd meg az elemzőt.
2. A felső listán válaszd ki a Watkins Glen-i szabadedzést. A Vezetői profil mutatja a beavatkozásokat. Az S jelű számok az elemzési szakaszokat jelölik. A T jelű számok az ismert kanyarokra utalnak. Az edző a legközelebbi minimumhoz, legfeljebb 180 m-re rendeli a mintát. Az ABS és TC működése önmagában nem vezetési hiba.
3. Élő próbán az Áttekintés mutatja az ellenőrzött autójeleket, az új minták és a REST-kérések számát. A P95 az adatfeldolgozás idejének 95. percentilise két másodperces ablakban. Nem a játék FPS-e vagy a rádió késése. A performance.jsonl félpercenként gyűjt mintákat 2 MB-ig.
4. A Verseny és setup lap az LMU-ban kijelölt pilótát, gumikat és beállításokat mutatja, ha a játék ezeket megadja. A tervezett pilóta neve az elemzőablakban adható meg. A program csak olvassa a játékot. A frissítés gomb új állapotot kér. A mentett setupok neveit csak külön kérésre tölti le.
5. A végső kiállásnál a modell a tankolást és az energiapótlást az aktuális fogyasztási becsléssel számolja. A párhuzamos munkák közül a leghosszabbat a soros műveletek összegével veti össze. A javítás megtérülése azt mutatja, körönként mennyit kell gyorsulni a töltéshez képesti többletidő ledolgozásához. Ezek becslések. A játék által jelzett idő és a korábban mért állásidő külön adat.

## Mérések és korlátok

- Az RC2-re tervezett adatolvasási változások az RC3 részei. Az rF2 puffer változó verziószámú másolatai kiesnek. Az LMU játékosblokkban két egyező olvasás mellett azonos autót, körszámot és legfeljebb 0,25 mp időkülönbséget követelünk meg. Ez nem a játék natív zárolásának használata. Az elavult mintákból nem számolunk új ABS/TC-időt.
- A normál olvasási cél 30 Hz, a kijelzőé 10 Hz. A 60 Hz-hez előbb élő mérés szükséges. A poller szimulációja 60 másodperc alatt 12 helyi kérést végzett érvényes memóriaadat és eseménymentes pályamenet mellett. Boxban, adathiánynál és ütközéskor a szám magasabb lehet.
- A PC demófeldolgozásán két-két futásban, futásonként 50 bemelegítő és 600 mért mintán a medián RC1-nél 0,696 és 0,702 ms, RC3-nál 0,704 és 0,711 ms volt. A mérés csak a feldolgozót érintette, játék, hálózat és hang nélkül.
- Az opcionális `python tests/replay_systems.py export.duckdb archivum/systems-79.json` új fájlt készít az ABS- és TC-jelekhez. A 79 helyére a menet azonosítója kerül. A program két egyező időt, pályahosszt és egyértelmű körpárosítást ellenőriz. Az export mintavételét a csatornatáblából olvassa, a pályatávolság felbontása korlátozza az esemény helyét. A tesztpéldányban ez a Watkins Glen-i két körhöz elkészült.
- Élőben még ellenőrizni kell a különböző autók adatérvényességét, az időzítést, a memóriaolvasás és a telemetria ütemét, a boxműveletek tényleges párhuzamosságát és a rádiót. A külön HUD-szerkesztő későbbi terv.

## Az első mérföldkő

- Az utolsó körös üzemanyagriasztás és a versenyképernyő a közös boxtervből dolgozik. Az ismeretlen idő nem válik 99 hátralévő körré. Az elavult boxutasítást a lejátszó is szűri.
- A P billentyű vagy a bal felső RaceDesk gomb nyitja a pilótanézetet. Esc bezárja. A sárga szektor elsőbbséget kap a zöld összjelzéssel szemben.
- A mérnöki elemzés Pályaismeret lapján a 20 helyszín és 41 csomagazonosító katalógusából látható az illeszkedő helyszín. Bizonytalan változatnál nincs automatikus hozzárendelés.
- Az új LMU-nyomok opcionális edgeD, edge és lateral adatot kapnak a nyers állásadatból. A régi mentések olvashatók. A 10 méteres cellák szélessége a két oldalon, körönként mediánnal összesített távolságok összege. Egyetlen oldalból nem készül teljes szélesség.
- A kiválasztott referencia vezetett ívének becsült görbülete a padlógázas szakaszokon is mérhető. A mért ív nem hivatalos pályarajz. A kanyaronkénti összehasonlítás továbbra is a sebességminimumokat használja.
- A körök összevetése azonos setupazonosítóra és szűkebb feltételekre támaszkodik. Két ismeretlen azonosító még nem igazolja az egyezést. A 450 méteren belüli következő kanyar időnyeresége mérsékelheti az elsőre javasolt beavatkozást.
- Az ellenfelek tempója legfeljebb öt kör mediánja. A kiállási becslés a legutóbbi mért kiszolgálást is felhasználja, ha van adat.
- A rádiójelentés külön méri a lejátszás indítását és a szintetizátorhoz küldött kérést. Az indítás nem igazolja a hangszórón hallott időpontot.

## Ellenőrzés a repó gyökeréből

```powershell
python -B -m unittest discover -s tests
node tests/radio.cjs
```

A replay_edges.py opcionális, csak olvasó ellenőrző eszköz. Az exportot előbb ki kell bontani. A második argumentum a játékban mért körhossz méterben. A teszt DuckDB-t, a megjelenítés Playwrightot és Edge-et igényel. A PC-s alkalmazás nem kapott új függőséget.

```powershell
python -B tests/replay_edges.py watkins2112.duckdb 5452 | node tests/alpha_ui.cjs
```

A Watkins Glen-i mentésben 7316 minta, négy teljes kör, 546 cella, 95 kétoldali és 43 mindkét oldalon ismételt mérés volt. A mentés és a hangok nem részei a repónak.

## RC1 használata

A külön tesztmappában a Demo.cmd a játék nélkül indítható példány. A főképernyőn P nyitja a pilótanézetet, az Overlay külön ablakba teszi. A Mérnök panel 3.0 gombja nyitja az elemzőt. A felső listából válassz korábbi menetet. A mentett körök nem küldenek utasítást az élő rádióra.

- **Ívek és fékpontok** · Válassz kört és nagyíts rá a kanyarra. A referencia egy másik összevethető kör, ha van ilyen. A leggyorsabb saját kör is összevethető egy lassabbal. A szakaszokból összerakott elméleti idő nem garantált köridő.
- **Vezetői profil és Jelentés** · A fékpontok szórása és a kijárati veszteség segít kijelölni a következő gyakorlatot. A jelentés szövegként menthető.
- **Verseny és setup** · A korábbi, normál és későbbi kiállást a hatótáv, a forgalom és a rendelkezésre álló gumiminták alapján érdemes összevetni. A még kötelező kiállások számát kézzel állítsd be és a teljesített kiállás után módosítsd. Az ismeretlen érték nem jelent nullát.
- **Pályaismeret** · Az új mérések játékonként és pályaváltozatonként gyűlnek. A régi LMU-exporthoz a replay_edges.py végén megadható a `--output archivum/edges-79.json` kapcsoló, ahol 79 az adott menet azonosítója. Csak az adott menet saját exportját használd. A kiegészítést a program legalább két egyező köridő és legfeljebb 15 méter hosszeltérés esetén használja, ha a környomokból hiányoznak a pályaszélek.
- **Rádiómemória** · A tesztpéldány helyi hangokkal működik. A némított böngészőteszt az MP3-ak dekódolását vizsgálja. A beszéd érthetőségét és a tényleges késést játék közben kell ellenőrizni.

A tesztmappa személyes telemetriát és hangokat tartalmaz. Ne tedd közzé. Az opcionális [Lovely Track Data](https://github.com/Lovely-Sim-Racing/lovely-track-data/tree/main/data/lmu) helyi kivonata külön adatfájl, nem a terjesztett program része. A név és hossz szerinti szűrés nem igazolja az összes pályaváltozatot.

## Kiadás előtt

Az LMU.cmd a külön tesztpéldány élő indítója. Előtte zárd be a demót. Edzésen, időmérőn és futamon ellenőrizendő a jelzések megjelenése, sorrendje és hallható késése, a boxkiállás és az élő térkép. A 41 pályaazonosítóhoz a rajtvonalak, a szektorok és a kanyarnevek egyenkénti hitelesítése még hiányos. A helyi frissítési próba nem helyettesíti a tényleges kiadási tesztet.
