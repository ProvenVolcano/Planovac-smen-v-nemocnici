"""Záznam činnosti do souborů a jeho zpětné vyhodnocení.

Jeden záznam = jeden řádek ve formátu JSON.
"""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

KOREN = Path("behy")


def novy_nazev():
    """Jedinečný název: čas a PID, takže se dvě spuštěné aplikace nepotkají."""
    return f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}_pid{os.getpid()}"


class Zaznam:
    """Jeden logovací soubor. Zápis: zaznam("udalost", klic=hodnota)."""

    def __init__(self, cesta):
        cesta.parent.mkdir(parents=True, exist_ok=True)
        self.soubor = open(cesta, "a", encoding="utf-8")
        self.zamek = threading.Lock()  # do main.log píší dvě vlákna

    def __call__(self, udalost, na_disk=False, **udaje):
        radek = {
            "cas": datetime.now().isoformat(timespec="milliseconds"),
            "pid": os.getpid(),
            "vlakno": threading.current_thread().name,
            "udalost": udalost,
            **udaje,
        }

        with self.zamek:
            self.soubor.write(json.dumps(radek, ensure_ascii=False) + "\n")
            self.soubor.flush()  # předá data systému: přežijí pád programu
            if na_disk:
                os.fsync(self.soubor.fileno())  # přežijí i restart systému


def precti(cesta):
    """Vrátí záznamy a počet poškozených řádků (např. po výpadku při zápisu)."""

    zaznamy, vadne = [], 0

    for radek in cesta.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            zaznamy.append(json.loads(radek))
        except ValueError:
            vadne += 1

    return zaznamy, vadne


def vypis_hlavni_log(zaznamy):
    """Vypíše události celého běhu z main.log."""

    spolecne_klice = ("cas", "pid", "vlakno", "udalost")
    ma_konec = False

    for z in zaznamy:
        udaje = {}
        for klic, hodnota in z.items():
            if klic not in spolecne_klice:
                udaje[klic] = hodnota

        cas = z["cas"][11:]  # jen čas bez data
        print(f"  {cas} [{z['vlakno']}] {z['udalost']} {udaje or ''}")

        if z["udalost"] == "beh_konec":
            ma_konec = True

    if not ma_konec:
        print("  !!! Běh nemá záznam o konci: stále běží, nebo došlo k pádu.")


def vypis_workera(nazev, zaznamy):
    """Shrne log jednoho procesu."""

    zacate = set()
    dokoncene = set()
    rozpisu = 0

    for z in zaznamy:
        if z["udalost"] == "uloha_start":
            zacate.add(z["ukol"])
        elif z["udalost"] == "uloha_konec":
            dokoncene.add(z["ukol"])
            rozpisu += z["rozpisu"]

    nedokoncene = sorted(zacate - dokoncene)
    posledni = zaznamy[-1]

    print(f"{nazev} (PID {posledni['pid']}): dokončeno úloh {len(dokoncene)}, "
          f"rozpisů v nich {rozpisu}, "
          f"nedokončené úlohy: {nedokoncene or 'žádné'}, "
          f"poslední záznam {posledni['cas'][11:]} {posledni['udalost']}")


def shrn(slozka=None):
    """Vypíše, co se v běhu dělo. Bez parametru vezme poslední běh."""

    if slozka:
        slozka = Path(slozka)
    else:
        # Názvy začínají časem, takže poslední podle abecedy je nejnovější.
        behy = sorted(p for p in KOREN.glob("*") if p.is_dir())
        if not behy:
            print("Zatím žádný běh.")
            return
        slozka = behy[-1]

    hlavni, vadne = precti(slozka / "main.log")
    print(f"Běh: {slozka}")
    vypis_hlavni_log(hlavni)

    for soubor in sorted(slozka.glob("worker_*.log")):
        zaznamy, spatne = precti(soubor)
        vadne += spatne

        if zaznamy:
            vypis_workera(soubor.stem, zaznamy)

    if vadne:
        print(f"Poškozených řádků: {vadne}")
