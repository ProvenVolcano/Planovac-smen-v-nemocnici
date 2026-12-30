"""Ukládání výsledků."""
import json


def uloz(cesta, model, reseni):
    """Zapíše jeden rozpis na řádek (formát JSON Lines)."""
    # Režim "x" odmítne přepsat existující soubor.
    with open(cesta, "x", encoding="utf-8") as soubor:
        for rozvrh in reseni:
            sluzby = [{"datum": den.isoformat(), "smena": smena, "lekari": [{"id": i, "jmeno": model.jmena[i]} for i in skupina]}
                      for (den, smena), skupina in zip(model.sloty, rozvrh)]
            soubor.write(json.dumps(sluzby, ensure_ascii=False) + "\n")