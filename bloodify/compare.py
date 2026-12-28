"""Runs the original and the port on the same inputs and finds where they differ."""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest

from .project import key, text
from .vary import Varier, is_flag, is_number, is_path, shrink

WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker.py")
HOST = [sys.executable, WORKER]
TIMEOUT = 10  # seconds one program may take for one case
# Cases at once on each side: both sides together use the CPU threads there are. More was measured to
# gain about a tenth and leave a small computer no room; 4 at most keeps memory use low.
JOBS = max(1, min(4, (os.cpu_count() or 1) // 2))
START = 60  # extra seconds for the first answer: a container may have to start
MAX_KINDS = 10
SHRINK = 0.3  # largest share of the time spent on shrinking
FIELDS = {"code": "exit code", "out": "stdout", "err": "stderr", "files": "files"}


class WorkerError(Exception):
    """A program could not be run at all, so nothing can be said about it."""


class Side:
    """One worker process that runs one program, `jobs` cases at a time."""

    def __init__(self, name, argv, cmd, timeout=TIMEOUT, jobs=JOBS, **more):
        self.name, self.timeout, self.extra, self.hung = name, timeout, START, False
        self.container = None
        if argv[:2] == ["docker", "run"]:  # a name of our own, to be able to remove exactly this one
            self.container = f"bloodify-{uuid.uuid4().hex}"
            argv = [*argv[:2], "--name", self.container, *argv[2:]]
        self.log = tempfile.TemporaryFile()
        try:
            self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log)
        except OSError as e:
            raise WorkerError(f"cannot start the worker for the {name}: {e}")
        self.first = json.dumps({"cmd": cmd, "timeout": timeout, "jobs": jobs, **more}) + "\n"

    def stop(self):
        """End the worker now, even if it hangs, and its container."""
        self.hung = True
        self.p.terminate()
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:
            self.p.kill()
        if self.container:
            subprocess.run(["docker", "rm", "-f", self.container], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(self, cases):
        """The results of the cases, in the same order."""
        lines = [json.dumps({"id": str(i), **{k: c[k] for k in ("args", "stdin", "files")}}) + "\n"
                 for i, c in enumerate(cases)]
        rounds = -(-len(cases) // JOBS)
        timer = threading.Timer(self.timeout * rounds + 10 + self.extra, self.stop)
        timer.start()
        results = []
        try:
            self.p.stdin.write((self.first + "".join(lines)).encode())
            self.p.stdin.flush()
            for i in range(len(cases)):
                result = json.loads(self.p.stdout.readline())
                if not {"code", "out", "err", "files", "timeout"} <= set(result) or result.get("id") != str(i):
                    raise ValueError
                results.append(result)
            self.first, self.extra = "", 0
            return results
        except (OSError, ValueError):
            if self.hung:
                timer.cancel()
                timer.join()  # if it fired, until the container is gone
            else:
                self.close()
            self.log.seek(0)
            said = self.log.read().decode("utf-8", "replace").strip()[-600:]
            why = "stopped answering" if self.hung else "stopped or gave a bad answer"
            raise WorkerError(f"the worker for the {self.name} {why}. {said or 'It printed no message.'}")
        finally:
            timer.cancel()

    def close(self):
        """Let an idle worker end by itself."""
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.stop()


class Pair:
    def __init__(self, original, port_worker, port_cmd):
        self.own_paths = [a.encode() for a in original if os.path.isabs(a) and os.path.isfile(a)]
        self.sides = []
        self.pool = ThreadPoolExecutor(2)
        try:
            self.sides.append(Side("original", HOST, original))
            self.sides.append(Side("port", port_worker, port_cmd))
        except WorkerError:
            self.close()
            raise

    def run(self, cases):
        """[(original's result, port's result)] in the order of the cases."""
        return list(zip(*[f.result() for f in [self.pool.submit(s.run, cases) for s in self.sides]]))

    def crashed(self, o):
        """The original died with its own internals on stderr (such as a traceback naming its source
        file). No port can print that text, so stderr is left out of the comparison and counted."""
        err = base64.b64decode(o["err"])
        return o["code"] < 0 or any(p in err for p in self.own_paths)

    def differs(self, o, p):
        """Names of the parts that differ. None when the original did not finish: nothing to compare."""
        if unfinished(o):
            return None
        if p["timeout"]:
            return ["timeout"]
        return [f for f in FIELDS if o[f] != p[f] and not (f == "err" and self.crashed(o))]

    def as_recorded(self, o, expected):
        """Whether the original still gives its recorded answer. A traceback holds the place of the
        source and of the language, so its text changes when the project or the computer does."""
        return same(o, expected) or self.crashed(o) and same({**o, "err": ""}, {**expected, "err": ""})

    def close(self, now=False):
        for s in self.sides:
            s.stop() if now else s.close()
        self.pool.shutdown()


def unfinished(result):
    return result["timeout"] or result.get("truncated", False)


def same(a, b):
    return all(a[f] == b[f] for f in [*FIELDS, "timeout"])


def outline(s):
    """Text with its values removed, so the same bug on other values looks the same."""
    s = re.sub(r"[ \t\r\n]+", "", s)
    s = re.sub(r"[^\W\d]+", "a", re.sub(r"\d+", "9", s))
    return re.sub(r"\s+", "?", s)[:24]  # rare blanks such as U+2028 are one kind


def first_difference(a, b):
    """(line number, original's line, port's line, the differing part of each). A line can be None."""
    a, b = a.split("\n"), b.split("\n")
    for i, (x, y) in enumerate(zip_longest(a, b), 1):
        if x != y:
            break
    if x is None or y is None:
        return i, x, y, x, y
    n = len(os.path.commonprefix([x, y]))
    u, v = x[n:], y[n:]
    n = len(os.path.commonprefix([u[::-1], v[::-1]]))
    return i, x, y, u[:len(u) - n], v[:len(v) - n]


def changed_file(o, p):
    """Name of the first file that differs, and its contents on each side (None: deleted or untouched)."""
    name = next(k for k in sorted({*o["files"], *p["files"]}) if o["files"].get(k, ...) != p["files"].get(k, ...))
    return name, *(None if r["files"].get(name) is None else text(r["files"][name]) for r in (o, p))


def differing_text(fields, o, p):
    """(what differs, original's text, port's text) for a mismatch outside the exit code."""
    if fields[0] == "files":
        name, a, b = changed_file(o, p)
        return f"file {name!r}", a, b
    return FIELDS[fields[0]], text(o[fields[0]]), text(p[fields[0]])


def kind_of(fields, o, p):
    """A key, not meant for people. Mismatches with the same key are treated as one problem."""
    if fields == ["timeout"]:
        return "hang"
    if "code" in fields:
        said = re.sub(r"\d+", "9", (text(o["err"]).strip().split("\n") or [""])[-1])[:40]
        return f"exit {o['code']} {p['code']} {said}"
    where, a, b = differing_text(fields, o, p)
    if a is None or b is None:
        return f"{where} on one side"
    _, _, _, x, y = first_difference(a, b)
    if x is None or y is None:
        return f"{where} {'extra' if x is None else 'missing'} lines"
    u, v = outline(x), outline(y)
    if u == v and x.split() == y.split():
        return f"{where} spacing"
    return f"{where} {u} {v}"


def quote_both(x, y, limit=60):
    """Both texts quoted. Invisible characters are escaped, and all but ASCII if the two look alike."""
    alike = unicodedata.normalize("NFKC", x) == unicodedata.normalize("NFKC", y)
    return [(ascii if alike else repr)(t[:limit]) + ("..." if len(t) > limit else "") for t in (x, y)]


def title(failure):
    """One line for people that says what differs."""
    kind, o, p = failure["kind"], failure["original"], failure["port"]
    if kind == "hang":
        return f"the port did not finish in {TIMEOUT} seconds"
    if kind == "random":
        return "the port gives different answers to the same input"
    if o["code"] != p["code"]:
        return f"exit code {p['code']} instead of {o['code']}"
    where, a, b = differing_text([f for f in FIELDS if o[f] != p[f]], o, p)
    if a is None or b is None:
        return f"{where} is created, changed or deleted on one side only"
    line, _, _, x, y = first_difference(a, b)
    if x is None or y is None:
        return f"{where}: only {'the port' if x is None else 'the original'} has a line {line}"
    x, y = (q if t else "nothing" for q, t in zip(quote_both(x, y), (x, y)))
    return f"{where} line {line}: the original has {x} where the port has {y}"


def shape(case):
    """The arguments with their values removed, to tell how many ways of calling were tried."""
    return " ".join(a if is_flag(a) else "FILE" if is_path(a, case["files"]) else "NUMBER" if is_number(a) else a
                    for a in case["args"]) or "(no arguments)"


def size(case):
    return len(case["stdin"]) + sum(map(len, case["files"].values()))


class Check:
    def __init__(self, project, port_worker, port_cmd, seconds, seed):
        self.project, self.seconds = project, seconds
        self.start = time.monotonic()
        self.end = self.start + seconds  # set again after the replay
        self.varier = Varier([c for c in project.cases if not c["unstable"]], seed, project.source())
        self.pair = Pair(project.original(), port_worker, port_cmd)
        self.failures = {}  # kind -> failure
        self.pending = {}  # kind -> smallest input seen, for failures still to be shrunk
        self.unstable = [{"id": c["id"], "why": "two runs of the original differed when it was recorded"}
                         for c in project.cases if c["unstable"]]
        self.codes, self.shapes = set(), set()
        self.used = {"stdin": False, "input files": False, "stderr": False, "files written": False}
        self.n = {"recorded": 0, "recorded_failed": 0, "varied": 0, "varied_failed": 0,
                  "varied_unstable": 0, "unfinished": 0, "crashed": 0}

    def note(self, case, o):
        self.codes.add(o["code"])
        self.shapes.add(shape(case))
        self.n["crashed"] += self.pair.crashed(o)
        for name, value in zip(self.used, [case["stdin"], case["files"], o["err"], o["files"]]):
            self.used[name] = self.used[name] or bool(value)

    def judge(self, case, o, p):
        """(verdict, kind, original, port); verdict: match, fail, unstable or unfinished.

        A new kind of mismatch is decided by two more runs with nothing else running, so an unstable
        original, or programs that disturb each other when run side by side, are not blamed on the port."""
        fields = self.pair.differs(o, p)
        if fields is None:
            return "unfinished", None, o, p
        if not fields:
            return "match", None, o, p
        if kind_of(fields, o, p) in self.failures:
            return "fail", kind_of(fields, o, p), o, p
        (o1, p1), (o2, p2) = self.pair.run([case])[0], self.pair.run([case])[0]
        if unfinished(o1) or unfinished(o2):
            return "unfinished", None, o, p
        if not same(o1, o2):
            return "unstable", None, o, p
        fields = self.pair.differs(o1, p1)
        if same(p1, p2) or p1["timeout"] and p2["timeout"]:
            if fields:
                return "fail", kind_of(fields, o1, p1), o1, p1
            if not same(o, o1):
                return "unstable", None, o, p
            if p["timeout"]:  # only too slow while other cases were running
                return "match", None, o1, p1
        else:  # show an answer that was wrong
            p = p1 if fields else p2
        return "fail", "random", o1, p

    def fail(self, case, kind, o, p):
        if kind in self.failures:
            self.failures[kind]["count"] += 1
            if kind in self.pending and size(case) < size(self.pending[kind]):
                self.pending[kind] = case
        else:
            self.failures[kind] = {"kind": kind, "count": 1, "id": case.get("id"), "case": case, "original": o, "port": p}
            self.pending[kind] = case

    def shrink_and_save(self, kind, until):
        f = self.failures[kind]

        def failing(trials):
            found = []
            for o, p in self.pair.run(trials):
                fields = self.pair.differs(o, p)
                found.append(bool(fields) and kind_of(fields, o, p) == kind)
            return found

        plain = {k: f["case"][k] for k in ("args", "stdin", "files")}
        smallest = self.pending.pop(kind)
        small = {k: smallest[k] for k in plain}
        if kind not in ("hang", "random"):  # these are too slow, or not repeatable
            if small != plain and not failing([small])[0]:
                small = plain
            small = shrink(small, failing, self.varier.safe, until, JOBS)
            verdict, _, o, p = self.judge_alone(small, kind)
            if verdict:
                f.update(case=small, original=o, port=p)
            else:
                small = plain
        else:
            small = plain
        known = next((c for c in self.project.cases if key(c) == key(small)), None)
        f["id"] = known["id"] if known else self.project.add(
            {**small, "expected": f["original"], "unstable": False, "found": title(f)})
        self.varier.seen.add(key(small))

    def judge_alone(self, case, kind):
        """Whether a shrunk input fails in the expected way twice in a row, alone."""
        (o1, p1), (o2, p2) = self.pair.run([case])[0], self.pair.run([case])[0]
        fields = self.pair.differs(o1, p1)
        good = bool(fields) and kind_of(fields, o1, p1) == kind and same(o1, o2) and same(p1, p2)
        return good, kind, o1, p1

    def replay(self):
        cases = [c for c in self.project.cases if not c["unstable"]]
        for at in range(0, len(cases), 4 * JOBS):
            part = cases[at:at + 4 * JOBS]
            for case, (o, p) in zip(part, self.pair.run(part)):
                if not self.pair.as_recorded(o, case["expected"]):
                    o, p = self.pair.run([case])[0]  # it may have been disturbed by the others
                    if not self.pair.as_recorded(o, case["expected"]):
                        self.unstable.append({"id": case["id"], "why": "the original no longer gives its recorded answer"})
                        continue
                verdict, kind, o, p = self.judge(case, o, p)
                if verdict == "unfinished":
                    self.n["unfinished"] += 1
                    continue
                if verdict == "unstable":
                    self.unstable.append({"id": case["id"], "why": "the original gave two different answers"})
                    continue
                self.n["recorded"] += 1
                self.note(case, o)
                if verdict == "fail":
                    self.n["recorded_failed"] += 1
                    self.fail(case, kind, o, p)
                    if case.get("found") and kind in self.pending:  # already small: point at it
                        self.failures[kind].update(id=case["id"], case=case, original=o, port=p)
                        del self.pending[kind]

    def vary(self):
        """Explore until time is up, less what shrinking needs. Returns why it stopped, or None for time."""
        batch = JOBS
        while time.monotonic() < self.end - self.seconds * min(SHRINK, 0.1 * len(self.pending)):
            cases = []
            while self.varier.cases and len(cases) < batch:
                case = self.varier.next()
                if case is None:
                    break
                cases.append(case)
            if not cases:
                return "stopped early: no new variation of the recorded cases could be made"
            began = time.monotonic()
            results = self.pair.run(cases)
            # About a second of work at a time: waiting for the slower side costs little, --seconds holds.
            batch = max(JOBS, min(4 * JOBS, int(len(cases) / (time.monotonic() - began))))
            for case, (o, p) in zip(cases, results):
                verdict, kind, o, p = self.judge(case, o, p)
                if verdict in ("unstable", "unfinished"):
                    self.n["varied_unstable" if verdict == "unstable" else "unfinished"] += 1
                    continue
                self.n["varied"] += 1
                self.note(case, o)
                if verdict == "fail":
                    self.n["varied_failed"] += 1
                    self.fail(case, kind, o, p)
                    if len(self.failures) >= MAX_KINDS:
                        return f"stopped early: {MAX_KINDS} kind(s) of mismatch are enough to work on"
        return None

    def explore(self):
        budget = self.seconds * SHRINK
        while True:
            stopped = self.vary()
            now = time.monotonic()
            # Shrinking may use what is left if exploring ended early, else its share.
            limit = self.end if stopped else min(now + budget, self.end)
            limit = max(limit, now + 1)
            for i, kind in enumerate(list(self.pending)):
                now = time.monotonic()
                self.shrink_and_save(kind, now + (limit - now) / len(self.pending))
            budget = max(0, limit - time.monotonic())
            if stopped or time.monotonic() >= self.end:
                return stopped or "time was up"

    def run(self):
        stopped = error = None
        try:
            self.replay()
            self.end = time.monotonic() + self.seconds  # many recorded cases must not use up this time
            stopped = self.explore()
            self.pair.close()
        except WorkerError as e:
            error = str(e)
            self.pair.close(now=True)
        except BaseException:
            self.pair.close(now=True)
            raise
        failures = [{**f, "title": title(f)} for f in self.failures.values()]
        return {"counts": self.n, "failures": failures, "unstable": self.unstable,
                "exit_codes": sorted(self.codes), "shapes": sorted(self.shapes), "used": self.used,
                "stopped": stopped, "error": error, "seconds": round(time.monotonic() - self.start, 1)}
