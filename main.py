"""Konzolové ovládání."""
from config import nacti
from model import Model
from solver import res
from vystup import uloz

NAPOVEDA = "load <soubor> | start | show <číslo> | save <soubor> | exit"


def ukaz(model, rozvrh):
    for (den, smena), skupina in zip(model.sloty, rozvrh):
        print(f"  {den:%d.%m.%Y}  {smena:4}  {', '.join(skupina)}")


def main():
    data = model = reseni = None  # po spuštění se nic nepočítá
    print(NAPOVEDA)
    while True:
        prikaz, _, parametr = input("> ").strip().partition(" ")
        try:
            if prikaz == "load":
                # Nejdřív vše ověřit, teprve pak nahradit stará data.
                nova = nacti(parametr)
                model, data, reseni = Model(nova), nova, None
                print("Načteno.")
            elif prikaz == "exit":
                break
            elif model is None:
                print("Nejdřív použij: load <soubor>")
            elif prikaz == "start":
                reseni = list(res(model))
                print(f"Nalezeno rozpisů: {len(reseni)}")
            elif reseni is None:
                print("Nejdřív použij: start")
            elif prikaz == "show":
                cislo = int(parametr)
                if not 1 <= cislo <= len(reseni):
                    raise ValueError("Takový rozpis není.")
                ukaz(model, reseni[cislo - 1])
            elif prikaz == "save":
                uloz(parametr, model, reseni)
                print(f"Uloženo rozpisů: {len(reseni)}")
            else:
                print(NAPOVEDA)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            print(f"Chyba: {chyba!r}")


if __name__ == "__main__":
    main()
