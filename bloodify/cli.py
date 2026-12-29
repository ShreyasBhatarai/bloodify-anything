"""Command line of Bloodify. Exit codes: 0 fine, 1 mismatch or failed check, 2 wrong use."""
import argparse
import hashlib
import json
import math
import os
import random
import shlex
import signal
import sys

from . import compare, measure, report
from .project import Project, UsageError, key, make_case, text


def finite(s):
    """A number for argparse, but not inf or nan: a check with such an end would never stop."""
    if not math.isfinite(float(s)):
        raise ValueError(s)
    return float(s)


finite.__name__ = "float"  # the word in argparse's message


def read_file(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise UsageError(f"cannot read {path}: {e.strerror}")


def read_inputs(path):
    cases = []
    for n, line in enumerate(read_file(path).split(b"\n"), 1):
        if not line.strip():
            continue
        try:
            d = json.loads(line)
            args, stdin, files = d.get("args", []), d.get("stdin", ""), d.get("files", {})
            if not (isinstance(args, list) and all(isinstance(x, str) for x in [*args, stdin, *files.values()])):
                raise ValueError("args must be a list of strings, stdin a string, files an object of strings")
            if set(d) - {"args", "stdin", "files"}:
                raise ValueError(f"unknown keys {sorted(set(d) - {'args', 'stdin', 'files'})}")
            raw = {k: v.encode("utf-8", "surrogateescape") for k, v in files.items()}
            cases.append(make_case(args, stdin.encode("utf-8", "surrogateescape"), raw))
        except (ValueError, AttributeError, UsageError) as e:
            raise UsageError(f"{path} line {n}: {e}")
    if not cases:
        raise UsageError(f"{path} has no cases")
    return cases


def one_case(project, a):
    files = {}
    for path in a.file:
        rel = os.path.relpath(os.path.abspath(path), project.root)
        files[rel] = read_file(path)
    try:
        args = shlex.split(a.case or "")
    except ValueError as e:
        raise UsageError(f"--case: {e}")
    for arg in args:
        if os.path.isabs(arg):
            print(f"warning: {arg} is an absolute path; each case runs in its own folder, so use a relative one with --file")
        elif os.path.normpath(arg) not in files and os.path.isfile(os.path.join(project.root, arg)):
            print(f"warning: {arg} exists here but the case will not have it; add --file {shlex.quote(arg)}")
    return make_case(args, read_file(a.stdin) if a.stdin else b"", files)


def record(a):
    project = Project()
    cases = read_inputs(a.inputs) if a.inputs else []
    if not a.inputs or a.case is not None or a.stdin or a.file:
        cases.append(one_case(project, a))
    if a.original is not None:
        project.set_original(a.original)
    side = compare.Side("original", compare.HOST, project.original())
    bad = 0
    try:
        for case in cases:
            (first,), (second,) = side.run([case]), side.run([case])
            why = ("ran too long or printed too much" if compare.unfinished(first)
                   else "" if compare.same(first, second) else "two runs differ")
            case.update(expected=first, unstable=bool(why))
            bad += bool(why)
            name = project.add(case)
            said = (text(first["out"]) or text(first["err"])).split("\n")[0]
            print(f"{name}: exit {first['code']}, {ascii(said[:80])}" + (f"  UNSTABLE: {why}" if why else ""))
    finally:
        side.close()
    print(f"{len(cases)} case(s) recorded" + (f", {bad} unstable: these prove nothing" if bad else ""))
    return 0


def digest(path):
    return hashlib.sha256(read_file(path)).hexdigest()


def check(a):
    project = Project()
    port = a.port or project.config.get("port")
    if not port:
        raise UsageError("no port yet: use check --port PATH")
    path = os.path.join(project.root, port)
    if not os.path.isfile(path):
        raise UsageError(f"no such port: {port}")
    if not project.cases:
        raise UsageError("no recorded cases yet: use record first")
    if a.seconds < 0:
        raise UsageError("--seconds cannot be negative")
    project.original()
    if read_file(path)[:2] == b"#!":  # a plain script runs on this machine
        worker, cmd = compare.HOST, [path]
    else:
        from .toolchain import ToolchainError, worker_argv
        try:
            worker, seen_as = worker_argv(path)
        except ToolchainError as e:
            raise compare.WorkerError(str(e))
        cmd = [seen_as]
    seed = random.randrange(10 ** 6) if a.seed is None else a.seed
    project.save_config(port=port)
    sha = digest(path)
    result = compare.Check(project, worker, cmd, a.seconds, seed).run()
    if report.clean(result):  # the speed of a wrong port means nothing
        odd = {u["id"] for u in result["unstable"]}
        cases = [c for c in project.cases if c["id"] not in odd]
        cases = [c for c in cases if c["expected"]["code"] == 0] or cases  # errors often end a program early
        result["speed"] = measure.speed(project.original(), worker, cmd, cases) if cases else None
    result["size"] = measure.size(project, path)
    result.update(seed=seed, port_sha256=sha, cases=sorted(map(key, project.cases)))
    project.write("last-check.json", json.dumps(result, indent=1) + "\n")
    for f in result["failures"]:
        print(report.show(f))
    print(report.summary(result))
    if result["unstable"]:
        print(f"{len(result['unstable'])} recorded case(s) are unstable and were not counted.")
    return 0 if report.clean(result) else 1


def write_report(a):
    project = Project()
    last = project.read("last-check.json")
    if not last:
        raise UsageError("nothing to report yet: use check first")
    warnings = []
    path = os.path.join(project.root, project.config["port"])
    if not os.path.isfile(path) or digest(path) != last["port_sha256"]:
        warnings.append("the port changed after this check. Run check again.")
    if sorted(map(key, project.cases)) != last["cases"]:
        warnings.append("the recorded cases changed after this check. Run check again.")
    out = report.render(last, warnings)
    project.write("REPORT.md", out)
    print(out, end="")
    return 0 if report.clean(last) and not warnings else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="bloodify", description="Port a command-line app to Blood and compare it with the original.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="make Blood usable here")
    b = sub.add_parser("blood", help="run the Blood compiler: bloodify blood -- ARGS")
    b.add_argument("args", nargs=argparse.REMAINDER)
    r = sub.add_parser("record", help="store what the original does")
    r.add_argument("--original", metavar="COMMAND")
    r.add_argument("--case", metavar="ARGS")
    r.add_argument("--stdin", metavar="FILE")
    r.add_argument("--file", metavar="PATH", action="append", default=[])
    r.add_argument("--inputs", metavar="FILE.jsonl")
    c = sub.add_parser("check", help="compare the port with the original")
    c.add_argument("--port", metavar="PATH")
    c.add_argument("--seconds", type=finite, default=30)
    c.add_argument("--seed", type=int)
    sub.add_parser("report", help="write and print .bloodify/REPORT.md")
    a = p.parse_args(argv)
    try:
        if a.command in ("setup", "blood"):
            from . import toolchain
            try:
                if a.command == "blood":
                    return toolchain.blood(a.args[1:] if a.args[:1] == ["--"] else a.args, os.getcwd())
                print(toolchain.setup())
                return 0
            except toolchain.ToolchainError as e:
                print(f"bloodify: {e}", file=sys.stderr)
                return 1
        # Being told to stop cleans up like Ctrl-C does: programs and containers must not stay behind.
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        return {"record": record, "check": check, "report": write_report}[a.command](a)
    except UsageError as e:
        print(f"bloodify: {e}", file=sys.stderr)
        return 2
    except compare.WorkerError as e:
        print(f"bloodify: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("bloodify: stopped; the last check result was not changed", file=sys.stderr)
        return 130
