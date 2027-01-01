"""Splitting the work between processes and controlling them."""
import json
import multiprocessing as mp
import os
import signal
import threading
import time
import traceback
from queue import Empty

from log import ROOT, Logger, new_name
from model import Model
from solver import solve

MAX_STORED = 100_000   # more schedules are only counted, not stored
BATCH = 500            # a worker sends results after this many schedules
STEP = 1000            # a worker checks pause and stop after this many nodes
PROGRESS = 5           # after this many seconds a worker logs that it still works


class Stop(Exception):
    """Jumps out of the recursion when a worker has to end."""


def claim_place(limit, claimed):
    """
    Claims the number of the next schedule when a limit is set.

    :param limit: Maximum number of schedules.
    :param claimed: Shared counter with its own lock.
    :return: The claimed number, or None if the limit is already full.
    """

    # Under a lock, so two processes never claim the same last place.
    with claimed.get_lock():
        if claimed.value >= limit:
            return None

        claimed.value += 1
        return claimed.value


def worker(number, data, tasks, results, running, stop, state, limit, claimed, folder):
    """
    Code of one worker process: takes tasks from the queue until it gets None.

    :param number: Index of the worker, starting at 0.
    :param data: Input data used to build the model.
    :param tasks: Queue of tasks.
    :param results: Queue for sending results to the main process.
    :param running: Event cleared during a pause.
    :param stop: Event set when all workers have to end.
    :param state: Shared arrays (nodes, found, task, done).
    :param limit: Maximum number of schedules, or None.
    :param claimed: Shared counter used for the limit.
    :param folder: Folder of the run for the log file.
    :return: None.
    """

    signal.signal(signal.SIGINT, signal.SIG_IGN)  # only the main process handles Ctrl+C

    model = Model(data)  # rule functions cannot be sent, every process builds its own
    nodes, found, task, done = state  # a worker writes only to its own index
    batch, sent = [], 0

    log = Logger(folder / f"worker_{number + 1}.log")  # own file, no lock needed
    log("worker_start")
    last_report = time.monotonic()

    def on_node():
        """
        Counts a node and from time to time handles pause, progress log and stop.
        """

        nonlocal last_report
        nodes[number] += 1

        if nodes[number] % STEP == 0:
            if not running.is_set():
                log("paused", task=task[number])
                running.wait()  # the process sleeps here during a pause
                log("resumed", task=task[number])

            if time.monotonic() - last_report >= PROGRESS:
                last_report = time.monotonic()
                log("progress", task=task[number], nodes=nodes[number],
                    solutions=found[number])

            if stop.is_set():
                raise Stop

    try:
        while (item := tasks.get()) is not None:
            running.wait()
            if stop.is_set():
                break

            task[number], prefix = item
            log("task_start", task=task[number], prefix=prefix)
            before, since = found[number], time.monotonic()

            for schedule in solve(model, prefix, on_node=on_node):
                if limit:
                    place = claim_place(limit, claimed)
                    if place is None:
                        raise Stop

                    if place == limit:
                        stop.set()  # the limit is full, everybody ends
                        log("limit_reached", task=task[number])

                found[number] += 1
                if sent < MAX_STORED:
                    batch.append(schedule)
                    sent += 1
                    if len(batch) == BATCH:
                        results.put(("batch", batch))
                        batch = []

            log("task_end", to_disk=True, task=task[number],
                solutions=found[number] - before,
                seconds=round(time.monotonic() - since, 3))
            done[number] += 1
            task[number] = 0

    except Stop:
        log("task_interrupted", task=task[number])
    except Exception:
        log("error", to_disk=True, description=traceback.format_exc())
        raise

    log("worker_end", to_disk=True, nodes=nodes[number], solutions=found[number])
    results.put(("batch", batch))
    results.put(("end", number))


