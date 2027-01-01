"""Saving of results."""
import csv

from model import DAYS

HEADER = ["schedule", "date", "day", "shift", "doctors"]


def save_csv(path, model, solutions, first_number=1):
    """Writes schedules to CSV, one row per shift."""

    # "x" never overwrites a file, "utf-8-sig" and semicolon suit the Czech Excel.
    with open(path, "x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(HEADER)

        for number, schedule in enumerate(solutions, first_number):
            for (day, shift), group in zip(model.slots, schedule):
                date_text = f"{day:%d.%m.%Y}"
                weekday = DAYS[day.weekday()]
                doctors = ", ".join(model.label(ident) for ident in group)

                writer.writerow([number, date_text, weekday, shift, doctors])
