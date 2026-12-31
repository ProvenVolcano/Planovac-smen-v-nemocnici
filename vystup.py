"""Ukládání výsledků."""
import csv

from model import DNY

HLAVICKA = ["rozpis", "datum", "den", "směna", "lékaři"]


def uloz(cesta, model, reseni, prvni_cislo=1):
    """Zapíše rozpisy do CSV, jeden řádek na jednu směnu."""

    # "x" nepřepíše existující soubor, "utf-8-sig" a středník kvůli českému Excelu.
    with open(cesta, "x", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow(HLAVICKA)

        for cislo, rozvrh in enumerate(reseni, prvni_cislo):
            for (den, smena), skupina in zip(model.sloty, rozvrh):
                datum = f"{den:%d.%m.%Y}"
                den_v_tydnu = DNY[den.weekday()]
                lekari = ", ".join(model.popis(ident) for ident in skupina)

                zapis.writerow([cislo, datum, den_v_tydnu, smena, lekari])
