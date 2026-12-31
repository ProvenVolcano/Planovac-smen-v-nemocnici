"""Načtení a kontrola vstupního souboru."""
import json

POVINNE_KLICE = {"obdobi", "smeny", "lekari", "obsazeni", "pravidla"}
NEPOVINNE_KLICE = {"atestace", "preference"}


def nacti(cesta):
    """Načte JSON soubor a zkontroluje jeho základní strukturu."""

    with open(cesta, encoding="utf-8") as soubor:
        data = json.load(soubor)

    # Po odebrání nepovinných klíčů musí zbýt přesně ty povinné.
    if set(data) - NEPOVINNE_KLICE != POVINNE_KLICE:
        raise ValueError(f"Soubor musí obsahovat tyto klíče: {sorted(POVINNE_KLICE)}, "
                         "případně atestace a preference")

    if set(data["obsazeni"]) != set(data["smeny"]):
        raise ValueError("Obsazení musí být zadáno pro každou směnu a žádnou jinou.")

    return data
