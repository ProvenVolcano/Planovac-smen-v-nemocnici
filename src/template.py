"""Empty template of the input file."""
import json

# Every rule type once, with all keys (optional ones too).
RULES = [
    {"type": "max_shifts", "doctor": [], "count": 0, "per": "", "shift": ""},
    {"type": "min_shifts", "doctor": [], "count": 0, "per": "", "shift": ""},
    {"type": "unavailability", "doctor": [], "days": [],
     "except": [{"day": "", "nth": 0}]},
    {"type": "absence", "doctor": [], "from": "", "length": 0},
    {"type": "only_shift", "doctor": [], "shift": "", "from": "", "to": "", "days": []},
    {"type": "forbid_after", "doctor": [], "first": "", "second": ""},
    {"type": "max_consecutive_days", "doctor": [], "shift": "", "count": 0},
    {"type": "min_certified", "certification": "", "shift": "", "count": 0},
    {"type": "together", "doctor": [], "mode": "", "others": [],
     "from": "", "to": "", "days": []},
]

# Staffing of one shift: the default count and optional different days.
STAFFING = {"default": 0, "mon": 0, "tue": 0, "wed": 0, "thu": 0, "fri": 0,
            "sat": 0, "sun": 0}

TEMPLATE = {
    "period": {"from": "", "length": 0},
    "shifts": ["day", "night"],  # the keys in staffing are named after these
    "doctors": [{"id": "", "name": ""}],
    "certifications": [{"name": "", "doctors": []}],
    "preferences": [{"doctor": [], "shift": ""}],
    "staffing": {"day": STAFFING, "night": STAFFING},
    "rules": RULES,
}


def create_template(path):
    """
    Writes the empty input template into a new file.

    :param path: Path of the file, which must not exist yet.
    """

    if not path:
        raise ValueError("Usage: template <file>")

    # "x" never overwrites an existing (maybe already filled in) file.
    with open(path, "x", encoding="utf-8") as file:
        json.dump(TEMPLATE, file, ensure_ascii=False, indent=2)