class Computation:
    """One run of the search. Lives in the main process."""

    def __init__(self, data, count, limit=None, timeout=None):
        """
        Prepares tasks and starts the processes and the collector thread.

        :param data: Input data.
        :param count: Number of worker processes.
        :param limit: Maximum number of schedules, or None.
        :param timeout: Time limit in seconds, or None.
        """

        self.limit, self.timeout = limit, timeout
        self.timed_out = False
        self.lock = threading.Lock()  # main and collector thread both use the time
        self.awaiting_input = threading.Event()  # set while the main thread is in input()
        self.model = Model(data)
        prefixes, depth = self._prepare_prefixes(count)
        self.task_count = len(prefixes)

        self._create_log(data, count, depth)
        self._create_processes(data, count, prefixes)

        self.solutions = []
        self.status = "running"
        self.elapsed, self.since = 0.0, time.monotonic()  # pauses are not measured

        for process in self.processes:
            process.start()
        self.log("processes_started", process_pids=[p.pid for p in self.processes])

        self.collector = threading.Thread(target=self._collect, name="collector",
                                          daemon=True)
        self.collector.start()

    def _prepare_prefixes(self, count):
        """
        Deepens the schedule beginnings until there are enough tasks.

        :param count: Number of worker processes.
        :return: Tuple (list of prefixes, their depth).
        """

        for depth in range(1, len(self.model.slots) + 1):
            prefixes = list(solve(self.model, depth=depth))
            if len(prefixes) >= 50 * count:
                break

        return prefixes, depth

    def _create_log(self, data, count, depth):
        """
        Creates the run folder, stores the input there and logs the start.

        :param data: Input data.
        :param count: Number of worker processes.
        :param depth: Depth of the prefixes.
        """

        self.folder = ROOT / new_name()
        self.log = Logger(self.folder / "main.log")

        with open(self.folder / "config.json", "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())

        self.log("run_start", to_disk=True, processes=count, limit=self.limit,
                 timeout=self.timeout, tasks=self.task_count, depth=depth)

    def _create_processes(self, data, count, prefixes):
        """
        Creates queues, shared objects and not yet started processes.

        :param data: Input data.
        :param count: Number of worker processes.
        :param prefixes: Beginnings of schedules used as tasks.
        """

        ctx = mp.get_context("spawn")  # same behaviour on Windows and Linux

        self.tasks, self.results = ctx.Queue(), ctx.Queue()
        self.running, self.stop_event = ctx.Event(), ctx.Event()
        self.running.set()
        self.claimed = ctx.Value("q", 0)  # counter for LIMIT, has its own lock

        # Shared arrays without a lock: each item is written by a single process.
        # Order: nodes, found, task, done.
        self.worker_state = [ctx.Array("q", count, lock=False) for _ in range(4)]

        self.tasks.cancel_join_thread()  # tasks may stay in the queue after a stop
        for item in enumerate(prefixes, 1):
            self.tasks.put(item)
        for _ in range(count):
            self.tasks.put(None)  # one end mark for every process

        self.processes = []
        for i in range(count):
            arguments = (i, data, self.tasks, self.results, self.running, self.stop_event,
                         self.worker_state, self.limit, self.claimed, self.folder)
            process = ctx.Process(target=worker, args=arguments, daemon=True)
            self.processes.append(process)

    def _collect(self):
        """
        Runs in the collector thread and takes results until all workers end.
        """

        remaining = len(self.processes)  # processes that have not reported yet
        redrawn = time.monotonic()

        while remaining:
            # Refresh the status line once a second.
            if self.awaiting_input.is_set() and time.monotonic() - redrawn >= 1:
                redrawn = time.monotonic()
                self._redraw()

            self._watch_timeout()

            try:
                kind, content = self.results.get(timeout=0.2)
            except Empty:
                if any(p.exitcode not in (None, 0) for p in self.processes):
                    self._end_after_crash()
                    return
                continue

            if kind == "batch":
                free = MAX_STORED - len(self.solutions)
                self.solutions.extend(content[:free])
            else:  # "end": content is the worker number
                remaining -= 1
                self.log("worker_done", worker=content + 1)

        self._finish()

    def set_timeout(self, timeout):
        """
        Changes the timeout of a running computation.

        :param timeout: New limit in seconds of computation time, None means no limit.
        """

        if self.stop_event.is_set():
            raise ValueError("The computation is ending, the timeout cannot be changed.")

        self.timeout = timeout  # the collector thread reads the new value by itself
        self.log("timeout_changed", timeout=timeout, elapsed=round(self.duration(), 1))

    def _watch_timeout(self):
        """
        Stops the computation when the timeout has passed.
        """

        timeout = self.timeout  # a copy: the main thread may be changing it
        if not timeout or self.status != "running" or self.stop_event.is_set():
            return

        if self.duration() >= timeout:
            self.timed_out = True
            self.log("timeout")
            self.stop_event.set()

    def _end_after_crash(self):
        """
        Ends the remaining processes after one of them crashed.
        """

        self.status = "error: a process crashed"
        self.log("process_crashed",
                 exit_codes=[p.exitcode for p in self.processes])
        self._kill()
        self.log("run_end", to_disk=True, status=self.status)
        self._announce(self.status)

    def _finish(self):
        """
        Sorts the results and sets the final status.
        """

        for process in self.processes:
            process.join()

        # Best score first; on a tie the content decides, not the speed of processes.
        self.solutions.sort(key=lambda s: (-self.model.score(s), s))

        with self.lock:
            if self.status == "running":
                self.elapsed += time.monotonic() - self.since

            if self.timed_out:
                self.status = "timeout"
            elif self.limit and self.claimed.value >= self.limit:
                self.status = "limit"
            elif self.stop_event.is_set():
                self.status = "stopped"
            else:
                self.status = "finished"

        self.log("run_end", to_disk=True, status=self.status,
                 solutions=self.found_count(), seconds=round(self.elapsed, 3))
        self._announce(f"{self.status}: {self.found_count()} schedules "
                       f"in {self.elapsed:.1f} s")

    def status_line(self):
        """
        Creates a short status of the computation.

        :return: The status as one line of text.
        """

        task, done = self.worker_state[2], self.worker_state[3]
        busy = sum(1 for t in task if t)
        return (f"[{self.status} {self.duration():.0f} s | tasks {sum(done)}/{self.task_count}"
                f" | schedules {self.found_count()} | processes {busy}/{len(self.processes)}]")

    def _redraw(self):
        """
        Rewrites the status line above the prompt and restores the cursor.
        """

        # ESC 7 saves the cursor, ESC[1A goes up, ESC[2K clears the line, ESC 8 returns.
        print(f"\x1b7\x1b[1A\r\x1b[2K{self.status_line()}\x1b8", end="", flush=True)

    def _announce(self, text):
        """
        Prints a message from the background thread.

        :param text: Message to print.
        """

        # Print the prompt again only if the main thread is waiting in input().
        prompt = "> " if self.awaiting_input.is_set() else ""
        # flush: otherwise the text may stay in the buffer until the next command.
        print(f"\n[{text}]\n{prompt}", end="", flush=True)

    def found_count(self):
        """
        Counts the schedules found by all workers.

        :return: Number of schedules.
        """

        return sum(self.worker_state[1])

    def is_active(self):
        """
        Tells whether the computation has not ended yet.

        :return: True if it is running or paused, otherwise False.
        """

        return self.status in ("running", "paused")

    def duration(self):
        """
        Measures the computation time without pauses.

        :return: Time in seconds.
        """

        with self.lock:
            if self.status == "running":
                return self.elapsed + time.monotonic() - self.since
            return self.elapsed

    def pause(self):
        """
        Pauses the workers.
        """

        with self.lock:
            if self.status == "running" and not self.stop_event.is_set():
                self.running.clear()
                self.elapsed += time.monotonic() - self.since
                self.status = "paused"
                self.log("pause")

    def resume(self):
        """
        Resumes paused workers.
        """

        with self.lock:
            if self.status == "paused":
                self.since = time.monotonic()
                self.status = "running"
                self.running.set()
                self.log("resume")

    def print_status(self):
        """
        Prints the state of the computation and of every worker.
        """

        nodes, found, task, done = self.worker_state
        print(f"Status: {self.status}, time {self.duration():.1f} s, "
              f"tasks {sum(done)}/{self.task_count}, schedules {self.found_count()}")
        for i, process in enumerate(self.processes):
            activity = f"task {task[i]}" if task[i] else "no task"
            if not process.is_alive():
                activity = "ended"
            print(f"  worker {i + 1} (PID {process.pid}): {activity}, "
                  f"nodes {nodes[i]}, schedules {found[i]}")

    def _kill(self):
        """
        Terminates the processes that are still alive.
        """

        for process in self.processes:
            if process.is_alive():
                self.log("forced_termination", process_pid=process.pid)
                process.terminate()

    def shutdown(self):
        """
        Stops the computation and ends all its processes.
        """

        if self.is_active():
            self.log("stopped_by_user", to_disk=True)
        self.stop_event.set()
        self.running.set()  # wakes paused workers so they can end
        self.collector.join(timeout=3)
        self._kill()  # safety net if some did not end by themselves
        self.tasks.cancel_join_thread()  # do not wait for unread tasks
