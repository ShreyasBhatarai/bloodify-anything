"""Runs single functions of the Python original, to compare them with the port: drive.blood has the same
commands. The places where the original uses the clock or its own folder get fixed values here."""
import json
import os
import random
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# A fixed copy can stand in for the one in this checkout, which may change while a long comparison runs.
sys.path.insert(0, os.environ.get("BLOODIFY_ORIGINAL") or os.path.dirname(os.path.dirname(HERE)))
from bloodify import compare, project, report, vary  # noqa: E402


def stdin_text():
    return sys.stdin.buffer.read().decode("utf-8", "surrogateescape")


def text(_):
    t = stdin_text()
    print("ascii", ascii(t))
    print("repr", repr(t))
    for name in ("upper", "lower", "title", "swapcase"):
        print(name, ascii(getattr(t, name)()))
    for line in t.splitlines(True):
        print("line", ascii(line))
    for x in vary.tokens(t):
        print("token", ascii(x) + (" number" if vary.is_number(x) else ""))
    for x in sorted(vary.outside(t)):
        print("outside", ascii(x))


def parse(_):
    try:
        v = json.loads(stdin_text())
    except ValueError as e:
        print(e)
        return 1
    print(json.dumps(v, indent=1))
    print(json.dumps(v, sort_keys=True))


def shell(_):
    try:
        for w in shlex.split(stdin_text()):
            print(ascii(w))
    except ValueError as e:
        print(e)
        return 1


def whole(args, i):
    s = args[i] if i < len(args) else ""
    if not re.fullmatch("-?[0-9]{1,40}", s):
        raise project.UsageError(f"argument {i + 1} must be a whole number")
    return int(s)


def small(args, i, most):
    return min(max(whole(args, i), 0), most)


def draw(args):
    r = random.Random(whole(args, 0))
    for i in range(small(args, 1, 2000)):
        print(r.random(), r.randrange(i + 1), r.choices(range(4), [4, 1, 1, 4])[0], r.choices(range(i + 7))[0])


def without_folder(s):
    """The temporary folder of a case has another name each time."""
    root = os.getcwd()
    return s.replace(root, "ROOT").replace(os.path.dirname(root), "PARENT")


def add(_):
    p = project.Project()
    with open("inputs.jsonl", "rb") as f:
        lines = f.read().decode("utf-8", "surrogateescape").split("\n")
    out = []
    for line in filter(None, lines):
        d = json.loads(line)
        files = {k: project.base64.b64decode(v) for k, v in d["files"].items()}
        case = project.make_case(d["args"], project.base64.b64decode(d["stdin"]), files)
        case.update({k: d[k] for k in ("expected", "unstable") if k in d})
        out.append(p.add(case))
    for line in [*out, *map(project.key, p.cases)]:
        print(line)


def original(args):
    p = project.Project()
    if args:
        p.set_original(args[0])
    for a in p.original():
        print(without_folder(ascii(a)))


def source():
    try:
        return project.Project().source()
    except (project.UsageError, OSError, ValueError):
        return ""


def literals(_):
    numbers, strings = vary.literals(sys.stdin.buffer.read().decode("utf-8", "surrogateescape"))
    print(*map(ascii, numbers), "strings", *map(ascii, strings), sep="\n")


def variations(args):
    seed, count = whole(args, 0), small(args, 1, 2000)
    v = vary.Varier([c for c in project.Project().cases if not c.get("unstable")], seed, source())
    for _ in range(count):
        c = v.next() if v.cases else None  # as Check.vary does
        if c is None:
            print("no more")
            break
        print(project.key(c), ascii(compare.shape(c)))


def smaller(args):
    needle, jobs = args[0] if args else "", max(small(args, 1, 8), 1)

    def holds(c):
        return any(needle in project.text(t) for t in [c["stdin"], *c["files"].values()])
    cases = [c for c in project.Project().cases if not c.get("unstable")]
    safe = vary.Varier(cases, 0).safe
    for c in cases:
        print(project.key(vary.shrink(c, lambda trials: list(map(holds, trials)), safe, float("inf"), jobs)))


def render(args):
    p = project.Project()
    last = p.read("last-check.json")
    if not last:
        raise project.UsageError("no last check")
    out = report.render(last, args)
    p.write("REPORT.md", out)
    print(out, end="")
    return 0 if report.clean(last) else 1


if __name__ == "__main__":
    commands = {"text": text, "literals": literals, "json": parse, "shell": shell, "random": draw, "add": add, "original": original,
                "report": render, "vary": variations, "shrink": smaller}
    try:
        if "".join(sys.argv[1:2]) not in commands:
            raise project.UsageError("no such command")
        sys.exit(commands[sys.argv[1]](sys.argv[2:]))
    except project.UsageError as e:
        print(without_folder(f"bloodify: {e}"), file=sys.stderr)
        sys.exit(2)
