"""Načtení a kontrola vstupního souboru."""
import json

KLICE = {"obdobi", "smeny", "lekari", "obsazeni", "pravidla"}


def nacti(cesta):
    with open(cesta, encoding="utf-8") as soubor:
        data = json.load(soubor)
    if set(data) - {"atestace"} != KLICE:  # atestace jsou nepovinné
        raise ValueError(f"Soubor musí obsahovat tyto klíče: {sorted(KLICE)}, případně atestace")
    if len(set(data["lekari"])) != len(data["lekari"]):
        raise ValueError("Jména lékařů se nesmí opakovat.")
    if set(data["obsazeni"]) != set(data["smeny"]):
        raise ValueError("Obsazení musí být zadáno pro každou směnu a žádnou jinou.")
    return data
