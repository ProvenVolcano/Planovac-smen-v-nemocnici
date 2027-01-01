"""Backtracking. Knows nothing about processes or the console."""


def solve(model, prefix=(), depth=None, on_node=None):
    """
    Generates all valid completions of a prefix by backtracking.

    :param model: Model with slots, domains and rules.
    :param prefix: Already valid beginning of a schedule.
    :param depth: Number of slots to fill, None means all of them.
    :param on_node: Function called in every node; it may raise an exception to stop the
        search.
    :return: Tuples of groups, one group per slot.
    """

    # Without a given depth all slots are filled.
    if depth is None:
        target = len(model.slots)
    else:
        target = depth

    schedule = list(prefix)

    def search():
        """
        Extends the current schedule by one slot, recursively.

        :return: Tuples of groups, one group per slot.
        """

        if on_node:
            on_node()

        if len(schedule) == target:
            yield tuple(schedule)  # a copy, because schedule keeps changing
            return

        # Try all groups of doctors for the next free slot.
        for group in model.domains[len(schedule)]:
            schedule.append(group)

            if all(check(schedule) for check in model.rules):
                yield from search()

            schedule.pop()  # step back

    yield from search()
