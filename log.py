"""Záznam činnosti do souborů a jeho zpětné vyhodnocení.

Jeden záznam = jeden řádek ve formátu JSON.
"""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

KOREN = Path("logs")


def novy_nazev():
    """Jedinečný název: čas a PID, takže se dvě spuštěné aplikace nepotkají."""
    return f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}_pid{os.getpid()}"


class Zaznam:
    def __init__(self, cesta):
        cesta.parent.mkdir(parents=True, exist_ok=True)
        self.soubor = open(cesta, "a", encoding="utf-8")
        self.zamek = threading.Lock()  # do main.log píší dvě vlákna

    def __call__(self, udalost, na_disk=False, **udaje):
        radek = {"cas": datetime.now().isoformat(timespec="milliseconds"),
                 "pid": os.getpid(), "vlakno": threading.current_thread().name,
                 "udalost": udalost, **udaje}
        with self.zamek:
            self.soubor.write(json.dumps(radek, ensure_ascii=False) + "\n")
            self.soubor.flush()  # předá data systému: přežijí pád programu
            if na_disk:
                os.fsync(self.soubor.fileno())  # přežijí i restart systému
