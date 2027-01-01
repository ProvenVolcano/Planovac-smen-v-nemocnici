"""Recording of activity into files and its later evaluation.

One record = one line in JSON format.
"""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path("../runs")


def new_name():
    """
    Creates a unique name from the current time and the process ID.

    :return: The name as a string.
    """

    return f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}_pid{os.getpid()}"


class Logger:
    """One log file. Writing: logger("event", key=value)."""

    def __init__(self, path):
        """
        Opens a log file for appending and creates its folder.

        :param path: Path object of the log file.
        """

        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = open(path, "a", encoding="utf-8")
        self.lock = threading.Lock()  # two threads write into main.log

    def __call__(self, event, to_disk=False, **details):
        """
        Writes one record as a line of JSON.

        :param event: Name of the event.
        :param to_disk: If True, forces the data to disk.
        :param details: Additional values stored in the record.
        """

        record = {
            "time": datetime.now().isoformat(timespec="milliseconds"),
            "pid": os.getpid(),
            "thread": threading.current_thread().name,
            "event": event,
            **details,
        }

        with self.lock:
            self.file.write(json.dumps(record, ensure_ascii=False) + "\n")
            self.file.flush()  # hands data to the system: survives a program crash
            if to_disk:
                os.fsync(self.file.fileno())  # also survives a system restart
