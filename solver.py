"""Backtracking. Knows nothing about processes or the console."""


def solve(model, prefix=(), depth=None, on_node=None):
    """Yields all valid completions of the prefix up to the given depth.

    The prefix must itself be valid (created by this function).
    on_node() is called in every node; it can stop the search by raising an exception.
    """

    # Without a given depth all slots are filled.
    if depth is None:
        target = len(model.slots)
    else:
        target = depth

    schedule = list(prefix)

    def search():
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
