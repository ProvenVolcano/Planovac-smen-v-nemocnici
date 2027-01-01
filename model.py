"""Turns the input data into slots, domains and rules."""
from datetime import date, timedelta
from itertools import combinations

# How to tell from a date which period a shift belongs to.
PERIODS = {
    "day": lambda d: d,
    "week": lambda d: d.isocalendar()[:2],  # (year, week number)
    "period": lambda d: None,               # everything is one period
}

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]  # same order as date.weekday()


def counts_by_weekday(staffing):
    """Turns a number or a dictionary into a list of 7 doctor counts (mon to sun)."""

    if isinstance(staffing, int):  # one number applies to all days
        staffing = {"default": staffing}

    allowed_keys = {"default", *DAYS}
    if "default" not in staffing or not set(staffing) <= allowed_keys:
        raise ValueError(f"Staffing needs the key default and optionally days: {', '.join(DAYS)}")

    counts = []
    for day in DAYS:
        count = staffing.get(day, staffing["default"])
        counts.append(count)

    return counts


def check_keys(rule, *keys):
    expected = {"type", *keys}
    if set(rule) != expected:  # a typo in a key must not be ignored
        raise ValueError(f"Rule {rule['type']} must have the keys: {sorted(expected)}")


def is_exception(day, exception):
    """Is the date e.g. the second Monday or the last Sunday of the month?"""

    if DAYS[day.weekday()] != exception["day"]:
        return False

    if exception["nth"] == "last":
        return (day + timedelta(days=7)).month != day.month

    return (day.day - 1) // 7 + 1 == exception["nth"]  # days 1-7 are first, 8-14 second...


def select_doctors(model, rule, *keys):
    """Checks the keys of a rule and returns the IDs of the doctors it applies to."""

    check_keys(rule, "doctor", *keys)
    selection = rule["doctor"]  # one ID, a list of IDs, or "*"
    if selection == "*":
        return model.doctors

    if isinstance(selection, str):
        selection = [selection]

    if not isinstance(selection, list) or not selection:
        raise ValueError("doctor must be an ID, a non-empty list of IDs, or *")

    unknown = []
    for ident in selection:
        if ident not in model.doctors:
            unknown.append(ident)

    if unknown:
        raise ValueError(f"Unknown doctors: {unknown}")

    return selection


def check_shift(model, shift):
    if shift not in model.shifts:
        raise ValueError(f"Unknown shift: {shift}")


def validity(model, rule):
    """Handles the optional 'from', 'to' and 'days'.

    Returns the rule without these keys and True/False for every slot (is it valid there).
    """

    # A missing date means the rule is not limited on that side.
    start = date.fromisoformat(rule["from"]) if "from" in rule else date.min
    end = date.fromisoformat(rule["to"]) if "to" in rule else date.max

    days = rule.get("days", DAYS)

    if start > end:
        raise ValueError("The date 'from' is later than 'to'.")

    if not days or not set(days) <= set(DAYS):
        raise ValueError(f"Give days as a list of: {', '.join(DAYS)}")

    rest = {}
    for key, value in rule.items():
        if key not in ("from", "to", "days"):
            rest[key] = value

    valid_in = []
    for day, _ in model.slots:
        valid = start <= day <= end and DAYS[day.weekday()] in days
        valid_in.append(valid)

    return rest, valid_in


def optional_shift(model, rule):
    """Returns the rule without 'shift' and for every slot whether it counts."""

    shift = rule.get("shift", "*")  # if not given, all shifts count
    if shift != "*":
        check_shift(model, shift)

    rest = {}
    for key, value in rule.items():
        if key != "shift":
            rest[key] = value

    counted = []
    for _, current_shift in model.slots:
        counted.append(shift in ("*", current_shift))

    return rest, counted


def max_shifts(model, rule):
    """A doctor has at most 'count' shifts per day / week / whole period."""

    required, counted = optional_shift(model, rule)
    names = select_doctors(model, required, "count", "per")

    period_of = []
    for day, _ in model.slots:
        period_of.append(PERIODS[rule["per"]](day))

    def check(schedule):
        # It is enough to check the period of the most recently filled slot.
        last = period_of[len(schedule) - 1]
        groups = []

        for i, group in enumerate(schedule):
            if period_of[i] == last and counted[i]:
                groups.append(group)

        for doctor in names:
            worked = sum(doctor in group for group in groups)
            if worked > rule["count"]:
                return False

        return True

    return check


def min_shifts(model, rule):
    """A doctor has at least 'count' shifts per week / whole period."""

    required, counted = optional_shift(model, rule)
    names = select_doctors(model, required, "count", "per")

    period_of = []
    for day, _ in model.slots:
        period_of.append(PERIODS[rule["per"]](day))

    def check(schedule):
        last = len(schedule) - 1
        groups = []

        for i, group in enumerate(schedule):
            if period_of[i] == period_of[last] and counted[i]:
                groups.append(group)

        # How many countable slots of this period are still empty.
        remaining = 0
        for i in range(last + 1, len(period_of)):
            if period_of[i] == period_of[last] and counted[i]:
                remaining += 1

        # Reject only when even all remaining slots cannot reach the minimum.
        for doctor in names:
            worked = sum(doctor in group for group in groups)
            if worked + remaining < rule["count"]:
                return False

        return True

    return check


