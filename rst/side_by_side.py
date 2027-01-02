"""Several jobs at once, each process with a DuckDB of its own, for the build and the check of an edition (release.py).

    RST_WORKERS    how many processes; 1, the default: no other process, one job after the other in this one
    RST_THREADS, RST_MEMORY    what DuckDB gets in EACH of them, so four workers with 4 threads and 8GB take up to 16 threads and 32 GB, and what Python needs
                   Many processes with two threads each are faster than few with four, as much of a table is work for one thread: 8.7 GB of tables took 5.1 minutes with 4 x 2 and 7.2 with 2 x 4 (2026-12-24, Mac).
                   DuckDB keeps to RST_MEMORY, but on a Mac a process gives back little of what it once had: up to 7 GB each were seen with 4GB, 10 GB with 8GB

The order in which jobs end says nothing: whoever asks for results takes them by job and not by time, so that what is written does not depend on which was first. The largest job starts first, so that no large one begins when all others are done.

Processes and not threads, because much of a job is Python; started anew (`spawn`), because a copy of a process in which DuckDB has threads hangs. What a job needs goes through a pipe, so jobs are functions of a module and get plain values.
A job that stops ends all: the others are stopped too, nobody waits for them, and the message names the job. A process that goes away without a word, as when the system takes its memory back, counts as that. When the parent is gone, however it ended, its processes end by themselves."""
import multiprocessing, os, pathlib, shutil, signal, sys, tempfile, threading, time, traceback
from multiprocessing import connection

GRACE = 10  # seconds that a process has to end by itself


def wanted():
    n = os.environ.get("RST_WORKERS") or "1"
    if not n.isdigit() or not int(n):
        raise SystemExit(f"RST_WORKERS is {n!r}, and has to be a number from 1 up")
    return int(n)


class Job:
    def __init__(self, name, fn, args, size):
        self.name, self.fn, self.args, self.size = name, fn, args, size
        self.done, self.value, self.seconds = False, None, None


def message(e):
    return str(e) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"


def run(pipe, begin, args, aside):
    """The life of one process."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C reaches all of them; the parent decides
    threading.Thread(target=lambda: (multiprocessing.parent_process().join(), os._exit(1)), daemon=True).start()
    from . import convert, safely
    convert.ASIDE = aside
    at_hand = None
    while True:
        try:
            got = pipe.recv()
        except EOFError:
            return
        if got is None:
            return
        t, held = time.time(), len(safely.CACHED)
        try:
            at_hand = at_hand or (begin(*args),)
            fn, given = got
            said = "done", fn(at_hand[0], *given), time.time() - t, safely.CACHED[held:]
        except BaseException as e:  # SystemExit is how this project says that something is wrong
            said = "failed", message(e), "" if isinstance(e, SystemExit) else traceback.format_exc(), []
        try:
            pipe.send(said)
        except Exception as e:  # a result that cannot go through a pipe
            pipe.send(("failed", message(e), traceback.format_exc(), []))


class Workers:
    """`with Workers(begin, args) as w:` begin(*args) is called once in each process, before its first job; what it gives is the first thing that every job gets. With one worker that is this process, and `here` is it."""

    def __init__(self, begin, args=(), n=None):
        self.n, self.begin, self.args = n or wanted(), begin, args
        self.waiting, self.sorted, self.crew, self.aside, self._here = [], True, [], None, None

    def __enter__(self):
        if self.n > 1:
            self.aside = tempfile.mkdtemp(prefix="rst-workers-")
        return self

    def __exit__(self, kind, *_):
        if not kind:
            for c in self.crew:
                try:
                    c["pipe"].send(None)
                except OSError:
                    pass
            until = time.time() + GRACE
            for c in self.crew:
                c["process"].join(max(0, until - time.time()))
        for end in ("terminate", "kill"):
            if left := [c["process"] for c in self.crew if c["process"].is_alive()]:
                for p in left:
                    getattr(p, end)()
                for p in left:
                    p.join(GRACE)
        self.crew = []
        if self.aside:
            shutil.rmtree(self.aside, ignore_errors=True)

    @property
    def here(self):
        """What begin() gives, in this process."""
        if self._here is None:
            self._here = (self.begin(*self.args),)
        return self._here[0]

    def add(self, name, fn, *args, size=0):
        """size: any number that is larger for a longer job."""
        self.waiting.append(job := Job(name, fn, args, size))
        self.sorted = False
        return job

    def each(self, what, fn, items, size=lambda x: 0, name=str):
        """The jobs fn(begin's, item), one for each item; values() gives what they gave, in the order of the items."""
        return [self.add(f"{what}, {name(x)}", fn, x, size=size(x)) for x in items]

    def values(self, jobs):
        for job in jobs:
            while not job.done:
                self._step(job)
        return [job.value for job in jobs]

    def as_done(self):
        """The jobs as they end, until none is left. More can be added meanwhile."""
        while self.waiting or any(c["job"] for c in self.crew):
            yield from self._step()

    def _step(self, wanted_=None):
        """Goes on until at least one job has ended; gives those that have. With one worker it does `wanted_`, or the first that waits."""
        if self.n == 1:
            job = wanted_ or self.waiting[0]
            self.waiting.remove(job)
            t = time.time()
            try:
                job.value = job.fn(self.here, *job.args)
            except BaseException:
                print(f"stopped at {job.name}", file=sys.stderr, flush=True)
                raise
            job.done, job.seconds = True, time.time() - t
            return [job]
        self._fill()
        busy = {}
        for c in self.crew:
            if c["job"]:
                busy |= {c["pipe"]: c, c["process"].sentinel: c}
        out = []
        for c in {id(busy[x]): busy[x] for x in connection.wait(list(busy))}.values():
            job = c["job"]
            try:
                word, value, more, held = c["pipe"].recv() if c["pipe"].poll() else (None,) * 4
            except (EOFError, OSError):
                word = None
            if word is None:
                c["process"].join(GRACE)
                raise SystemExit(f"{job.name}: its process ended without a word (exit code {c['process'].exitcode}). -9 is what the system does when memory runs out: take fewer RST_WORKERS or less RST_MEMORY")
            if word == "failed":
                if more:
                    print(more, file=sys.stderr, flush=True)
                raise SystemExit(f"{job.name}: {value}")
            from . import safely
            safely.CACHED += held
            job.done, job.value, job.seconds, c["job"] = True, value, more, None
            out.append(job)
        self._fill()  # before anybody looks at the results
        return out

    def _fill(self):
        while self.waiting:
            free = next((c for c in self.crew if not c["job"]), None)
            if not free:
                if len(self.crew) == self.n:
                    return
                context = multiprocessing.get_context("spawn")
                ours, theirs = context.Pipe()
                process = context.Process(target=run, args=(theirs, self.begin, self.args, self.aside), daemon=True)
                process.start()
                theirs.close()
                self.crew.append(free := {"process": process, "pipe": ours, "job": None})
            if not self.sorted:
                self.waiting.sort(key=lambda j: -j.size)  # equals stay as they came
                self.sorted = True
            free["job"] = job = self.waiting.pop(0)
            try:
                free["pipe"].send((job.fn, job.args))
            except OSError:  # it is gone already; _step finds out
                pass
