"""Prázdná šablona vstupního souboru."""
import json

# Každý typ pravidla jednou, se všemi klíči (i nepovinnými).
PRAVIDLA = [
    {"typ": "max_sluzeb", "lekar": [], "pocet": 0, "za": "", "smena": ""},
    {"typ": "min_sluzeb", "lekar": [], "pocet": 0, "za": "", "smena": ""},
    {"typ": "nedostupnost", "lekar": [], "dny": [],
     "krome": [{"den": "", "poradi": 0}]},
    {"typ": "nepritomnost", "lekar": [], "od": "", "dni": 0},
    {"typ": "jen_smena", "lekar": [], "smena": "", "od": "", "do": "", "dny": []},
    {"typ": "zakaz_po", "lekar": [], "prvni": "", "druha": ""},
    {"typ": "max_dnu_v_rade", "lekar": [], "smena": "", "pocet": 0},
    {"typ": "min_atestace", "atestace": "", "smena": "", "pocet": 0},
    {"typ": "spolu", "lekar": [], "rezim": "", "s": [],
     "od": "", "do": "", "dny": []},
]

# Obsazení jedné směny: výchozí počet a případné odlišné dny.
OBSAZENI = {"vychozi": 0, "po": 0, "ut": 0, "st": 0, "ct": 0, "pa": 0, "so": 0, "ne": 0}

SABLONA = {
    "obdobi": {"od": "", "dny": 0},
    "smeny": ["den", "noc"],  # podle nich se jmenují klíče v obsazeni
    "lekari": [{"id": "", "jmeno": ""}],
    "atestace": [{"nazev": "", "lekari": []}],
    "preference": [{"lekar": [], "smena": ""}],
    "obsazeni": {"den": OBSAZENI, "noc": OBSAZENI},
    "pravidla": PRAVIDLA,
}


def vytvor_sablonu(cesta):
    """Zapíše šablonu do nového souboru."""

    if not cesta:
        raise ValueError("Použití: template <soubor>")

    # "x" nepřepíše existující (třeba už vyplněný) soubor.
    with open(cesta, "x", encoding="utf-8") as soubor:
        json.dump(SABLONA, soubor, ensure_ascii=False, indent=2)