def unavailability(model, rule):
    """A doctor must not work on the given weekdays, apart from those in 'except'."""

    required = {}  # except is optional
    for key, value in rule.items():
        if key != "except":
            required[key] = value

    names = select_doctors(model, required, "days")

    exceptions = rule.get("except", [])
    for e in exceptions:
        if (set(e) != {"day", "nth"} or e["day"] not in rule["days"]
                or e["nth"] not in (1, 2, 3, 4, 5, "last")):

            raise ValueError(f"Bad exception: {e} (day must be in 'days', nth is 1 to 5 or last)")

    if not set(rule["days"]) <= set(DAYS):
        raise ValueError(f"Give days as: {', '.join(DAYS)}")

    # For every slot in advance: is it a day the doctor cannot work?
    forbidden = []
    for day, _ in model.slots:
        is_forbidden_day = DAYS[day.weekday()] in rule["days"]
        has_exception = any(is_exception(day, e) for e in exceptions)
        forbidden.append(is_forbidden_day and not has_exception)

    def check(schedule):
        # Older slots have already passed, checking the last one is enough.
        if not forbidden[len(schedule) - 1]:
            return True
        return not any(j in schedule[-1] for j in names)

    return check


def absence(model, rule):
    """A doctor is away from the date 'from' for 'length' calendar days."""

    names = select_doctors(model, rule, "from", "length")

    if not isinstance(rule["length"], int) or rule["length"] < 1:
        raise ValueError("The length must be a positive whole number.")

    start = date.fromisoformat(rule["from"])
    end = start + timedelta(days=rule["length"])  # first day the doctor is back

    forbidden = []
    for day, _ in model.slots:
        forbidden.append(start <= day < end)

    def check(schedule):
        if not forbidden[len(schedule) - 1]:
            return True

        return not any(j in schedule[-1] for j in names)

    return check


def only_shift(model, rule):
    """A doctor may work only the given shift (while the rule is valid)."""

    required, valid_in = validity(model, rule)
    names = select_doctors(model, required, "shift")
    check_shift(model, rule["shift"])

    forbidden = []
    for valid, (_, current_shift) in zip(valid_in, model.slots):
        forbidden.append(valid and current_shift != rule["shift"])

    def check(schedule):
        if not forbidden[len(schedule) - 1]:
            return True

        return not any(j in schedule[-1] for j in names)

    return check


def forbid_after(model, rule):
    """After the shift 'first', no shift 'second' on the following day."""

    names = select_doctors(model, rule, "first", "second")
    check_shift(model, rule["first"])
    check_shift(model, rule["second"])

    position = {}
    for i, slot in enumerate(model.slots):
        position[slot] = i

    # For every slot the index of yesterday's conflicting shift (or None).
    yesterday = []
    for day, shift in model.slots:
        if shift == rule["second"]:
            previous_slot = (day - timedelta(days=1), rule["first"])
            yesterday.append(position.get(previous_slot))
        else:
            yesterday.append(None)

    def check(schedule):
        i = yesterday[len(schedule) - 1]
        if i is None:
            return True

        return not any(j in schedule[-1] and j in schedule[i] for j in names)

    return check


def max_consecutive_days(model, rule):
    """A doctor works at most 'count' days in a row on shift 'shift' ('*' = any)."""

    names = select_doctors(model, rule, "shift", "count")

    if rule["shift"] != "*":
        check_shift(model, rule["shift"])

    if not isinstance(rule["count"], int) or rule["count"] < 0:
        raise ValueError("The count must be a non-negative whole number.")

    applies = []
    for _, shift in model.slots:
        applies.append(rule["shift"] in ("*", shift))

    def check(schedule):
        last = len(schedule) - 1

        if not applies[last]:
            return True

        for j in names:
            if j not in schedule[last]:
                continue  # this slot did not change the doctor's streak

            worked_days = set()
            for i, group in enumerate(schedule):
                if applies[i] and j in group:
                    worked_days.add(model.slots[i][0])

            day, streak = model.slots[last][0], 0
            while day in worked_days:  # count days backwards without a gap
                streak += 1
                day -= timedelta(days=1)

            if streak > rule["count"]:
                return False

        return True

    return check


def min_certified(model, rule):
    """A shift needs at least 'count' doctors with the given certification."""

    check_keys(rule, "certification", "shift", "count")
    if rule["shift"] != "*":
        check_shift(model, rule["shift"])

    holders = model.certifications.get(rule["certification"], [])
    if not holders:  # most likely a typo in the certification name
        raise ValueError(f"No doctor has the certification {rule['certification']}.")

    applies = []
    for _, shift in model.slots:
        applies.append(rule["shift"] in ("*", shift))

    def check(schedule):
        if not applies[len(schedule) - 1]:
            return True

        holder_count = 0
        for doctor in schedule[-1]:
            if doctor in holders:
                holder_count += 1

        return holder_count >= rule["count"]

    return check


