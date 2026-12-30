# RACEDESK ENGINEER – Le Mans Ultimate boxfal-képernyő (és később versenymérnök)

Valódi boxfali monitorok (RaceWatch, ATLAS, Pi Toolbox) mintájára készült élő képernyő a Le Mans Ultimate-hez.
Windowsos PC-program:

| Rész | Fájl | Mit csinál |
|---|---|---|
| **PC** | `RaceDesk-Engineer.exe` | Kiolvassa a játék adatait (rF2 Shared Memory plugin + LMU REST API, ugyanúgy, mint az LMU Adatolvasó), és a gépen megjeleníti. |

Letöltés (mindig a legfrissebb): **Releases → app**
- `https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/app/RaceDesk-Engineer.exe`

## Rajtszám és stratégia (4.0.21)

- Az LMU élő rajtlistája adja a saját rajtszámot. Ha nincs biztos adat, a rádió kihagyja a festésen szereplő számot. Régi kézi beállítás esetén a `sajat_rajtszam` tartalékérték marad.
- Ha a szerver is hibás számot küld, a **Beállítások → Játék és autó → Rajtszám erre a menetre** mezőben adj meg egy számot 1 és 999 között, majd válaszd a **Mentés** gombot. Az **Automatikus** gomb vagy egy új menet törli ezt a felülbírálást.
- Az **Edző → Verseny és setup** oldalon adhatod meg a hátralévő kötelező kiállásokat. Egy teljesített kötelező kiállás után csökkentsd a számot.
- A visszaállási hely becsléséhez zöld zászló, köridő, boxveszteség és mért kiszolgálás kell. Ismeretlen tankméretnél az újratöltést igénylő terv bizonytalan.
- A guminyomás-próba három összevethető, száraz kör adataira épül. A megfelelő kerék mért nyomásának mediánja kPa-ban jelenik meg, ha rendelkezésre áll.

## Oldalak (◀ ▶ billentyű vagy kattintás a fülre)
1. **VERSENY** – időmérő táblázat (szektorok lila/zöld), versenytörténet-grafikon, boxablak és üzemanyag-stratégia, „ha most kiállsz” visszaállási becslés a térképen, eseménynapló.
2. **TELEMETRIA** – sebesség, gáz, fék, kormány, fokozat és delta a legjobb körödhöz képest, kanyarszegmensek nyereség/veszteség táblázattal és színezett pályatérképpel.
3. **AUTÓ** – gumik (3 pontos hőmérséklet, állapot, nyomás, fék), rendszerek, stint-trend, köri összesítő.

## Használat
1. A gépen: indítsd el a `RaceDesk-Engineer.exe`-t.
2. Menj ki a pályára. A pályarajz és a referencia (legjobb) kör az első teljes körök után jelenik meg, és pályánként/autónként elmentődik.

Beállítások: `RaceDesk_adatok\beallitasok.json` (port, boxveszteség másodpercben).
Kipróbálás játék nélkül: `RaceDesk-Engineer.exe --demo`.

Előfeltétel: az LMU `Plugins` mappájában az `rFactor2SharedMemoryMapPlugin64.dll` legyen bekapcsolva (a SimHub általában felteszi; az LMU Adatolvasó 1-es menüpontja ellenőrzi és be is kapcsolja).
