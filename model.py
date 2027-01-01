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
    """
    Turns a staffing setting into a count for each weekday.

    :param staffing: A number, or a dictionary with the key default and optional weekday
        keys.
    :return: List of 7 doctor counts, Monday to Sunday.
    """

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
    """
    Checks that a rule has exactly the expected keys.

    :param rule: Rule dictionary from the input file.
    :param keys: Names of the keys expected besides type.
    """

    expected = {"type", *keys}
    if set(rule) != expected:  # a typo in a key must not be ignored
        raise ValueError(f"Rule {rule['type']} must have the keys: {sorted(expected)}")


def is_exception(day, exception):
    """
    Tells whether a date is e.g. the second Monday or the last Sunday of its month.

    :param day: Date to examine.
    :param exception: Dictionary with the keys day and nth.
    :return: True if the date matches the exception, otherwise False.
    """

    if DAYS[day.weekday()] != exception["day"]:
        return False

    if exception["nth"] == "last":
        return (day + timedelta(days=7)).month != day.month

    return (day.day - 1) // 7 + 1 == exception["nth"]  # days 1-7 are first, 8-14 second...


def select_doctors(model, rule, *keys):
    """
    Checks the keys of a rule and finds the doctors it applies to.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :param keys: Names of the keys expected besides type and doctor.
    :return: List of doctor IDs.
    """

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
    """
    Checks that a shift name exists.

    :param model: The Model being built.
    :param shift: Shift name to check.
    """

    if shift not in model.shifts:
        raise ValueError(f"Unknown shift: {shift}")


def validity(model, rule):
    """
    Handles the optional keys from, to and days of a rule.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: Tuple (rule without these keys, list with True or False for every slot
        saying whether the rule is valid there).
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
    """
    Handles the optional key shift of a rule.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: Tuple (rule without shift, list with True or False for every slot saying
        whether it counts).
    """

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
    """
    Builds the rule: at most count shifts per day, week or whole period.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

    required, counted = optional_shift(model, rule)
    names = select_doctors(model, required, "count", "per")

    period_of = []
    for day, _ in model.slots:
        period_of.append(PERIODS[rule["per"]](day))

    def check(schedule):
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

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
    """
    Builds the rule: at least count shifts per week or whole period.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

    required, counted = optional_shift(model, rule)
    names = select_doctors(model, required, "count", "per")

    period_of = []
    for day, _ in model.slots:
        period_of.append(PERIODS[rule["per"]](day))

    def check(schedule):
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: False if the minimum can no longer be reached, otherwise True.
        """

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
    """
    Builds the rule: no work on the given weekdays, apart from the exceptions.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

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
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

        # Older slots have already passed, checking the last one is enough.
        if not forbidden[len(schedule) - 1]:
            return True
        return not any(j in schedule[-1] for j in names)

    return check


def absence(model, rule):
    """
    Builds the rule: away from a date for a number of calendar days.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

    names = select_doctors(model, rule, "from", "length")

    if not isinstance(rule["length"], int) or rule["length"] < 1:
        raise ValueError("The length must be a positive whole number.")

    start = date.fromisoformat(rule["from"])
    end = start + timedelta(days=rule["length"])  # first day the doctor is back

    forbidden = []
    for day, _ in model.slots:
        forbidden.append(start <= day < end)

    def check(schedule):
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

        if not forbidden[len(schedule) - 1]:
            return True

        return not any(j in schedule[-1] for j in names)

    return check


def only_shift(model, rule):
    """
    Builds the rule: only the given shift may be worked while the rule is valid.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

    required, valid_in = validity(model, rule)
    names = select_doctors(model, required, "shift")
    check_shift(model, rule["shift"])

    forbidden = []
    for valid, (_, current_shift) in zip(valid_in, model.slots):
        forbidden.append(valid and current_shift != rule["shift"])

    def check(schedule):
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

        if not forbidden[len(schedule) - 1]:
            return True

        return not any(j in schedule[-1] for j in names)

    return check


def forbid_after(model, rule):
    """
    Builds the rule: after the shift first, no shift second on the next day.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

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
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

        i = yesterday[len(schedule) - 1]
        if i is None:
            return True

        return not any(j in schedule[-1] and j in schedule[i] for j in names)

    return check


def max_consecutive_days(model, rule):
    """
    Builds the rule: at most count days in a row on the given shift.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

    names = select_doctors(model, rule, "shift", "count")

    if rule["shift"] != "*":
        check_shift(model, rule["shift"])

    if not isinstance(rule["count"], int) or rule["count"] < 0:
        raise ValueError("The count must be a non-negative whole number.")

    applies = []
    for _, shift in model.slots:
        applies.append(rule["shift"] in ("*", shift))

    def check(schedule):
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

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
    """
    Builds the rule: at least count certified doctors on a shift.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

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
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

        if not applies[len(schedule) - 1]:
            return True

        holder_count = 0
        for doctor in schedule[-1]:
            if doctor in holders:
                holder_count += 1

        return holder_count >= rule["count"]

    return check


def together(model, rule):
    """
    Builds the rule: work only with, or never with, the listed doctors.

    :param model: The Model being built.
    :param rule: Rule dictionary from the input file.
    :return: A function check(schedule) that tells whether the rule still holds.
    """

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
        """
        Checks the rule after the last slot has been filled.

        :param schedule: Partial schedule, one tuple of doctor IDs per filled slot.
        :return: True if the last filled slot does not break the rule, otherwise False.
        """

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
        """
        Builds slots, domains, preferences and rules from the input data.

        :param data: Dictionary loaded from the input file.
        """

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
        """
        Rates a group on one shift: +1 for a preferred shift, -1 for the other one.

        :param shift: Shift name.
        :param group: Tuple of doctor IDs.
        :return: Number of points of the group.
        """

        result = 0

        for i in group:
            if i in self.preferences:
                if self.preferences[i] == shift:
                    result += 1
                else:
                    result -= 1

        return result

    def score(self, schedule):
        """
        Rates a whole schedule according to the preferences.

        :param schedule: Complete schedule, one tuple of doctor IDs per slot.
        :return: Sum of points of all slots.
        """

        result = 0

        for (_, shift), group in zip(self.slots, schedule):
            result += self.points(shift, group)

        return result

    def label(self, ident):
        """
        Creates the text shown to people for a doctor.

        :param ident: Doctor ID.
        :return: The name, followed by the ID if they differ.
        """

        name = self.names[ident]
        return name if name == ident else f"{name} [{ident}]"
