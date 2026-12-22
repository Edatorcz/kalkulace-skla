# Kalkulace skla (Sklova)

Desktopová aplikace pro rychlou cenovou kalkulaci sklenářských zakázek – přepis původní
aplikace **SklovaCalculator** (C# / WPF / .NET Framework 4.8, databáze MS Access) do
**Pythonu + Qt (PySide6)** s novým vzhledem. Všechny funkce původní aplikace zůstaly zachovány.

Světlý a tmavý režim – přepínač vpravo nahoře (volba se pamatuje, poprvé podle nastavení Windows).

## Instalace (pro uživatele)

Stáhněte z [Releases](../../releases) soubor **`KalkulaceSkla-Setup-X.Y.Z.exe`** a spusťte ho.
Instalátor obsahuje vše potřebné – Python ani žádné knihovny se nestahují. Instalace nevyžaduje
práva správce.

- Nastavení (`config.ini`) a databáze ceníků se při prvním spuštění vytvoří v
  `%APPDATA%\KalkulaceSkla` – při aktualizaci programu se ceníky zachovají.
- Zakázkové listy (PDF) se ukládají do `Dokumenty\Zakázkové Listy`.
- K dispozici je i **přenosná verze** (`KalkulaceSkla-portable-X.Y.Z.zip`) – vše se ukládá
  vedle programu, vhodné na flash disk.

Aktualizace: nová verze se nainstaluje přes starou – instalátor nejdřív smaže programové soubory
předchozí verze (aby nezůstaly nepoužívané knihovny) a běžící aplikaci zavře. Ceníky, nastavení
a zakázkové listy zůstávají.

Instalátor i přenosnou verzi sestavuje automaticky GitHub Actions
(`.github/workflows/build-windows.yml`) při každém pushi; nové vydání vznikne publikováním
Release na GitHubu – instalátor se k němu přiloží automaticky (verze se bere z `sklova/__init__.py`).

## Spuštění ze zdrojových kódů (pro vývoj)

Potřebujete Python 3.10 nebo novější. Na Windows stačí `spustit.bat`, ručně:

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Lokální sestavení instalátoru: `pip install pyinstaller`,
`pyinstaller --noconfirm packaging/KalkulaceSkla.spec` a pak Inno Setup
`ISCC packaging\installer.iss`.

## Funkce

| Funkce | Původní aplikace | Nová verze |
|---|---|---|
| Ceník materiálů, úkonů a vrstvených skel | záložky s tabulkami | záložky + vyhledávání a filtr kategorií |
| Přidání skla do zakázky – plochou v m² nebo stranami A–D v cm | okno „Přidání materiálu“ | dialog s náhledem tabule |
| **Nepravidelné tvary** – kruh/elipsa, trojúhelník, lichoběžník, šikmý lichoběžník, zkosený roh, oblouk nahoře, vlastní tvar nakreslený do mřížky; automaticky plocha, obvod, délky stran a opsaný obdélník, účtování podle opsaného obdélníku nebo skutečné plochy | jen příplatek „Nepravidelný tvar“ za m² | ✓ nové |
| Úkony ke kusu skla (řezání, nepravidelný tvar, kalení + úkony z ceníku) | okno „AddOperation“ | dialog s vyhledáváním |
| Zadání množství, úkony v mm se zadávají v cm | okno „CountAdder“ | dialog s průběžnou cenou |
| Opracování hran po stranách, „všechny strany“ | okno „HranoHrátky“ (jen A–D) | klikací nákres – u libovolného tvaru, každá strana zvlášť (i oblouk) |
| Vrstvená skla: „+ Vrstva“, „+ Kopie první vrstvy“, cena práce podle plochy | ✓ | ✓ |
| Změna materiálu u kusu (přepočet řezání/tvaru/kalení) | ✓ | ✓ |
| Počet kusů položky, odebrání kusu, smazání celé zakázky | ✓ | ✓ (s potvrzením) |
| Minimální cena 50 Kč/kus, min. 50 Kč za řezání, dorovnání opracování hran na 50 Kč | ✓ | ✓ |
| CONEX – řezání se účtuje dvakrát | ✓ | ✓ |
| Sazby DPH (výběr, přidání, smazání), součty bez DPH / DPH / s DPH | ✓ | ✓ |
| Barva položky (podbarvení karty v zakázce i řádků v zakázkovém listu) | – | ✓ nové |
| Export zakázkového listu do PDF (A6 – na výšku nebo na šířku, volba vedle tlačítka exportu), číslování 1, 2, 3… nebo datem, složka po letech, automatické otevření | QuestPDF | ReportLab |
| **Rozpracované zakázky** – víc zakázek otevřených v záložkách, uložení pod názvem (Ctrl+S), stránka s náhledy uložených zakázek (Ctrl+O), přejmenování, smazání, dotaz na neuložené změny, otevřené záložky se obnoví při dalším spuštění | – | ✓ nové |
| **Barevné záložky** – záložka přebírá barvu položky, nebo jde obarvit ručně (pravé tlačítko na záložce) | – | ✓ nové |
| **Víc oken** – zakázku jde otevřít ve zvláštním okně (pravé tlačítko na záložce, „Otevřít v novém okně“ na stránce zakázek, Ctrl+N) | – | ✓ nové |
| **Přiblížení** – A− / A+ vpravo nahoře, 80–200 %, Ctrl + / Ctrl − / Ctrl 0, pamatuje si nastavení | – | ✓ nové |
| **Zaoblené rohy** – u předvolených tvarů rádius (mm) pro všechny rohy nebo každý zvlášť | – | ✓ nové |
| **Vlastní tvar z oblouků** – rovné i obloukové strany (ven/dovnitř), rádius v každém rohu, přichycení k vodorovné/svislé, Shift = po 15°, bod zadaný délkou a směrem, vložení a mazání bodů | – | ✓ nové |
| **Záloha při pádu** – otevřené zakázky se průběžně zálohují (2 s po změně, nejpozději každých 30 s) do složky „Obnova“; po pádu aplikace nabídne při dalším spuštění jejich obnovení. Chyby se zapisují do `chyby.log` | – | ✓ nové |
| **Nové tvary** – půlkruh / půlelipsa, L tvar, U tvar; rozměry se zadávají jako strany A, B, C… podle nákresu; zrcadlení tvaru (v přidání skla i v kartě) | – | ✓ nové |
| **Malá skla** – u kusů do 0,05 m² platí minimum 50 Kč na celou položku (ne na kus), vedle je vidět spočítaná cena; plocha za kus i celkem | – | ✓ nové |
| **Zaokrouhlení** – cena bez DPH na celé Kč, DPH z ní; nezaokrouhlená cena zůstává vidět (i v PDF) | – | ✓ nové |
| **Úkony** – výběr víc úkonů naráz, úprava množství a ceny přidaného úkonu, Zrušit vrátí změny (i u hran) | – | ✓ nové |
| **Rychlé zadávání** – na vybraném materiálu rovnou psát rozměr, Enter = přidat; počet kusů jde napsat | – | ✓ nové |
| **Kategorie Rámování a Autozrcátka** v ceníku materiálů | – | ✓ nové |
| **Zakázkové listy** – přehled vystavených listů (hledání, filtr podle roku), otevření PDF, **úprava** (zakázka se načte zpět a list se uloží pod stejným číslem), smazání do Koše | – | ✓ nové |
| **Přenos dat mezi počítači** – export ceníků, zakázkových listů, nastavení a rozpracované zakázky do souboru `.sklova`; import s výběrem po položkách, zobrazením rozdílů (např. „Kč/m² 550 → 599“), listy do složky „Importováno …“; soubor jde otevřít dvojklikem | – | ✓ nové |
| Úprava ceníků materiálů, úkonů a vrstvení (neuložené změny zvýrazněné žlutě) | ✓ (pořadí číslem) | ✓ + barvy řádků, pořadí přetažením |
| Kalkulačka kruhu/elipsy (plocha, plocha s přídavkem, obdélník k nařezání, obvod) | panel v hlavním okně | samostatný dialog s nákresem |

Vzhled: světlý a tmavý režim (přepínač vpravo nahoře).

Nepravidelné tvary: při přidání skla vyberete tvar a vyplníte rozměry stran – plocha, obvod, opsaný obdélník i orientační cena se spočítají hned.

Nápověda: při prvním spuštění se zobrazí krátký průvodce (7 kroků), znovu ho otevře tlačítko **Nápověda** vpravo nahoře.

Zkratky: **Ctrl+F** hledat materiál, **Ctrl+P** export do PDF.

## Nastavení – `config.ini`

| Klíč | Význam |
|---|---|
| `DatabaseSource` | cesta k databázi (výchozí `data/sklova.db`) |
| `OrderListSaveFolder` | kam ukládat zakázkové listy |
| `GenerateYearFolder` | podsložka pro každý rok |
| `GenerateNumberFromLast` | `true` = čísla 1, 2, 3…; `false` = datum a čas |
| `OpenAfterGenerate` | otevřít PDF po vytvoření |
| `Location` | text v hlavičce zakázkového listu |

## Databáze

Repozitář obsahuje **ukázkovou databázi s vymyšlenými cenami**. Vlastní ceník nahrajete přes úpravu ceníků v aplikaci, importem souboru `.sklova` nebo převodem z původní databáze.

Původní `Sklova.mdb` (Access, vyžadoval 32bitový ovladač Jet OLEDB) byl převeden do SQLite
(`data/sklova.db`) se stejnými tabulkami: `Material`, `Operation`, `PriceChanger`, `LayersWork`.
Novější ceník ze starého programu převedete znovu:

```bash
python tools/import_mdb.py "cesta\k\Sklova.mdb"
```

(Na Windows je potřeba `pip install pyodbc` a ovladač Microsoft Access Database Engine; heslo databáze se zadává v proměnné prostředí `SKLOVA_MDB_PASSWORD`.)

## Struktura projektu

```
run.py                  spuštění aplikace
sklova/domain.py        výpočty cen (1:1 podle původní aplikace)
sklova/database.py      SQLite – ceníky
sklova/pdf_export.py    zakázkový list do PDF
sklova/config.py        načtení config.ini
sklova/ui/              okna a dialogy (PySide6)
tools/import_mdb.py     převod Access → SQLite
tests/                  testy výpočtů (pytest)
```

Testy: `pip install pytest` a `python -m pytest`.

## Rozdíly oproti originálu

- Neplatný znak v číselném poli se jen zvýrazní (místo vyskakovacího okna a mazání znaku).
  Přijímá se desetinná čárka i tečka.
- Opravena chyba: při změně materiálu se cena „Dorovnání opracování hran“ přepsala cenou
  nepravidelného tvaru (oba úkony měly v originále interní ID 0).
- Ceny se všude zobrazují zaokrouhlené na haléře.

## Autoři

Původní aplikace: Miloslav Drahokoupil. Přepis do Pythonu: 2026.
Písmo DejaVu Sans (v PDF) – licence v `assets/fonts/LICENSE-DejaVu.txt`.
