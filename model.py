"""Převod vstupních dat na sloty, domény a pravidla."""
from datetime import date, timedelta
from itertools import combinations

# Jak z data poznat, do kterého období směna patří.
OBDOBI = {
    "den": lambda d: d,
    "tyden": lambda d: d.isocalendar()[:2],  # (rok, číslo týdne)
    "obdobi": lambda d: None,                # všechno je jedno období
}

DNY = ["po", "ut", "st", "ct", "pa", "so", "ne"]  # pořadí jako date.weekday()


def pocty_po_dnech(zadani):
    """Z čísla nebo slovníku udělá seznam 7 počtů lékařů (po až ne)."""

    # TODO: kontrola zapornych cisel
    if isinstance(zadani, int):  # jedno číslo platí pro všechny dny
        zadani = {"vychozi": zadani}

    povolene_klice = {"vychozi", *DNY}
    if "vychozi" not in zadani or not set(zadani) <= povolene_klice:
        raise ValueError(f"Obsazení má mít klíč vychozi a případně dny: {', '.join(DNY)}")

    pocty = []
    for den in DNY:
        pocet = zadani.get(den, zadani["vychozi"])
        pocty.append(pocet)

    return pocty


def zkontroluj_klice(p, *klice):
    ocekavane = {"typ", *klice}
    if set(p) != ocekavane:  # překlep v klíči se nesmí ignorovat
        raise ValueError(f"Pravidlo {p['typ']} má mít klíče: {sorted(ocekavane)}")


def je_vyjimka(den, v):
    """Je datum např. druhé pondělí nebo poslední neděle v měsíci?"""

    if DNY[den.weekday()] != v["den"]:
        return False

    if v["poradi"] == "posledni":
        return (den + timedelta(days=7)).month != den.month

    return (den.day - 1) // 7 + 1 == v["poradi"]  # dny 1-7 jsou první, 8-14 druhé...


def vyber_lekare(model, p, *klice):
    """Zkontroluje klíče pravidla a vrátí ID lékařů, kterých se týká."""

    zkontroluj_klice(p, "lekar", *klice)
    vyber = p["lekar"]  # jedno ID, seznam ID, nebo "*"
    if vyber == "*":
        return model.lekari

    if isinstance(vyber, str):
        vyber = [vyber]

    if not isinstance(vyber, list) or not vyber:
        raise ValueError("lekar musí být ID, neprázdný seznam ID, nebo *")

    neznami = []
    for ident in vyber:
        if ident not in model.lekari:
            neznami.append(ident)

    if neznami:
        raise ValueError(f"Neznámí lékaři: {neznami}")

    return vyber


def zkontroluj_smenu(model, smena):
    if smena not in model.smeny:
        raise ValueError(f"Neznámá směna: {smena}")


def platnost(model, p):
    """Zpracuje nepovinné 'od', 'do' a 'dny'.

    Vrací pravidlo bez těchto klíčů a pro každý slot True/False, zda tam platí.
    """

    # Chybějící datum znamená, že z té strany pravidlo omezené není.
    od = date.fromisoformat(p["od"]) if "od" in p else date.min
    do = date.fromisoformat(p["do"]) if "do" in p else date.max

    dny = p.get("dny", DNY)

    if od > do:
        raise ValueError("Datum 'od' je později než 'do'.")

    if not dny or not set(dny) <= set(DNY):
        raise ValueError(f"Dny zadávej jako seznam z: {', '.join(DNY)}")

    zbytek = {}
    for klic, hodnota in p.items():
        if klic not in ("od", "do", "dny"):
            zbytek[klic] = hodnota

    plati_v = []
    for den, _ in model.sloty:
        plati = od <= den <= do and DNY[den.weekday()] in dny
        plati_v.append(plati)

    return zbytek, plati_v


def volitelna_smena(model, p):
    """Vrátí pravidlo bez 'smena' a pro každý slot, zda se do pravidla počítá."""

    smena = p.get("smena", "*")  # bez uvedení se počítají všechny směny
    if smena != "*":
        zkontroluj_smenu(model, smena)

    zbytek = {}
    for klic, hodnota in p.items():
        if klic != "smena":
            zbytek[klic] = hodnota

    pocita_se = []
    for _, aktualni_smena in model.sloty:
        pocita_se.append(smena in ("*", aktualni_smena))

    return zbytek, pocita_se


