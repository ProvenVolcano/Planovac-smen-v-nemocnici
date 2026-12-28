"""Konzolové ovládání."""
import os

from config import nacti
from model import Model
from parallel import Vypocet
from vystup import uloz

NAPOVEDA = ("load <soubor> | start [počet procesů] | status | pause | resume | "
            "show <číslo> | save <soubor> | exit")
MAX_OVERENI = 2_000_000  # víc kombinací už by hrubá síla počítala příliš dlouho


def ukaz(model, rozvrh):
    for (den, smena), skupina in zip(model.sloty, rozvrh):
        print(f"  {den:%d.%m.%Y}  {smena:4}  {', '.join(skupina)}")


def main():
    data = model = vypocet = None  # po spuštění se nic nepočítá
    print(NAPOVEDA)
    while True:
        try:
            prikaz, _, parametr = input("> ").strip().partition(" ")
        except (EOFError, KeyboardInterrupt):
            prikaz, parametr = "exit", ""
        bezi = vypocet is not None and vypocet.bezici()
        try:
            if prikaz == "exit":
                break
            elif prikaz == "load":
                if bezi:
                    print("Během výpočtu nelze načítat.")
                    continue
                nova = nacti(parametr)
                model, data, vypocet = Model(nova), nova, None
                print("Načteno.")
            elif model is None:
                print("Nejdřív použij: load <soubor>")
            elif prikaz == "start":
                if bezi:
                    print("Výpočet už běží.")
                    continue
                pocet = int(parametr or os.cpu_count())
                if not 1 <= pocet <= 60:  # Windows čeká nejvýš na 63 objektů
                    raise ValueError("Počet procesů musí být 1 až 60.")
                vypocet = Vypocet(data, pocet)
                print(f"Spuštěno procesů: {pocet}")
            elif vypocet is None:
                print("Nejdřív použij: start")
            elif prikaz == "status":
                vypocet.vypis_stav()
            elif prikaz == "pause":
                vypocet.pauza()
                print(f"Stav: {vypocet.stav}")
            elif prikaz == "resume":
                vypocet.pokracuj()
                print(f"Stav: {vypocet.stav}")
            elif bezi:
                print("Tento příkaz lze použít až po skončení výpočtu.")
            elif vypocet.stav != "hotovo":
                print(f"Výsledky nejsou úplné ({vypocet.stav}).")
            elif prikaz == "show":
                cislo = int(parametr)
                if not 1 <= cislo <= len(vypocet.reseni):
                    raise ValueError("Takový rozpis není.")
                ukaz(model, vypocet.reseni[cislo - 1])
            elif prikaz == "save":
                uloz(parametr, model, vypocet.reseni)
                print(f"Uloženo {len(vypocet.reseni)} z {vypocet.nalezeno()} rozpisů.")
            else:
                print(NAPOVEDA)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            print(f"Chyba: {chyba!r}")
    if vypocet:
        vypocet.ukonci()


if __name__ == "__main__":
    main()