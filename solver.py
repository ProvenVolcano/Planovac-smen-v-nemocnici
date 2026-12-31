"""Backtracking. O procesech ani o konzoli nic neví."""


def res(model, prefix=(), hloubka=None, kontrola=None):
    """Postupně vrací všechna přípustná doplnění prefixu do dané hloubky.

    Prefix musí být sám přípustný (vznikl touto funkcí).
    kontrola() se volá v každém uzlu; výjimkou může hledání přerušit.
    """

    # Bez zadané hloubky se obsazují všechny sloty.
    if hloubka is None:
        cil = len(model.sloty)
    else:
        cil = hloubka

    rozvrh = list(prefix)

    def projdi():
        if kontrola:
            kontrola()

        if len(rozvrh) == cil:
            yield tuple(rozvrh)  # kopie, protože rozvrh se dál mění
            return

        # Zkusíme všechny skupiny lékařů pro další volný slot.
        for skupina in model.domeny[len(rozvrh)]:
            rozvrh.append(skupina)

            if all(plati(rozvrh) for plati in model.pravidla):
                yield from projdi()

            rozvrh.pop()  # krok zpět

    yield from projdi()