def max_sluzeb(model, p):
    """Lékař má v jednom dni / týdnu / celém období nejvýše 'pocet' služeb."""

    povinne, pocita_se = volitelna_smena(model, p)
    jmena = vyber_lekare(model, povinne, "pocet", "za")

    klic = []
    for den, _ in model.sloty:
        klic.append(OBDOBI[p["za"]](den))

    def plati(rozvrh):
        # Stačí zkontrolovat období, do kterého patří naposledy obsazený slot.
        posledni = klic[len(rozvrh) - 1]
        skupiny = []

        for i, skupina in enumerate(rozvrh):
            if klic[i] == posledni and pocita_se[i]:
                skupiny.append(skupina)

        for lekar in jmena:
            odslouzeno = sum(lekar in skupina for skupina in skupiny)
            if odslouzeno > p["pocet"]:
                return False

        return True

    return plati


def min_sluzeb(model, p):
    """Lékař má za týden / celé období alespoň 'pocet' služeb."""

    povinne, pocita_se = volitelna_smena(model, p)
    jmena = vyber_lekare(model, povinne, "pocet", "za")

    klic = []
    for den, _ in model.sloty:
        klic.append(OBDOBI[p["za"]](den))

    def plati(rozvrh):
        posledni = len(rozvrh) - 1
        skupiny = []

        for i, skupina in enumerate(rozvrh):
            if klic[i] == klic[posledni] and pocita_se[i]:
                skupiny.append(skupina)

        # Kolik započitatelných slotů v tomto období ještě není obsazeno.
        zbyva = 0
        for i in range(posledni + 1, len(klic)):
            if klic[i] == klic[posledni] and pocita_se[i]:
                zbyva += 1

        # Zamítnout, jen když minimum nesplní ani všechny zbývající sloty.
        for lekar in jmena:
            odslouzeno = sum(lekar in skupina for skupina in skupiny)
            if odslouzeno + zbyva < p["pocet"]:
                return False

        return True

    return plati


def nedostupnost(model, p):
    """Lékař nesmí sloužit v uvedené dny týdne, kromě výjimek v 'krome'."""

    povinne = {}  # krome je nepovinné
    for klic, hodnota in p.items():
        if klic != "krome":
            povinne[klic] = hodnota

    jmena = vyber_lekare(model, povinne, "dny")

    krome = p.get("krome", [])
    for v in krome:
        if (set(v) != {"den", "poradi"} or v["den"] not in p["dny"]
                or v["poradi"] not in (1, 2, 3, 4, 5, "posledni")):

            raise ValueError(f"Špatná výjimka: {v} (den musí být v 'dny', poradi 1 až 5 nebo posledni)")

    if not set(p["dny"]) <= set(DNY):
        raise ValueError(f"Dny zadávej jako: {', '.join(DNY)}")

    # Pro každý slot předem: je to den, kdy lékař nemůže?
    zakazano = []
    for den, _ in model.sloty:
        je_zakazany_den = DNY[den.weekday()] in p["dny"]
        ma_vyjimku = any(je_vyjimka(den, vyjimka) for vyjimka in krome)
        zakazano.append(je_zakazany_den and not ma_vyjimku)

    def plati(rozvrh):
        # Starší sloty už prošly, stačí zkontrolovat poslední.
        if not zakazano[len(rozvrh) - 1]:
            return True
        return not any(j in rozvrh[-1] for j in jmena)

    return plati


def nepritomnost(model, p):
    """Lékař chybí od data 'od' po dobu 'dni' kalendářních dní."""

    jmena = vyber_lekare(model, p, "od", "dni")

    if not isinstance(p["dni"], int) or p["dni"] < 1:
        raise ValueError("Počet dní musí být celé kladné číslo.")

    od = date.fromisoformat(p["od"])
    do = od + timedelta(days=p["dni"])  # první den, kdy už zase může

    zakazano = []
    for den, _ in model.sloty:
        zakazano.append(od <= den < do)

    def plati(rozvrh):
        if not zakazano[len(rozvrh) - 1]:
            return True

        return not any(j in rozvrh[-1] for j in jmena)

    return plati


def jen_smena(model, p):
    """Lékař smí sloužit jen uvedenou směnu (v době platnosti pravidla)."""

    povinne, plati_v = platnost(model, p)
    jmena = vyber_lekare(model, povinne, "smena")
    zkontroluj_smenu(model, p["smena"])

    zakazano = []
    for plati, (_, aktualni_smena) in zip(plati_v, model.sloty):
        zakazano.append(plati and aktualni_smena != p["smena"])

    def plati(rozvrh):
        if not zakazano[len(rozvrh) - 1]:
            return True

        return not any(j in rozvrh[-1] for j in jmena)

    return plati