def together(model, rule):
    """Mode 'with': works only with someone from 'others'. Mode 'without': with none of them."""

    required, valid_in = validity(model, rule)
    names = select_doctors(model, required, "mode", "others")
    others = rule["others"]

    if rule["mode"] not in ("with", "without"):
        raise ValueError("The mode must be 'with' or 'without'.")

    if not others or not set(others) <= set(model.doctors):
        raise ValueError(f"Bad list of doctors: {others}")

    if any(set(others) == {j} for j in names):
        raise ValueError("A doctor cannot have the rule together only with themselves.")

    def check(schedule):
        if not valid_in[len(schedule) - 1]:
            return True

        group = schedule[-1]
        for doctor in names:
            if doctor in group:
                met = False

                for other in others:

                    if other != doctor and other in group:
                        met = True
                        break

                if met != (rule["mode"] == "with"):
                    return False

        return True

    return check


# New rule = new function and one line here.
RULES = {
    "max_shifts": max_shifts,
    "min_shifts": min_shifts,
    "unavailability": unavailability,
    "absence": absence,
    "only_shift": only_shift,
    "forbid_after": forbid_after,
    "max_consecutive_days": max_consecutive_days,
    "min_certified": min_certified,
    "together": together,
}


class Model:
    def __init__(self, data):
        # Inside the program a doctor is known only by ID; the name is for output.
        self.doctors, self.names = [], {}

        for doctor in data["doctors"]:
            if isinstance(doctor, str):  # plain text = both ID and name
                doctor = {"id": doctor, "name": doctor}

            if set(doctor) != {"id", "name"}:
                raise ValueError(f"A doctor must have the keys id and name: {doctor}")

            ident = doctor["id"]
            if not isinstance(ident, str) or ident == "*":
                raise ValueError(f"An ID must be text and must not be *: {ident}")

            if ident in self.names:
                raise ValueError(f"Duplicate ID: {ident}")

            self.doctors.append(ident)
            self.names[ident] = doctor["name"]

        self.certifications = {}  # certification name -> IDs of its holders
        for c in data.get("certifications", []):
            if set(c) != {"name", "doctors"}:
                raise ValueError("A certification must have the keys: name, doctors")

            if c["name"] in self.certifications:
                raise ValueError(f"Certification listed twice: {c['name']}")

            unknown = set(c["doctors"]) - set(self.doctors)
            if unknown:
                raise ValueError(f"Unknown doctors in certification: {sorted(unknown)}")

            self.certifications[c["name"]] = c["doctors"]

        self.shifts = data["shifts"]
        start = date.fromisoformat(data["period"]["from"])

        # Slot = one shift of one day, in time order.
        self.slots = []
        for i in range(data["period"]["length"]):
            day = start + timedelta(days=i)

            for shift in self.shifts:
                self.slots.append((day, shift))

        self.preferences = {}  # doctor ID -> preferred shift
        for p in data.get("preferences", []):
            entry = {"type": "preference", **p}  # to reuse the same check as for rules
            names = select_doctors(self, entry, "shift")
            check_shift(self, p["shift"])

            for ident in names:
                if ident in self.preferences:
                    raise ValueError(f"A doctor has two preferences: {ident}")

                self.preferences[ident] = p["shift"]

        counts = {}
        for shift in self.shifts:
            counts[shift] = counts_by_weekday(data["staffing"][shift])

        # Domain of a slot = all groups (tuples of IDs) of the required size.
        self.domains = []

        for day, shift in self.slots:
            # Find out how many doctors we need
            count = counts[shift][day.weekday()]

            # Create all possible groups of doctors
            doctor_groups = combinations(self.doctors, count)

            # Groups with more points are tried first (mainly because of LIMIT)
            sorted_groups = sorted(
                doctor_groups,
                key=lambda group: self.points(shift, group),
                reverse=True
            )

            self.domains.append(sorted_groups)

        self.rules = []
        for rule in data["rules"]:
            if rule["type"] not in RULES:
                # An unknown rule must not be silently ignored.
                raise ValueError(f"Unknown rule type: {rule['type']}")

            self.rules.append(RULES[rule["type"]](self, rule))

    def points(self, shift, group):
        """+1 for a doctor on the preferred shift, -1 on the other one, 0 without preference."""
        result = 0

        for i in group:
            if i in self.preferences:
                if self.preferences[i] == shift:
                    result += 1
                else:
                    result -= 1

        return result

    def score(self, schedule):
        result = 0

        for (_, shift), group in zip(self.slots, schedule):
            result += self.points(shift, group)

        return result

    def label(self, ident):
        """Text for people: the name, plus the ID if they differ."""
        name = self.names[ident]
        return name if name == ident else f"{name} [{ident}]"
