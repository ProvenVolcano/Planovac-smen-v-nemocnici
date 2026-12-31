"""Ukládání výsledků."""
import csv

from model import DNY


def uloz(cesta, model, reseni, prvni_cislo=1):
    """Zapíše rozpisy do CSV, jeden řádek na jednu směnu."""
    # "x" nepřepíše existující soubor, "utf-8-sig" a středník kvůli českému Excelu.
    with open(cesta, "x", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow(["rozpis", "datum", "den", "směna", "lékaři"])
        for cislo, rozvrh in enumerate(reseni, prvni_cislo):
            for (den, smena), skupina in zip(model.sloty, rozvrh):
                zapis.writerow([cislo, f"{den:%d.%m.%Y}", DNY[den.weekday()], smena,
                                ", ".join(model.popis(i) for i in skupina)])
