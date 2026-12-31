"""Konzolové ovládání."""
import os
import traceback

from config import nacti
from log import KOREN, Zaznam, novy_nazev
from model import Model
from parallel import Vypocet
from vystup import uloz

NAPOVEDA = ("load <soubor> | start [počet procesů] [limit N] [timeout sekundy] | status | pause | resume | stop | restart | "
            "show <číslo> | save <soubor> [číslo] | exit")


def ukaz(model, rozvrh):
    for (den, smena), skupina in zip(model.sloty, rozvrh):
        print(f"  {den:%d.%m.%Y}  {smena:4}  {', '.join(model.popis(i) for i in skupina)}")


def parametry(text):
    """Rozebere např. '4 limit 10 timeout 30'."""
    casti = text.split()
    pocet = int(casti.pop(0)) if casti and casti[0].isdigit() else os.cpu_count()
    if not 1 <= pocet <= 60:  # Windows čeká nejvýš na 63 objektů
        raise ValueError("Počet procesů musí být 1 až 60.")
    typy = {"limit": int, "timeout": float}
    volby = {}
    while casti:
        if len(casti) < 2 or casti[0] not in typy:
            raise ValueError("Použití: start [procesy] [limit N] [timeout sekundy]")
        nazev, hodnota = casti.pop(0), casti.pop(0)
        volby[nazev] = typy[nazev](hodnota)
        if not volby[nazev] > 0:
            raise ValueError(f"Hodnota {nazev} musí být kladná.")
    return pocet, volby


def main():
    data = model = vypocet = None  # po spuštění se nic nepočítá
    os.system("")  # ve Windows konzoli zapne řídicí znaky (ESC sekvence)
    print(NAPOVEDA)
    # Log aplikace: příkazy a chyby, i ty před prvním výpočtem.
    zaznam = Zaznam(KOREN / f"application{novy_nazev()}.log")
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
                pocet, volby = parametry(parametr)
                vypocet = Vypocet(data, pocet, **volby)
                zaznam("spusten_beh", slozka=str(vypocet.slozka))
                print(f"Spuštěno procesů: {pocet}")
            elif vypocet is None:
                print("Nejdřív použij: start")
            elif prikaz == "restart":
                vypocet.ukonci()  # staré procesy musí skončit dřív, než vzniknou nové
                vypocet = Vypocet(data, len(vypocet.procesy),
                                  vypocet.limit, vypocet.timeout)
                zaznam("spusten_beh", slozka=str(vypocet.slozka))
                print("Výpočet spuštěn znovu od začátku.")
            elif prikaz == "stop":
                if not bezi:
                    print("Žádný výpočet neběží.")
                    continue
                vypocet.ukonci()
                vypocet.sberac.join(timeout=10)  # počkat na seřazení výsledků
                print(f"Stav: {vypocet.stav}")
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
            elif prikaz == "show":
                cislo = int(parametr)
                if not 1 <= cislo <= len(vypocet.reseni):
                    raise ValueError("Takový rozpis není.")
                rozvrh = vypocet.reseni[cislo - 1]
                if model.preference:
                    print(f"Body za preference: {model.skore(rozvrh)}")
                ukaz(model, rozvrh)
            elif prikaz == "save":
                casti = parametr.split()
                if len(casti) not in (1, 2):
                    raise ValueError("Použití: save <soubor> [číslo rozpisu]")
                vybrane, prvni = vypocet.reseni, 1  # bez čísla se uloží všechny
                if len(casti) == 2:
                    prvni = int(casti[1])
                    if not 1 <= prvni <= len(vypocet.reseni):
                        raise ValueError("Takový rozpis není.")
                    vybrane = [vypocet.reseni[prvni - 1]]
                uloz(casti[0], model, vybrane, prvni)
                print(f"Uloženo {len(vybrane)} z {vypocet.nalezeno()} rozpisů.")
            else:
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
