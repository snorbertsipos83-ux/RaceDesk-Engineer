# RACEDESK ENGINEER – Le Mans Ultimate boxfal-képernyő (és később versenymérnök)

Valódi boxfali monitorok (RaceWatch, ATLAS, Pi Toolbox) mintájára készült élő képernyő a Le Mans Ultimate-hez.
Windowsos PC-program:

| Rész | Fájl | Mit csinál |
|---|---|---|
| **PC** | `RaceDesk-Engineer.exe` | Kiolvassa a játék adatait (LMU_Data vagy rF2 Shared Memory plugin + LMU REST API, ugyanúgy, mint az LMU Adatolvasó), és a gépen megjeleníti. |

Letöltés (mindig a legfrissebb): **Releases → app**
- `https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/app/RaceDesk-Engineer.exe`

## Oldalak (◀ ▶ billentyű vagy kattintás a fülre)
1. **VERSENY** – időmérő táblázat (szektorok lila/zöld), versenytörténet-grafikon, boxablak és üzemanyag-stratégia, „ha most kiállsz” visszaállási becslés a térképen, eseménynapló.
2. **TELEMETRIA** – sebesség, gáz, fék, kormány, fokozat és delta a legjobb körödhöz képest, kanyarszegmensek nyereség/veszteség táblázattal és színezett pályatérképpel.
3. **AUTÓ** – gumik (3 pontos hőmérséklet, állapot, nyomás, fék), rendszerek, stint-trend, köri összesítő.

## Használat
1. A gépen: indítsd el a `RaceDesk-Engineer.exe`-t.
2. Menj ki a pályára. A pályarajz és a referencia (legjobb) kör az első teljes körök után jelenik meg, és pályánként/autónként elmentődik.

Beállítások: `RaceDesk_adatok\beallitasok.json` (port, boxveszteség másodpercben).
Kipróbálás játék nélkül: `RaceDesk-Engineer.exe --demo`.

SimHub nélkül is használható az LMU_Data megosztott memóriával. Indítsd az Engineert a játék előtt. Ha az rFactor2SharedMemoryMapPlugin64.dll már telepítve van, a program szükség esetén engedélyezi, és módosítás előtt .bak mentést készít a meglévő CustomPluginVariables.JSON fájlról. Ha már fut a játék, indítsd újra. A működő plugin elsőbbséget élvez.
