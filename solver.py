"""Backtracking. O procesech ani o konzoli nic neví."""


def res(model, prefix=(), hloubka=None):
    """Postupně vrací všechna přípustná doplnění prefixu do dané hloubky.

    Prefix musí být sám přípustný (vznikl touto funkcí).
    """
    cil = len(model.sloty) if hloubka is None else hloubka
    rozvrh = list(prefix)

    def projdi():
        if len(rozvrh) == cil:
            yield tuple(rozvrh)  # kopie, protože rozvrh se dál mění
            return
        for skupina in model.domeny[len(rozvrh)]:
            rozvrh.append(skupina)
            if all(plati(rozvrh) for plati in model.pravidla):
                yield from projdi()
            rozvrh.pop()  # krok zpět

    yield from projdi()
