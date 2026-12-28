"""Převod vstupních dat na sloty, domény a pravidla."""
from datetime import date, timedelta
from itertools import combinations

# Jak z data poznat, do kterého období směna patří.
OBDOBI = {
    "den": lambda d: d,
    "tyden": lambda d: d.isocalendar()[:2],  # (rok, číslo týdne)
    "obdobi": lambda d: None,                # všechno je jedno období
}


def max_sluzeb(model, p):
    """Lékař má v jednom dni / týdnu / celém období nejvýše 'pocet' služeb."""
    jmena = model.lekari if p["lekar"] == "*" else [p["lekar"]]
    if not set(jmena) <= set(model.lekari):  # ochrana proti překlepu ve jméně
        raise ValueError(f"Neznámý lékař: {p['lekar']}")
    klic = [OBDOBI[p["za"]](den) for den, _ in model.sloty]

    def plati(rozvrh):
        # Stačí zkontrolovat období, do kterého patří naposledy obsazený slot.
        posledni = klic[len(rozvrh) - 1]
        skupiny = [s for i, s in enumerate(rozvrh) if klic[i] == posledni]
        return all(sum(j in s for s in skupiny) <= p["pocet"] for j in jmena)

    return plati


# Nové pravidlo = nová funkce a jeden řádek zde.
PRAVIDLA = {"max_sluzeb": max_sluzeb}


class Model:
    def __init__(self, data):
        self.lekari = data["lekari"]
        start = date.fromisoformat(data["obdobi"]["od"])
        # Slot = jedna směna jednoho dne, v časovém pořadí.
        self.sloty = [(start + timedelta(days=i), smena)
                      for i in range(data["obdobi"]["dny"])
                      for smena in data["smeny"]]

        print(f"SLOTY: {self.sloty}")

        # Doména slotu = všechny skupiny (n-tice jmen) požadované velikosti.
        self.domeny = [list(combinations(self.lekari, data["obsazeni"][smena]))
                       for _, smena in self.sloty]
        print(f"Domeny: {self.domeny}")

        self.pravidla = []
        for p in data["pravidla"]:
            if p["typ"] not in PRAVIDLA:
                # Neznámé pravidlo se nesmí potichu ignorovat.
                raise ValueError(f"Neznámý typ pravidla: {p['typ']}")
            self.pravidla.append(PRAVIDLA[p["typ"]](self, p))

