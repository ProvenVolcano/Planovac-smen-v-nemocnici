"""Rozdělení práce mezi procesy a jejich řízení."""
import multiprocessing as mp
import signal
import threading
import time
from queue import Empty

from model import Model
from solver import res

MAX_ULOZIT = 100_000   # víc rozpisů se jen spočítá, neukládá
DAVKA = 500            # po kolika rozpisech worker posílá výsledky
KROK = 1000            # po kolika uzlech worker kontroluje pauzu a stop


class Konec(Exception):
    """Vyskočí z rekurze, když má worker skončit."""


def worker(cislo, data, ukoly, vysledky, bezi, stop, stav):
    """Kód jednoho procesu. Bere úlohy z fronty, dokud nedostane None."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C řeší jen hlavní proces
    model = Model(data)  # funkce pravidel nejdou poslat, každý si je vytvoří
    uzly, nalezeno, ukol, hotove = stav  # každý worker zapisuje jen na svůj index
    davka, odeslano = [], 0

    def kontrola():
        uzly[cislo] += 1
        if uzly[cislo] % KROK == 0:
            bezi.wait()  # při pauze tady proces spí
            if stop.is_set():
                raise Konec

    try:
        while (uloha := ukoly.get()) is not None:
            bezi.wait()
            if stop.is_set():
                break
            ukol[cislo], prefix = uloha
            for rozvrh in res(model, prefix, kontrola=kontrola):
                nalezeno[cislo] += 1
                if odeslano < MAX_ULOZIT:
                    davka.append(rozvrh)
                    odeslano += 1
                    if len(davka) == DAVKA:
                        vysledky.put(("davka", davka))
                        davka = []
            hotove[cislo] += 1
            ukol[cislo] = 0
    except Konec:
        pass
    vysledky.put(("davka", davka))
    vysledky.put(("konec", cislo))


class Vypocet:
    """Jeden běh hledání. Žije v hlavním procesu."""

    def __init__(self, data, pocet):
        model = Model(data)
        # Prohlubujeme prefixy, dokud není dost úloh pro rovnoměrné rozdělení.
        for hloubka in range(1, len(model.sloty) + 1):
            prefixy = list(res(model, hloubka=hloubka))
            if len(prefixy) >= 50 * pocet:
                break
        ctx = mp.get_context("spawn")  # stejné chování na Windows i Linuxu
        self.ukoly, self.vysledky = ctx.Queue(), ctx.Queue()
        self.bezi, self.stop = ctx.Event(), ctx.Event()
        self.bezi.set()
        # Sdílená pole bez zámku: do každého prvku zapisuje jediný proces.
        self.stav_workeru = [ctx.Array("q", pocet, lock=False) for _ in range(4)]
        self.pocet_uloh = len(prefixy)
        for uloha in enumerate(prefixy, 1):
            self.ukoly.put(uloha)
        for _ in range(pocet):
            self.ukoly.put(None)  # pro každý proces jedna značka konce
        self.procesy = [
            ctx.Process(target=worker, daemon=True,
                        args=(i, data, self.ukoly, self.vysledky,
                              self.bezi, self.stop, self.stav_workeru))
            for i in range(pocet)]
        self.reseni = []
        self.stav = "běží"
        self.cas, self.od = 0.0, time.monotonic()  # měří se jen čas bez pauz
        for proces in self.procesy:
            proces.start()
        self.sberac = threading.Thread(target=self._sbirej, daemon=True)
        self.sberac.start()

    def _sbirej(self):
        """Vlákno hlavního procesu: vybírá výsledky, aby se fronta neplnila."""
        zbyva = len(self.procesy)
        while zbyva:
            try:
                druh, obsah = self.vysledky.get(timeout=0.2)
            except Empty:
                if any(p.exitcode not in (None, 0) for p in self.procesy):
                    self.stav = "chyba: některý proces spadl"
                    self._zabij()
                    return
                continue
            if druh == "davka":
                self.reseni.extend(obsah[:MAX_ULOZIT - len(self.reseni)])
            else:
                zbyva -= 1
        for proces in self.procesy:
            proces.join()
        self.reseni.sort()  # pořadí pak nezávisí na tom, kdo byl rychlejší
        if self.bezi.is_set():
            self.cas += time.monotonic() - self.od
        self.stav = "ukončeno" if self.stop.is_set() else "hotovo"
        print(f"\n[{self.stav}: {self.nalezeno()} rozpisů za {self.cas:.1f} s]")

    def nalezeno(self):
        return sum(self.stav_workeru[1])

    def bezici(self):
        return self.stav in ("běží", "pozastaveno")

    def pauza(self):
        if self.stav == "běží":
            self.bezi.clear()
            self.cas += time.monotonic() - self.od
            self.stav = "pozastaveno"

    def pokracuj(self):
        if self.stav == "pozastaveno":
            self.od = time.monotonic()
            self.stav = "běží"
            self.bezi.set()

    def vypis_stav(self):
        uzly, nalezeno, ukol, hotove = self.stav_workeru
        cas = self.cas + (time.monotonic() - self.od if self.stav == "běží" else 0)
        print(f"Stav: {self.stav}, čas {cas:.1f} s, "
              f"úlohy {sum(hotove)}/{self.pocet_uloh}, rozpisů {self.nalezeno()}")
        for i, proces in enumerate(self.procesy):
            cinnost = f"úloha {ukol[i]}" if ukol[i] else "bez úlohy"
            if not proces.is_alive():
                cinnost = "skončil"
            print(f"  worker {i + 1} (PID {proces.pid}): {cinnost}, "
                  f"uzlů {uzly[i]}, rozpisů {nalezeno[i]}")

    def _zabij(self):
        for proces in self.procesy:
            if proces.is_alive():
                proces.terminate()

    def ukonci(self):
        self.stop.set()
        self.bezi.set()  # probudí pozastavené, aby mohli skončit
        self.sberac.join(timeout=3)
        self._zabij()  # pojistka, kdyby některý neskončil sám
        self.ukoly.cancel_join_thread()  # nečekat na nevybrané úlohy