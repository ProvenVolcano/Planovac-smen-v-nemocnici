"""Konzolové ovládání."""
import os
import traceback

from config import nacti
from log import KOREN, Zaznam, novy_nazev
from model import Model
from parallel import Vypocet
from sablona import vytvor_sablonu
from vystup import uloz

NAPOVEDA = ("load <soubor> | start [počet procesů] [limit N] [timeout sekundy] | "
            "status | pause | resume | stop | restart | set timeout <sekundy> | "
            "show <číslo> | save <soubor> [číslo] | template <soubor> | exit")


def parametry(text):
    """Rozebere parametry příkazu start, např. '4 limit 10 timeout 30'."""

    casti = text.split()

    # Počet procesů je nepovinný, výchozí je počet jader.
    if casti and casti[0].isdigit():
        pocet = int(casti.pop(0))
    else:
        pocet = os.cpu_count()

    if not 1 <= pocet <= 60:  # Windows čeká nejvýš na 63 objektů
        raise ValueError("Počet procesů musí být 1 až 60.")

    typy = {"limit": int, "timeout": float}
    volby = {}

    # Zbytek jsou dvojice: název a hodnota.
    while casti:
        if len(casti) < 2 or casti[0] not in typy:
            raise ValueError("Použití: start [procesy] [limit N] [timeout sekundy]")

        nazev, hodnota = casti.pop(0), casti.pop(0)
        volby[nazev] = typy[nazev](hodnota)

        if not volby[nazev] > 0:
            raise ValueError(f"Hodnota {nazev} musí být kladná.")

    return pocet, volby


def vyber_rozpis(vypocet, text):
    """Z textu s číslem vrátí toto číslo a příslušný rozpis."""

    cislo = int(text)
    if not 1 <= cislo <= len(vypocet.reseni):
        raise ValueError("Takový rozpis není.")

    return cislo, vypocet.reseni[cislo - 1]


def ukaz(model, vypocet, parametr):
    """Příkaz show: vypíše jeden rozpis."""

    _, rozvrh = vyber_rozpis(vypocet, parametr)

    if model.preference:
        print(f"Body za preference: {model.skore(rozvrh)}")

    for (den, smena), skupina in zip(model.sloty, rozvrh):
        lekari = ", ".join(model.popis(ident) for ident in skupina)
        print(f"  {den:%d.%m.%Y}  {smena:4}  {lekari}")


def uloz_rozpisy(model, vypocet, parametr):
    """Příkaz save: uloží všechny rozpisy, nebo jeden podle čísla."""

    casti = parametr.split()
    if len(casti) not in (1, 2):
        raise ValueError("Použití: save <soubor> [číslo rozpisu]")

    if len(casti) == 2:
        prvni, rozvrh = vyber_rozpis(vypocet, casti[1])
        vybrane = [rozvrh]
    else:
        prvni, vybrane = 1, vypocet.reseni

    uloz(casti[0], model, vybrane, prvni)
    print(f"Uloženo {len(vybrane)} z {vypocet.nalezeno()} rozpisů.")


def nastav(vypocet, parametr):
    """Příkaz set: za běhu změní timeout. Hodnota 0 ho zruší."""

    casti = parametr.split()
    if len(casti) != 2 or casti[0] != "timeout":
        raise ValueError("Použití: set timeout <sekundy>, 0 timeout zruší")

    sekundy = float(casti[1])
    if not sekundy >= 0:
        raise ValueError("Timeout nesmí být záporný.")

    vypocet.nastav_timeout(sekundy or None)
    print(f"Timeout: {sekundy} s" if sekundy else "Timeout zrušen.")


def main():
    data = model = vypocet = None  # po spuštění se nic nepočítá

    os.system("")  # ve Windows konzoli zapne řídicí znaky (ESC sekvence)
    print(NAPOVEDA)

    # Log aplikace: příkazy a chyby, i ty před prvním výpočtem.
    zaznam = Zaznam(KOREN / f"aplikace_{novy_nazev()}.log")
    zaznam("start_aplikace")

    while True:
        if vypocet is not None and vypocet.bezici():
            print(vypocet.radek())  # tento řádek pak přepisuje sběrací vlákno
            vypocet.ceka.set()

        try:
            prikaz, _, parametr = input("> ").strip().partition(" ")
        except (EOFError, KeyboardInterrupt):
            prikaz, parametr = "exit", ""

        if vypocet is not None:
            vypocet.ceka.clear()  # během výpisu příkazu nepřekreslovat

        zaznam("prikaz", prikaz=prikaz, parametr=parametr)
        bezi = vypocet is not None and vypocet.bezici()

        try:
            # Na pořadí záleží: větve "case _ if ..." zastaví příkazy,
            # které v daném stavu ještě nejde použít.
            match prikaz:
                case "exit":
                    break

                case "template":
                    vytvor_sablonu(parametr)
                    print(f"Šablona uložena do {parametr}")

                case "load":
                    if bezi:
                        print("Během výpočtu nelze načítat.")
                        continue

                    nova = nacti(parametr)
                    model, data, vypocet = Model(nova), nova, None
                    print("Načteno.")

                case _ if model is None:
                    print("Nejdřív použij: load <soubor>")

                case "start":
                    if bezi:
                        print("Výpočet už běží.")
                        continue

                    pocet, volby = parametry(parametr)
                    vypocet = Vypocet(data, pocet, **volby)
                    zaznam("spusten_beh", slozka=str(vypocet.slozka))
                    print(f"Spuštěno procesů: {pocet}")

                case _ if vypocet is None:
                    print("Nejdřív použij: start")

                case "restart":
                    vypocet.ukonci()  # staré procesy musí skončit dřív, než vzniknou nové
                    vypocet = Vypocet(data, len(vypocet.procesy),
                                      vypocet.limit, vypocet.timeout)
                    zaznam("spusten_beh", slozka=str(vypocet.slozka))
                    print("Výpočet spuštěn znovu od začátku.")

                case "stop":
                    if not bezi:
                        print("Žádný výpočet neběží.")
                        continue

                    vypocet.ukonci()
                    vypocet.sberac.join(timeout=10)  # počkat na seřazení výsledků
                    print(f"Stav: {vypocet.stav}")

                case "set":
                    if not bezi:
                        print("Žádný výpočet neběží.")
                        continue

                    nastav(vypocet, parametr)

                case "status":
                    vypocet.vypis_stav()

                case "pause":
                    vypocet.pauza()
                    print(f"Stav: {vypocet.stav}")

                case "resume":
                    vypocet.pokracuj()
                    print(f"Stav: {vypocet.stav}")

                case _ if bezi:
                    print("Tento příkaz lze použít až po skončení výpočtu.")

                case "show":
                    ukaz(model, vypocet, parametr)

                case "save":
                    uloz_rozpisy(model, vypocet, parametr)

                case _:
                    print(NAPOVEDA)

        except (OSError, ValueError, KeyError, TypeError) as chyba:
            zaznam("chyba", popis=repr(chyba))
            print(f"Chyba: {chyba!r}")

        except Exception:  # nečekaná chyba: zapsat a nechat aplikaci běžet
            zaznam("necekana_chyba", na_disk=True, popis=traceback.format_exc())
            print("Nečekaná chyba, podrobnosti jsou v logu aplikace.")

    if vypocet:
        vypocet.ukonci()

    zaznam("konec_aplikace", na_disk=True)


if __name__ == "__main__":
    main()
