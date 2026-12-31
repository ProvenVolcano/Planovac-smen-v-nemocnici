"""Rozdělení práce mezi procesy a jejich řízení."""
import json
import multiprocessing as mp
import os
import signal
import threading
import time
import traceback
from queue import Empty

from log import KOREN, Zaznam, novy_nazev
from model import Model
from solver import res

MAX_ULOZIT = 100_000   # víc rozpisů se jen spočítá, neukládá
DAVKA = 500            # po kolika rozpisech worker posílá výsledky
KROK = 1000            # po kolika uzlech worker kontroluje pauzu a stop
PRUBEH = 5             # po kolika sekundách worker zapíše, že stále pracuje


class Konec(Exception):
    """Vyskočí z rekurze, když má worker skončit."""


def worker(cislo, data, ukoly, vysledky, bezi, stop, stav, limit, prideleno, slozka):
    """Kód jednoho procesu. Bere úlohy z fronty, dokud nedostane None."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C řeší jen hlavní proces
    model = Model(data)  # funkce pravidel nejdou poslat, každý si je vytvoří
    uzly, nalezeno, ukol, hotove = stav  # každý worker zapisuje jen na svůj index
    davka, odeslano = [], 0
    zaznam = Zaznam(slozka / f"worker_{cislo + 1}.log")  # vlastní soubor, bez zámku
    zaznam("worker_start")
    posledni_hlaseni = time.monotonic()

    def kontrola():
        nonlocal posledni_hlaseni
        uzly[cislo] += 1
        if uzly[cislo] % KROK == 0:
            if not bezi.is_set():
                zaznam("pozastaven", ukol=ukol[cislo])
                bezi.wait()  # při pauze tady proces spí
                zaznam("pokracuje", ukol=ukol[cislo])
            if time.monotonic() - posledni_hlaseni >= PRUBEH:
                posledni_hlaseni = time.monotonic()
                zaznam("prubeh", ukol=ukol[cislo], uzlu=uzly[cislo],
                       rozpisu=nalezeno[cislo])
            if stop.is_set():
                raise Konec

    try:
        while (uloha := ukoly.get()) is not None:
            bezi.wait()
            if stop.is_set():
                break
            ukol[cislo], prefix = uloha
            zaznam("uloha_start", ukol=ukol[cislo], prefix=prefix)
            pred, od = nalezeno[cislo], time.monotonic()
            for rozvrh in res(model, prefix, kontrola=kontrola):
                if limit:
                    # Pod zámkem, aby dva procesy nezabraly totéž poslední místo.
                    with prideleno.get_lock():
                        if prideleno.value >= limit:
                            raise Konec
                        prideleno.value += 1
                        if prideleno.value == limit:
                            stop.set()  # limit je naplněn, končí všichni
                            zaznam("limit_dosazen", ukol=ukol[cislo])
                nalezeno[cislo] += 1
                if odeslano < MAX_ULOZIT:
                    davka.append(rozvrh)
                    odeslano += 1
                    if len(davka) == DAVKA:
                        vysledky.put(("davka", davka))
                        davka = []
            zaznam("uloha_konec", na_disk=True, ukol=ukol[cislo],
                   rozpisu=nalezeno[cislo] - pred,
                   sekund=round(time.monotonic() - od, 3))
            hotove[cislo] += 1
            ukol[cislo] = 0
    except Konec:
        zaznam("uloha_prerusena", ukol=ukol[cislo])
    except Exception:
        zaznam("chyba", na_disk=True, popis=traceback.format_exc())
        raise
    zaznam("worker_konec", na_disk=True, uzlu=uzly[cislo], rozpisu=nalezeno[cislo])
    vysledky.put(("davka", davka))
    vysledky.put(("konec", cislo))


class Vypocet:
    """Jeden běh hledání. Žije v hlavním procesu."""

    def __init__(self, data, pocet, limit=None, timeout=None):
        self.limit, self.timeout = limit, timeout
        self.vyprsel = False
        self.zamek = threading.Lock()  # čas mění i čte hlavní a sběrací vlákno
        self.ceka = threading.Event()  # nastaveno, když hlavní vlákno čeká v input()
        model = self.model = Model(data)
        # Prohlubujeme prefixy, dokud není dost úloh pro rovnoměrné rozdělení.
        for hloubka in range(1, len(model.sloty) + 1):
            prefixy = list(res(model, hloubka=hloubka))
            if len(prefixy) >= 50 * pocet:
                break
        self.slozka = KOREN / novy_nazev()
        self.zaznam = Zaznam(self.slozka / "main.log")
        with open(self.slozka / "configuration.json", "w", encoding="utf-8") as soubor:
            json.dump(data, soubor, ensure_ascii=False, indent=2)
            soubor.flush()
            os.fsync(soubor.fileno())
        self.zaznam("beh_start", na_disk=True, procesy=pocet, limit=limit,
                    timeout=timeout, uloh=len(prefixy), hloubka=hloubka)
        ctx = mp.get_context("spawn")  # stejné chování na Windows i Linuxu
        self.ukoly, self.vysledky = ctx.Queue(), ctx.Queue()
        self.bezi, self.stop = ctx.Event(), ctx.Event()
        self.bezi.set()
        # Sdílená pole bez zámku: do každého prvku zapisuje jediný proces.
        self.stav_workeru = [ctx.Array("q", pocet, lock=False) for _ in range(4)]
        self.pocet_uloh = len(prefixy)
        self.prideleno = ctx.Value("q", 0)  # počítadlo pro LIMIT, má vlastní zámek
        self.ukoly.cancel_join_thread()  # po stopu mohou úlohy zůstat ve frontě
        for uloha in enumerate(prefixy, 1):
            self.ukoly.put(uloha)
        for _ in range(pocet):
            self.ukoly.put(None)  # pro každý proces jedna značka konce
        self.procesy = [
            ctx.Process(target=worker, daemon=True,
                        args=(i, data, self.ukoly, self.vysledky,
                              self.bezi, self.stop, self.stav_workeru,
                              limit, self.prideleno, self.slozka))
            for i in range(pocet)]
        self.reseni = []
        self.stav = "běží"
        self.cas, self.od = 0.0, time.monotonic()  # měří se jen čas bez pauz
        for proces in self.procesy:
            proces.start()
        self.zaznam("procesy_spusteny", pid_procesu=[p.pid for p in self.procesy])
        self.sberac = threading.Thread(target=self._sbirej, name="sberac", daemon=True)
        self.sberac.start()

    def _sbirej(self):
        """Vlákno hlavního procesu: vybírá výsledky, aby se fronta neplnila."""
        zbyva = len(self.procesy)
        prekresleno = time.monotonic()
        while zbyva:
            if self.ceka.is_set() and time.monotonic() - prekresleno >= 1:
                prekresleno = time.monotonic()
                self._prekresli()
            if (self.timeout and self.stav == "běží" and not self.stop.is_set()
                    and self.doba() >= self.timeout):
                self.vyprsel = True
                self.zaznam("timeout")
                self.stop.set()
            try:
                druh, obsah = self.vysledky.get(timeout=0.2)
            except Empty:
                if any(p.exitcode not in (None, 0) for p in self.procesy):
                    self.stav = "chyba: některý proces spadl"
                    self.zaznam("proces_spadl", navratove_kody=[
                        p.exitcode for p in self.procesy])
                    self._zabij()
                    self.zaznam("beh_konec", na_disk=True, stav=self.stav)
                    self._oznam(self.stav)
                    return
                continue
            if druh == "davka":
                self.reseni.extend(obsah[:MAX_ULOZIT - len(self.reseni)])
            else:
                zbyva -= 1
                self.zaznam("worker_hotov", worker=obsah + 1)
        for proces in self.procesy:
            proces.join()
        # Nejlepší body první; při shodě rozhodne obsah, ne rychlost procesů.
        self.reseni.sort(key=lambda r: (-self.model.skore(r), r))
        with self.zamek:
            if self.stav == "běží":
                self.cas += time.monotonic() - self.od
            if self.vyprsel:
                self.stav = "timeout"
            elif self.limit and self.prideleno.value >= self.limit:
                self.stav = "limit"
            else:
                self.stav = "ukončeno" if self.stop.is_set() else "hotovo"
        self.zaznam("beh_konec", na_disk=True, stav=self.stav,
                    rozpisu=self.nalezeno(), sekund=round(self.cas, 3))
        self._oznam(f"{self.stav}: {self.nalezeno()} rozpisů za {self.cas:.1f} s")

    def radek(self):
        """Stručný stav na jeden řádek."""
        ukol, hotove = self.stav_workeru[2], self.stav_workeru[3]
        pracuje = sum(1 for u in ukol if u)
        return (f"[{self.stav} {self.doba():.0f} s | úlohy {sum(hotove)}/{self.pocet_uloh}"
                f" | rozpisů {self.nalezeno()} | procesy {pracuje}/{len(self.procesy)}]")

    def _prekresli(self):
        """Přepíše řádek nad promptem a vrátí kurzor tam, kde uživatel píše."""
        # ESC 7 uloží kurzor, ESC[1A o řádek výš, ESC[2K smaže řádek, ESC 8 zpět.
        print(f"\x1b7\x1b[1A\r\x1b[2K{self.radek()}\x1b8", end="", flush=True)

    def _oznam(self, text):
        """Hlášení z vlákna na pozadí."""
        # Prompt znovu vypsat jen tehdy, když hlavní vlákno čeká v input().
        prompt = "> " if self.ceka.is_set() else ""
        # flush: jinak může text zůstat v bufferu až do dalšího příkazu.
        print(f"\n[{text}]\n{prompt}", end="", flush=True)

    def nalezeno(self):
        return sum(self.stav_workeru[1])

    def bezici(self):
        return self.stav in ("běží", "pozastaveno")

    def doba(self):
        """Čistý čas výpočtu bez pauz."""
        with self.zamek:
            if self.stav == "běží":
                return self.cas + time.monotonic() - self.od
            return self.cas

    def pauza(self):
        with self.zamek:
            if self.stav == "běží" and not self.stop.is_set():
                self.bezi.clear()
                self.cas += time.monotonic() - self.od
                self.stav = "pozastaveno"
                self.zaznam("pauza")

    def pokracuj(self):
        with self.zamek:
            if self.stav == "pozastaveno":
                self.od = time.monotonic()
                self.stav = "běží"
                self.bezi.set()
                self.zaznam("pokracovani")

    def vypis_stav(self):
        uzly, nalezeno, ukol, hotove = self.stav_workeru
        print(f"Stav: {self.stav}, čas {self.doba():.1f} s, "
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
                self.zaznam("nasilne_ukonceni", pid_procesu=proces.pid)
                proces.terminate()

    def ukonci(self):
        if self.bezici():
            self.zaznam("ukonceni_uzivatelem", na_disk=True)
        self.stop.set()
        self.bezi.set()  # probudí pozastavené, aby mohli skončit
        self.sberac.join(timeout=3)
        self._zabij()  # pojistka, kdyby některý neskončil sám
        self.ukoly.cancel_join_thread()  # nečekat na nevybrané úlohy
