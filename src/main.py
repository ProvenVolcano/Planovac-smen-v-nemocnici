"""Console control."""
import os
import traceback

from config import load_config
from log import ROOT, Logger, new_name
from model import Model
from output import save_csv
from parallel import Computation
from template import create_template

HELP = (" load <file> \n start [processes] [limit N] [timeout seconds] \n "
        "status \n pause \n resume \n stop \n restart \n set timeout <seconds> \n "
        "show <number> \n save <file> [number] \n template <file> \n exit")


def parse_start(text):
    """
    Parses the parameters of the command start.

    :param text: Parameters, e.g. '4 limit 10 timeout 30'.
    :return: Tuple (number of processes, dictionary with limit and timeout if given).
    """

    parts = text.split()

    # The number of processes is optional, the default is the number of cores.
    if parts and parts[0].isdigit():
        count = int(parts.pop(0))
    else:
        count = os.cpu_count()

    if not 1 <= count <= 60:  # Windows can wait for at most 63 objects
        raise ValueError("The number of processes must be 1 to 60.")

    types = {"limit": int, "timeout": float}
    options = {}

    # The rest are pairs: name and value.
    while parts:
        if len(parts) < 2 or parts[0] not in types:
            raise ValueError("Usage: start [processes] [limit N] [timeout seconds]")

        name, value = parts.pop(0), parts.pop(0)
        options[name] = types[name](value)

        if not options[name] > 0:
            raise ValueError(f"The value of {name} must be positive.")

    return count, options


def pick_schedule(computation, text):
    """
    Finds a schedule by its number.

    :param computation: Computation holding the schedules.
    :param text: Number of the schedule as text, starting at 1.
    :return: Tuple (number, schedule).
    """

    number = int(text)
    if not 1 <= number <= len(computation.solutions):
        raise ValueError("There is no such schedule.")

    return number, computation.solutions[number - 1]


def show(model, computation, parameter):
    """
    Handles the command show: prints one schedule.

    :param model: Model of the loaded input.
    :param computation: Computation holding the schedules.
    :param parameter: Number of the schedule as text.
    """

    _, schedule = pick_schedule(computation, parameter)

    if model.preferences:
        print(f"Preference score: {model.score(schedule)}")

    day_counter = 0
    for (day, shift), group in zip(model.slots, schedule):
        doctors = ", ".join(model.label(ident) for ident in group)
        day_counter += 1
        print(f"  {day:%d.%m.%Y}  {shift:5}  {doctors}")
        if day_counter % 2 == 0:
            print("")


def save(model, computation, parameter):
    """
    Handles the command save: saves all schedules or one of them.

    :param model: Model of the loaded input.
    :param computation: Computation holding the schedules.
    :param parameter: File name, optionally followed by a schedule number.
    :return:
    """

    parts = parameter.split()
    if len(parts) not in (1, 2):
        raise ValueError("Usage: save <file> [schedule number]")

    if len(parts) == 2:
        first, schedule = pick_schedule(computation, parts[1])
        selected = [schedule]
    else:
        first, selected = 1, computation.solutions

    save_csv(parts[0], model, selected, first)
    print(f"Saved {len(selected)} of {computation.found_count()} schedules.")


def change_setting(computation, parameter):
    """
    Handles the command set: changes the timeout while running.

    :param computation: Running computation.
    :param parameter: Text 'timeout <seconds>', 0 cancels the timeout.
    """

    parts = parameter.split()
    if len(parts) != 2 or parts[0] != "timeout":
        raise ValueError("Usage: set timeout <seconds>, 0 cancels the timeout")

    seconds = float(parts[1])
    if not seconds >= 0:
        raise ValueError("The timeout must not be negative.")

    computation.set_timeout(seconds or None)
    print(f"Timeout: {seconds} s" if seconds else "Timeout cancelled.")


def main():
    """
    Runs the console loop that reads and executes commands.
    """

    data = model = computation = None  # nothing is computed after the start

    os.system("")  # turns on ESC sequences in the Windows console
    print(HELP)

    # Application log: commands and errors, also those before the first computation.
    log = Logger(ROOT / f"app_{new_name()}.log")
    log("app_start")

    while True:
        if computation is not None and computation.is_active():
            print(computation.status_line())  # the collector thread rewrites this line
            computation.awaiting_input.set()

        try:
            command, _, parameter = input("> ").strip().partition(" ")
        except (EOFError, KeyboardInterrupt):
            command, parameter = "exit", ""

        if computation is not None:
            computation.awaiting_input.clear()  # no redrawing while a command prints

        log("command", command=command, parameter=parameter)
        active = computation is not None and computation.is_active()

        try:
            # The order matters: the "case _ if ..." branches stop commands
            # that cannot be used in the current state yet.
            match command:
                case "exit":
                    break

                case "template":
                    create_template(parameter)
                    print(f"Template saved to {parameter}")

                case "load":
                    if active:
                        print("Cannot load during a computation.")
                        continue

                    new_data = load_config(parameter)
                    model, data, computation = Model(new_data), new_data, None
                    print("Loaded.")

                case _ if model is None:
                    print("First use: load <file>")

                case "start":
                    if active:
                        print("A computation is already running.")
                        continue

                    count, options = parse_start(parameter)
                    computation = Computation(data, count, **options)
                    log("run_started", folder=str(computation.folder))
                    print(f"Processes started: {count}")

                case _ if computation is None:
                    print("First use: start")

                case "restart":
                    computation.shutdown()  # old processes must end before new ones start
                    computation = Computation(data, len(computation.processes),
                                              computation.limit, computation.timeout)
                    log("run_started", folder=str(computation.folder))
                    print("The computation was started again from the beginning.")

                case "stop":
                    if not active:
                        print("No computation is running.")
                        continue

                    computation.shutdown()
                    computation.collector.join(timeout=10)  # wait for the sorting
                    print(f"Status: {computation.status}")

                case "set":
                    if not active:
                        print("No computation is running.")
                        continue

                    change_setting(computation, parameter)

                case "status":
                    computation.print_status()

                case "pause":
                    computation.pause()
                    print(f"Status: {computation.status}")

                case "resume":
                    computation.resume()
                    print(f"Status: {computation.status}")

                case _ if active:
                    print("This command can be used only after the computation ends.")

                case "show":
                    show(model, computation, parameter)

                case "save":
                    save(model, computation, parameter)

                case _:
                    print(HELP)

        except (OSError, ValueError, KeyError, TypeError) as error:
            log("error", description=repr(error))
            print(f"Error: {error!r}")

        except Exception:  # unexpected error: log it and keep the application running
            log("unexpected_error", to_disk=True, description=traceback.format_exc())
            print("Unexpected error, details are in the application log.")

    if computation:
        computation.shutdown()

    log("app_end", to_disk=True)


if __name__ == "__main__":
    main()
