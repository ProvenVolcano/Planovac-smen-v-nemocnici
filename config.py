"""Loading and checking of the input file."""
import json

REQUIRED_KEYS = {"period", "shifts", "doctors", "staffing", "rules"}
OPTIONAL_KEYS = {"certifications", "preferences"}


def load_config(path):
    """
    Loads a JSON input file and checks its basic structure.

    :param path: Path of the input file.
    :return: Dictionary with the loaded input data.
    """

    with open(path, encoding="utf-8") as file:
        data = json.load(file)

    # Without the optional keys, exactly the required ones must remain.
    if set(data) - OPTIONAL_KEYS != REQUIRED_KEYS:
        raise ValueError(f"The file must contain these keys: {sorted(REQUIRED_KEYS)}, "
                         "optionally certifications and preferences")

    if set(data["staffing"]) != set(data["shifts"]):
        raise ValueError("Staffing must be given for every shift and no other.")

    return data