def zakaz_po(model, p):
    """Po směně 'prvni' nesmí lékař následující den na směnu 'druha'."""

    jmena = vyber_lekare(model, p, "prvni", "druha")
    zkontroluj_smenu(model, p["prvni"])
    zkontroluj_smenu(model, p["druha"])

    poradi = {}
    for i, slot in enumerate(model.sloty):
        poradi[slot] = i

    # Ke každému slotu index včerejší směny, se kterou koliduje (nebo None).
    vcera = []
    for den, smena in model.sloty:
        if smena == p["druha"]:
            vcerejsi_slot = (den - timedelta(days=1), p["prvni"])
            vcera.append(poradi.get(vcerejsi_slot))
        else:
            vcera.append(None)

    def plati(rozvrh):
        i = vcera[len(rozvrh) - 1]
        if i is None:
            return True

        return not any(j in rozvrh[-1] and j in rozvrh[i] for j in jmena)

    return plati


def max_dnu_v_rade(model, p):
    """Lékař slouží nejvýše 'pocet' dní za sebou na směně 'smena' ('*' = jakékoli)."""

    jmena = vyber_lekare(model, p, "smena", "pocet")

    if p["smena"] != "*":
        zkontroluj_smenu(model, p["smena"])

    if not isinstance(p["pocet"], int) or p["pocet"] < 0:
        raise ValueError("Počet musí být celé nezáporné číslo.")

    tyka_se = []
    for _, smena in model.sloty:
        tyka_se.append(p["smena"] in ("*", smena))

    def plati(rozvrh):
        posledni = len(rozvrh) - 1

        if not tyka_se[posledni]:
            return True

        for j in jmena:
            if j not in rozvrh[posledni]:
                continue  # jeho řada se tímto slotem nezměnila

            odslouzene = set()
            for i, skupina in enumerate(rozvrh):
                if tyka_se[i] and j in skupina:
                    odslouzene.add(model.sloty[i][0])

            den, v_rade = model.sloty[posledni][0], 0
            while den in odslouzene:  # počítáme dny pozpátku bez mezery
                v_rade += 1
                den -= timedelta(days=1)

            if v_rade > p["pocet"]:
                return False

        return True

    return plati


def min_atestace(model, p):
    """Na směně musí být alespoň 'pocet' lékařů s danou atestací."""

    zkontroluj_klice(p, "atestace", "smena", "pocet")
    if p["smena"] != "*":
        zkontroluj_smenu(model, p["smena"])

    drzitele = model.atestace.get(p["atestace"], [])
    if not drzitele:  # nejspíš překlep v názvu atestace
        raise ValueError(f"Atestaci {p['atestace']} nemá žádný lékař.")

    tyka_se = []
    for _, smena in model.sloty:
        tyka_se.append(p["smena"] in ("*", smena))

    def plati(rozvrh):
        if not tyka_se[len(rozvrh) - 1]:
            return True

        pocet_drzitelu = 0
        for lekar in rozvrh[-1]:
            if lekar in drzitele:
                pocet_drzitelu += 1

        return pocet_drzitelu >= p["pocet"]

    return plati


def spolu(model, p):
    """Režim 'jen': lékař slouží jen s někým ze seznamu 's'. Režim 'ne': s nikým z něj."""

    povinne, plati_v = platnost(model, p)
    jmena = vyber_lekare(model, povinne, "rezim", "s")
    ostatni = p["s"]

    if p["rezim"] not in ("jen", "ne"):
        raise ValueError("Režim musí být 'jen' nebo 'ne'.")

    if not ostatni or not set(ostatni) <= set(model.lekari):
        raise ValueError(f"Špatný seznam lékařů: {ostatni}")

    if any(set(ostatni) == {j} for j in jmena):
        raise ValueError("Lékař nemůže mít pravidlo spolu jen sám se sebou.")

    def plati(rozvrh):
        if not plati_v[len(rozvrh) - 1]:
            return True

        skupina = rozvrh[-1]
        for lekar in jmena:
            if lekar in skupina:
                potkal = False

                for jiny_lekar in ostatni:

                    if jiny_lekar != lekar and jiny_lekar in skupina:
                        potkal = True
                        break

                if potkal != (p["rezim"] == "jen"):
                    return False

        return True

    return plati


