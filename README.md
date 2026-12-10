# RACEDESK ENGINEER – Le Mans Ultimate boxfal-képernyő (és később versenymérnök)

Valódi boxfali monitorok (RaceWatch, ATLAS, Pi Toolbox) mintájára készült élő képernyő a Le Mans Ultimate-hez.
Három rész:

| Rész | Fájl | Mit csinál |
|---|---|---|
| **PC** | `RaceDesk-Engineer.exe` | Kiolvassa a játék adatait (rF2 Shared Memory plugin + LMU REST API, ugyanúgy, mint az LMU Adatolvasó), és a helyi hálózaton továbbküldi. |
| **Android / Google TV** | `RaceDesk-Engineer.apk` | Tévén és androidos telefonon: megkeresi a gépet, és teljes képernyőn mutatja a boxfal-képernyőt. |
| **iPhone** | `RaceDesk-Engineer.ipa` | Ugyanez iPhone-on (Sideloadlyval telepíthető). |

Letöltés (mindig a legfrissebb): **Releases → app**
- `https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/app/RaceDesk-Engineer.exe`
- `https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/app/RaceDesk-Engineer.apk`
- `https://github.com/snorbertsipos83-ux/RaceDesk-Engineer/releases/download/app/RaceDesk-Engineer.ipa`

## Oldalak (távirányító ◀ ▶, telefonon húzás vagy koppintás a fülre)
1. **VERSENY** – időmérő táblázat (szektorok lila/zöld), versenytörténet-grafikon, boxablak és üzemanyag-stratégia, „ha most kiállsz” visszaállási becslés a térképen, eseménynapló.
2. **TELEMETRIA** – sebesség, gáz, fék, kormány, fokozat és delta a legjobb körödhöz képest, kanyarszegmensek nyereség/veszteség táblázattal és színezett pályatérképpel.
3. **AUTÓ** – gumik (3 pontos hőmérséklet, állapot, nyomás, fék), rendszerek, stint-trend, köri összesítő.

## Használat
1. A gépen: indítsd el a `RaceDesk-Engineer.exe`-t (az első indításnál a Windows tűzfal rákérdez → **Engedélyezés, Magánhálózat**).
2. A tévén / telefonon: indítsd el a RaceDesk Engineer appot – magától megtalálja a gépet.
3. Menj ki a pályára. A pályarajz és a referencia (legjobb) kör az első teljes körök után jelenik meg, és pályánként/autónként elmentődik.

Beállítások: `RaceDesk_adatok\beallitasok.json` (port, boxveszteség másodpercben).
Kipróbálás játék nélkül: `RaceDesk-Engineer.exe --demo`.

Előfeltétel: az LMU `Plugins` mappájában az `rFactor2SharedMemoryMapPlugin64.dll` legyen bekapcsolva (a SimHub általában felteszi; az LMU Adatolvasó 1-es menüpontja ellenőrzi és be is kapcsolja).

### Menetrögzítés és visszajátszás

A PC-s program élő LMU-menet közben automatikusan rögzíti a boxfalra küldött adatokat. A fájlok a `RaceDesk_adatok\menetek` mappában készülnek. Egy új pálya, szakasz vagy újraindított menet új fájlt kap. A demó nem készít felvételt. A JSONL fájl minden sora egy időbélyeggel ellátott adatcsomag, így megszakítás után az ép sorok lejátszhatók. Hosszabb meneteknél a fájlok jelentős helyet foglalhatnak.

Visszajátszáshoz zárd be az élő adatküldőt, és indítsd el a programot az alábbi paranccsal (a fájlnevet cseréld a mentés nevére).

```powershell
.\RaceDesk-Engineer.exe --visszajatszas ".\RaceDesk_adatok\menetek\menet.jsonl"
```

Nyisd meg a boxfalat a böngészőben vagy az iPhone-appban. A lejátszás az első kijelző csatlakozásakor indul. A felület külön jelzi a visszajátszást, az elavult élő adatot és a megszakadt kapcsolatot.
