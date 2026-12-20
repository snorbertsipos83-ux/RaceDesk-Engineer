RaceDesk Engineer 4.0.0 · Windows PC · Le Mans Ultimate
============================================================

Ez külön fejlesztői példány. A telepített 3.0.0 és annak frissítési csatornája változatlan. A teljes ZIP-et új, írható mappába csomagold ki. Ha már van kicsomagolt példányod, onnan indítsd. Egyszerre egy mérnök szóljon.

Indítás
-------

* Demo.cmd – szimulált adatok, külön Demoadat mappa, fizetős szolgáltatás nélkül.
* LMU.cmd – élő helyi mérnök. Az első indítás átmásolja a telepített archivált köröket, a mentett hangokat és a helyi tudástárat. A saját mentések az új Tesztadat mappába kerülnek. A régi archívum külön megmarad. A két archívum ezután külön fejlődik.
* LMU-AI.cmd – azonos tesztadatokkal, a telepített profil beállított hangjával és kulcsaival. A Claude és az ElevenLabs használata kreditet fogyaszthat. A program kérdést, szöveget és összefoglaló adatokat küldhet külső szolgáltatónak. Hiányos beállítások esetén a helyi elemzés marad elérhető.

A két élő mód közötti váltáshoz előbb zárd be a tesztpéldányt. A 18784-es port csak ezen a számítógépen érhető el. A Program almappából ne indítsd közvetlenül az EXE-t. A ZIP nem tartalmaz mentett köröket vagy kulcsokat. Használat után a Tesztadat és a Demoadat mappát ne oszd meg.

A 4.0 edzője és versenymérnöke
------------------------------

* Szabadedzésen a saját mért szakaszaidhoz viszonyít. Legalább három összevethető áthaladás és két ismétlődő eltérés kell egy új feladathoz. Egy másik szektor sárga zászlója nem feltétlenül teszi használhatatlanná a vizsgált kanyart. A boxos és az érvénytelen körök kimaradnak.
* A feladat során a mérési pontok rögzítve maradnak. Egymáshoz közeli kanyaroknál a következő kijárat is számít. Az első három áthaladás mediánját a következő hárommal vetjük össze. A kijelzett cél és a két csoport medián abszolút eltérésének összege közül a nagyobb a döntési küszöb. Ez gyakorlati szűrő, nem statisztikai bizonyíték. Az eltérés nem igazolja a javulás okát.
* A gyakorlatok korábbi eredményei az adott autóhoz és pályaváltozathoz tartoznak. A pontozás módosítja a következő feladat sorrendjét. Bizonytalan vagy rosszabb eredmény után másik gyakorlatot próbálhat a program. Az archívum utólagos kiértékelése nem tanítja a profilt.
* Ha ugyanaz a tapadási tünet két kanyarban is ismétlődik, írd le, hol és mit érzel. Például „A kijáraton tolta az orrát.” Egyező visszajelzés és állítható setup esetén kaphatsz egyetlen, kézzel kipróbálható módosítást. Több egyidejű módosításból a program nem választ győztest. Ellenpróbához térj vissza az eredeti értékre, és menj újra legalább három tiszta kört.
* Időmérőn a mérnök visszafogja az edzésfeladatokat. Futamon állítsd be a még hátralévő kötelező kiállások számát a Verseny és setup fülön. Ha nincs kötelező kiállás, adj meg nullát. Teljesített kötelező kiállás után csökkentsd az értéket. Ellenőrizd a szerver szabályait.
* A futamterv az első kiállás lehetséges köreit vizsgálja, legfeljebb hat kiállással és 300 környi előretekintéssel. A további etapokat egyenletesen osztja el. Azonos szervizidőt, friss gumikat és közel lineáris tempóromlást feltételez. Az első visszatérésnél a visszafogottabb becslés szerint is legalább két másodperc helyet keres. Hiányos adatok, változó idő, semlegesítés vagy bizonytalan hatótáv esetén elmaradhat a javaslat. Az ellenfelek mozgásának becslése változatlan tempót és elmaradó kiállásokat feltételez.
* A mérnök kérdésmezőjében helyben is kérdezhetsz. „Javultam?” „Melyik beállítás?” „Mikor álljak ki?” „Hol veszítek időt?” A késői vezetési tipp elmarad, ha már túl közel a kanyar. Ha hiányzik egy hangfájl, a helyi változatban a tanácsot a képernyőn keresd.

Mit érdemes kipróbálni?
------------------------

1. Az edző Jelentés lapján válaszd ki a mentett menetet. A referencia kanyaronként eltérhet. A pozitív idő veszteség, a negatív nyereség. Az AI-ív támpont, a saját referenciakör mért adat.
2. Szabadedzésen ugyanazzal a beállítással menj legalább három tiszta mért kört. Kanyaronként vizsgáld a bejáratot, a közepét és a kijáratot. A mérnök a visszatérő eltéréseket külön jelzi.
3. Ha a setup állítható, egyszerre egy dolgot változtass. A két egymást követő beállításból három-három összevethető kör kell. Egy sárgás kör egyes tiszta szakaszai használhatók, a teljes kör a beállításpróbába nem számít bele.
4. A boxból az Escape, majd Return to Garage után nézd meg a helyi jelentést. A jelentés TXT-fájlba menthető. A Start Driving visszakapcsolja a vezetési módot.
5. Versenyen a boxkiállás utáni helyezés feltételes becslés. Az előző szerviz idejével és változatlan ellenféltempóval számol. A korábbi és későbbi kiállást egy kör eltéréssel, egyenlő boxköltséggel és lineáris tempóromlással vizsgálja. Hiányzó adat vagy semlegesítés esetén a becslés kimaradhat.
6. Az útfelület nedvessége alapján a következő perc trendjét becsüli. Ebből nem lehet megjósolni, mikor kezd esni. A fényszórójelzés játékbeli határa még mérendő.
7. Ha hiányzik egy sürgős hang, a program elérhető azonos jelentésű mentett változatot keres. Ha az sem használható, aktív hang mellett hangjelzést és rövid feliratot adhat. Némításkor csendben marad.
8. A Rádiómemória fülön ellenőrizheted a kiemelt helyi hangok lefedettségét. Az LMU-AI módban a hiányzó mondatokat külön jóváhagyással, ElevenLabs-kreditért előre elkészítheted.
9. Az egyéni profil a helyi archívumban tárolja az összehasonlítható mintákat. A szakirodalmi kivonatból a kérdéshez kapcsolódó részeket választja ki. A nyers szabad szövegben ne adj meg bizalmas adatot.

Fejlesztői korlátok
--------------------

Az előrejelzések modellbecslések, bizonytalanság esetén további körök kellenek. A program nem írja át a játék beállításait. A teljes élő futam, az online elemzés, az új hangok és a hosszú távú fejlődés külön ellenőrzést igényel. Ezt a verziót nem kapja meg a stabil automatikus frissítő.

Magyar köridőhangok
--------------------

A teljes készlet 120 újrafelhasználható hangból áll. A nagyobb számokat a százasok és a 0–99 közötti értékek összeillesztésével mondja ki. A hiányzó hangok előkészítéséhez a fejlesztői mappában a hangkeszites.py használható. A --generate kapcsoló fizetős ElevenLabs-hívásokat indít a telepített profil beállításaival, csak a hiányzó részekre. A személyes hangok a Tesztadat mappában maradnak. Helyi módban hiányos készletnél a program a meglévő számjegyekre vált. Ilyenkor a hátrány vagy a mértékegység elmaradhat.