# Nové pravidlo = nová funkce a jeden řádek zde.
PRAVIDLA = {
    "max_sluzeb": max_sluzeb,
    "min_sluzeb": min_sluzeb,
    "nedostupnost": nedostupnost,
    "nepritomnost": nepritomnost,
    "jen_smena": jen_smena,
    "zakaz_po": zakaz_po,
    "max_dnu_v_rade": max_dnu_v_rade,
    "min_atestace": min_atestace,
    "spolu": spolu,
}


class Model:
    def __init__(self, data):
        # Uvnitř programu se lékař pozná jen podle ID; jméno slouží k výpisu.
        self.lekari, self.jmena = [], {}

        for lekar in data["lekari"]:
            if isinstance(lekar, str):  # jen text = ID i jméno zároveň
                lekar = {"id": lekar, "jmeno": lekar}

            if set(lekar) != {"id", "jmeno"}:
                raise ValueError(f"Lékař má mít klíče id a jmeno: {lekar}")

            ident = lekar["id"]
            if not isinstance(ident, str) or ident == "*":
                raise ValueError(f"ID musí být text a nesmí to být *: {ident}")

            if ident in self.jmena:
                raise ValueError(f"ID se opakuje: {ident}")

            self.lekari.append(ident)
            self.jmena[ident] = lekar["jmeno"]

        self.atestace = {}  # název atestace -> ID lékařů, kteří ji mají
        for a in data.get("atestace", []):
            if set(a) != {"nazev", "lekari"}:
                raise ValueError("Atestace má mít klíče: nazev, lekari")

            if a["nazev"] in self.atestace:
                raise ValueError(f"Atestace je uvedena dvakrát: {a['nazev']}")

            neznami = set(a["lekari"]) - set(self.lekari)
            if neznami:
                raise ValueError(f"Neznámí lékaři v atestaci: {sorted(neznami)}")

            self.atestace[a["nazev"]] = a["lekari"]

        self.smeny = data["smeny"]
        start = date.fromisoformat(data["obdobi"]["od"])

        # Slot = jedna směna jednoho dne, v časovém pořadí.
        self.sloty = []
        for i in range(data["obdobi"]["dny"]):
            datum = start + timedelta(days=i)

            for smena in self.smeny:
                self.sloty.append((datum, smena))

        # Doména slotu = všechny skupiny (n-tice jmen) požadované velikosti.
        self.preference = {}  # ID lékaře -> směna, kterou má raději
        for x in data.get("preference", []):
            zaznam = {"typ": "preference", **x}  # kvůli stejné kontrole jako u pravidel
            jmena = vyber_lekare(self, zaznam, "smena")
            zkontroluj_smenu(self, x["smena"])

            for ident in jmena:
                if ident in self.preference:
                    raise ValueError(f"Lékař má dvě preference: {ident}")

                self.preference[ident] = x["smena"]

        pocty = {}
        for smena in self.smeny:
            pocty[smena] = pocty_po_dnech(data["obsazeni"][smena])

        # Skupiny s lepšími body se zkoušejí jako první (hlavně kvůli LIMIT).
        self.domeny = []

        for den, smena in self.sloty:
            # Zjistíme, kolik lékařů potřebujeme
            pocet = pocty[smena][den.weekday()]

            # Vytvoříme všechny možné skupiny lékařů
            kombinace_lekari = combinations(self.lekari, pocet)

            # Seřadíme skupiny podle získaných bodů
            serazene_skupiny = sorted(
                kombinace_lekari,
                key=lambda skupina: self.body(smena, skupina),
                reverse=True
            )

            # Uložíme výsledné skupiny
            self.domeny.append(serazene_skupiny)

        self.pravidla = []
        for p in data["pravidla"]:
            if p["typ"] not in PRAVIDLA:
                # Neznámé pravidlo se nesmí potichu ignorovat.
                raise ValueError(f"Neznámý typ pravidla: {p['typ']}")

            self.pravidla.append(PRAVIDLA[p["typ"]](self, p))

    def body(self, smena, skupina):
        """+1 za lékaře na oblíbené směně, -1 na té druhé, 0 bez preference."""
        vysledek = 0

        for i in skupina:
            if i in self.preference:
                if self.preference[i] == smena:
                    vysledek += 1
                else:
                    vysledek -= 1

        return vysledek

    def skore(self, rozvrh):
        vysledek = 0

        for (_, smena), skupina in zip(self.sloty, rozvrh):
            vysledek += self.body(smena, skupina)

        return vysledek

    def popis(self, ident):
        """Text pro člověka: jméno, a když se liší od ID, tak i ID."""
        jmeno = self.jmena[ident]
        return jmeno if jmeno == ident else f"{jmeno} [{ident}]"
