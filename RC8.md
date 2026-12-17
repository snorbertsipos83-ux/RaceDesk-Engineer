# RaceDesk Engineer 3.0.0-rc.8 · Windows

Csomagold ki a teljes ZIP-et egy új, írható mappába. Zárd be a többi RaceDesk-példányt. A stabil változatot nem kell eltávolítanod.

- A Demo.cmd játék és fizetős API nélkül indul.
- Az LMU.cmd élő Le Mans Ultimate teszthez való. A 18770-es helyi portot használja. Az adatokat a Tesztadat mappában tárolja.
- A letöltés nem tartalmaz hangokat, API-kulcsokat, tudástárat vagy saját telemetriát. A meglévő telepített profilból az élő indító átveheti a helyi tudástárat. Ha mindkét API-kulcs, a hangazonosító és a tudástár elérhető, az élő teszt Claude- és ElevenLabs-kreditet használhat. A kulcsokat a program csak memóriában használja. Az elemzéshez adatokat küld a Claude-nak.
- Az RC külön tesztváltozat. Az automatikus stabil frissítést nem módosítja.

## Ívek az RC8-ban

Az Ívek lapon a fehér szaggatott vonal a helyi LMU FASTEST útvonal, a szürke vonalak a játékban tárolt pályaszélek. A szélek nem büntetési határok. Nagyíts rá egy kanyarra. A bejáratnál, középen és a kijáratnál a vizsgált és a mért referenciakör oldalirányú távolságának mediánja látható méterben. A referenciakör a megfelelő összehasonlítható korábbi körök közül kerül ki. Az AI íve eltérhet a te autóddal elérhető leggyorsabb ívtől.

A funkció helyi Steam-telepítést és mentett, pozíciókat tartalmazó köröket igényel. Bizonytalan egyezésnél a program csak a mért íveket mutatja. A ZIP nem tartalmazza a játék fájljait.

## Mit próbálj ki?

1. A Mérnök panelen ellenőrizd az autómodellt és a fix beállítás jelzését. Az azonosításhoz egyező garázsadat kell.
2. Menj legalább három összehasonlítható kört. Az Ívek lapon válassz kanyart. A három fázis a mért sebességminimum előtti 100–30 m, a körülötte lévő 30–30 m és az utána következő 30–130 m. A kijelzés a mért és a referenciakört hasonlítja össze. Gyors kanyarkombinációkban a határok közelítőek. A kormányállás és az ív alapján becsült egyensúlyt a pilóta érzetével együtt értékeld.
3. A profil az azonos pálya és autó korábbi mintáit, valamint a lejátszott tanácsok után mért javulást követi. A javulás önmagában nem bizonyít ok-okozati kapcsolatot.
4. A Return to Garage után a helyi összegzés azonnal olvasható. A részletes Claude-elemzés külön készülhet el. A Start Driving visszakapcsolja a vezetési módot.
5. Ellenőrizd a rövid pályaelhagyási hangot és a pontszámot a rádiónaplóban. A távoli szektorjelzés rövid szűrést kap, a saját veszélyjelzés azonnali.

A fejlesztési ág neve develop/3.0. A stabil main ágra csak külön ellenőrzés után kerüljön változás.
