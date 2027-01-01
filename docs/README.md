# Plánování služeb lékařů

Konzolová aplikace, která paralelně hledá přípustné rozpisy denních a nočních služeb.

## Spuštění

Potřebujete **Python 3.10 nebo novější**, žádné další knihovny. Ve složce s programem spusťte:

```
python main.py
```

Po spuštění se nic nepočítá, aplikace čeká na příkazy.

## Rychlý start

Uložte do složky s programem soubor `vo1.json`:

```json
{
  "period": {"from": "2027-01-04", "length": 2},
  "shifts": ["day", "night"],
  "doctors": ["Adam", "Barbora"],
  "staffing": {"day": 1, "night": 1},
  "rules": [{"type": "max_shifts", "doctor": "*", "count": 1, "per": "day"}]
}
```

Potom zadejte:

```
> load vo1.json
> start
> show 1
> save rozpisy.csv
> exit
```

## Příkazy

| Příkaz | Co udělá |
|---|---|
| `template <soubor>` | vytvoří prázdnou šablonu zadání |
| `load <soubor>` | načte a zkontroluje zadání |
| `start [procesy] [limit N] [timeout S]` | spustí výpočet |
| `status` | ukáže stav výpočtu a jednotlivých procesů |
| `pause` / `resume` | pozastaví / obnoví výpočet |
| `stop` | ukončí výpočet, nalezené rozpisy zůstanou |
| `restart` | spustí výpočet znovu od začátku |
| `set timeout <S>` | změní časový limit za běhu, `0` ho zruší |
| `show <číslo>` | zobrazí rozpis |
| `save <soubor> [číslo]` | uloží do CSV všechny rozpisy, nebo jen jeden |
| `exit` | ukončí aplikaci včetně všech procesů |

Příklady spuštění:

```
start                  všechna řešení, tolik procesů, kolik má počítač jader
start 4 limit 10       4 procesy, skončí po 10 rozpisech
start 4 timeout 30     4 procesy, skončí nejpozději po 30 sekundách
```

Během výpočtu se nad řádkem pro příkazy každou sekundu obnovuje stručný stav. Psát příkazy můžete dál.

## Zadání

Nejjednodušší je začít příkazem `template nemocnice.json` a šablonu vyplnit. **Nepoužitá pravidla a nepotřebné nepovinné klíče smažte**, jinak soubor nepůjde načíst.

| Pravidlo | Význam |
|---|---|
| `max_shifts`, `min_shifts` | nejvýše / alespoň tolik služeb za den, týden, období |
| `unavailability` | lékař nemůže v určité dny v týdnu |
| `absence` | dovolená nebo jiná nepřítomnost od data |
| `only_shift` | jen denní, nebo jen noční služby |
| `forbid_after` | například po noční nesmí následující den denní |
| `max_consecutive_days` | nejvýše tolik dní v řadě |
| `min_certified` | kolik lékařů s atestací musí být na směně |
| `together` | s kým lékař smí, nebo nesmí sloužit |

**Když se požadavky změní během výpočtu:** `stop`, upravit soubor, `load`, `start`.

## Všechny klíče konfiguračního JSON

JSON nepodporuje komentáře. Jiné klíče než ty níže nepoužívejte.

### Hlavní klíče

| Klíč | Povinný | Hodnota |
|---|---|---|
| `period` | ano | plánované období |
| `period.from` | ano | první den, `"RRRR-MM-DD"` |
| `period.length` | ano | počet dní, alespoň 1 |
| `shifts` | ano | seznam směn v pořadí během dne, např. `["day", "night"]` |
| `doctors` | ano | seznam lékařů: text (ID i jméno zároveň), nebo objekt |
| `doctors[].id` | ano v objektu | jedinečné ID (text, ne `"*"`) |
| `doctors[].name` | ano v objektu | jméno, může se opakovat |
| `staffing` | ano | počet lékařů pro každou směnu ze `shifts` |
| `rules` | ano | seznam pravidel, může být `[]` |
| `certifications` | ne | seznam atestací |
| `certifications[].name` | ano | název atestace, každý jen jednou |
| `certifications[].doctors` | ano | seznam ID lékařů, kteří ji mají |
| `preferences` | ne | přání lékařů, nic nezakazují, jen určují pořadí rozpisů |
| `preferences[].doctor` | ano | ID, seznam ID, nebo `"*"` |
| `preferences[].shift` | ano | preferovaná směna, pro jednoho lékaře jen jedna |

### Obsazení (`staffing`)

Buď číslo pro všechny dny, nebo objekt s klíčem `default` a dny, které se liší:

```json
"staffing": {
  "day": {"default": 3, "sat": 2, "sun": 2},
  "night": 2
}
```

Klíče dnů jsou `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun`.

### Klíče pravidel

Každé pravidlo musí mít `type`. Klíče v prostředním sloupci jsou povinné.

| `type` | Povinné | Nepovinné |
|---|---|---|
| `max_shifts` | `doctor`, `count`, `per` | `shift` |
| `min_shifts` | `doctor`, `count`, `per` | `shift` |
| `unavailability` | `doctor`, `days` | `except` |
| `absence` | `doctor`, `from`, `length` | |
| `only_shift` | `doctor`, `shift` | `from`, `to`, `days` |
| `forbid_after` | `doctor`, `first`, `second` | |
| `max_consecutive_days` | `doctor`, `shift`, `count` | |
| `min_certified` | `certification`, `shift`, `count` | |
| `together` | `doctor`, `mode`, `others` | `from`, `to`, `days` |

### Význam klíčů v pravidlech

| Klíč | Hodnota a význam |
|---|---|
| `doctor` | ID, seznam ID, nebo `"*"`; pravidlo platí pro každého zvlášť |
| `count` | počet služeb, dní v řadě nebo lékařů s atestací |
| `per` | `"day"`, `"week"` (pondělí až neděle), nebo `"period"` (celé období) |
| `shift` | název směny. U `max_shifts` a `min_shifts` bez uvedení platí všechny; u `max_consecutive_days` a `min_certified` lze dát `"*"` |
| `days` | seznam dnů. U `unavailability` kdy lékař nemůže, u `only_shift` a `together` kdy pravidlo platí |
| `except` | výjimky z nedostupnosti: seznam `{"day": "mon", "nth": 2}` |
| `except[].day` | den, který je zároveň v `days` |
| `except[].nth` | pořadí dne v měsíci: `1` až `5`, nebo `"last"` |
| `from` | datum `"RRRR-MM-DD"`, od kterého pravidlo platí (včetně) |
| `to` | datum, do kterého pravidlo platí (včetně) |
| `length` | u `absence` počet kalendářních dní nepřítomnosti |
| `first`, `second` | po směně `first` nesmí lékař další den na směnu `second` |
| `certification` | název z `certifications` |
| `mode` | `"with"` (aspoň s jedním z `others`), nebo `"without"` (s žádným z nich) |
| `others` | seznam ID lékařů |

## Výstupy a omezení

- Ukládá se nejvýše 100 000 rozpisů, ostatní se jen počítají.
- `save` nepřepíše existující soubor. Název souboru nesmí obsahovat mezery.
- Nalezené rozpisy jsou do uložení jen v paměti.
- Záznamy o běhu jsou ve složce `runs/`.
- U velmi přísných pravidel může příprava úloh trvat dlouho a program během ní nereaguje.

## Testy

```
python -m unittest -v
```

Podrobný popis formátů, architektury a chybových stavů je v `dokumentace.pdf`.
