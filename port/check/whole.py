"""Lets Bloodify check a whole `bloodify` command against another one.

    python3 whole.py --cases > inputs.jsonl     projects with their state, and one command for each
    python3 whole.py COMMAND... -- ARGS         runs `COMMAND... ARGS` here, without what differs from run to run
    python3 whole.py --self PORT_BINARY [SECONDS [SEED]]    does all of the following, with PORT_BINARY in both places

    bloodify record --original "python3 /abs/whole.py python3 /abs/bin/bloodify --" --inputs inputs.jsonl
    bloodify check --port port.sh               port.sh:  #!/bin/sh
                                                          exec python3 /abs/whole.py /abs/port/out/bloodify-... -- "$@"

Run-to-run differences are the seconds a check took and the b that Python puts before the name of a program. A case
cannot have programs among its files, so a file that starts with #! is made one here. __pycache__ is not made.
"""
import base64
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from times import untimed  # noqa: E402

APP = """import sys
data = sys.stdin.read()
print(sys.argv[1:], len(data.split()))
if "fail" in sys.argv: sys.exit("no: " + data)
if "write" in sys.argv: open("new.txt", "w").write(data.upper())
"""
SAME = "#!/usr/bin/env python3\n" + APP
OTHER = SAME.replace("len(data.split())", "len(data)").replace("no: ", "No: ")


def cases():
    def stored(id, args, stdin, code, out, err="", files=None, **more):
        from base64 import b64encode as b
        b64 = lambda s: b(s.encode()).decode()
        return {"args": args, "stdin": b64(stdin), "files": {}, "expected": {"id": "0", "code": code, "out": b64(out), "err": b64(err),
                "files": {k: b64(v) for k, v in (files or {}).items()}, "timeout": False, "truncated": False}, "unstable": False, "id": id, **more}
    state = [stored("c1", ["a", "é"], "one two\n", 0, "['a', 'é'] 2\n"), stored("c2", ["fail"], "x", 1, "['fail'] 1\n", "no: x\n"),
             stored("c3", ["write"], "abc", 0, "['write'] 1\n", files={"new.txt": "ABC"}, found="earlier"),
             stored("c5", ["b"], "", 0, "['b'] 7\n")]
    project = {"app.py": APP, "same": SAME, "other": OTHER, ".bloodify/config.json": json.dumps({"original": ["python3", "app.py"]}, indent=1) + "\n",
               ".bloodify/cases.jsonl": "".join(json.dumps(c) + "\n" for c in state)}
    fresh = {"app.py": APP, "in.txt": "some text\n", "in.jsonl": '{"args": ["x"], "stdin": "é 1"}\n{"args": ["fail"], "files": {"d/a": "1"}}\n'}
    original = ["--original", "python3 app.py"]
    for args, files in [
            (["record", *original, "--case", "a 'b c'"], fresh), (["record", *original, "--case", "x", "--stdin", "in.txt", "--file", "in.txt"], fresh),
            (["record", *original, "--inputs", "in.jsonl"], fresh), (["record", "--case", "x"], fresh), (["record", "--case", "new"], project),
            (["record", "--case", "a é"], project), (["check", "--port", "same", "--seconds", "0", "--seed", "1"], project),
            (["check", "--port", "other", "--seconds", "0", "--seed", "2"], project), (["check", "--port", "app.py", "--seconds", "0"], fresh),
            (["check", "--port", "missing"], project), (["check", "--seconds", "x"], project), (["report"], project), (["report"], fresh), ([], {}),
            (["--help"], {}), (["check", "--help"], {}), (["record", "--original", "python3 -m app"], fresh)]:
        print(json.dumps({"args": args, "files": files}))


# What the port says about a damaged field of cases.jsonl or config.json.
WRONG = r"'\w+' is (missing|not [\w ]+)|cases\.jsonl: bad id '.*'|config\.json( is|: 'original' is) not [\w ]+"


def allowed(failure, good):
    """Only for a damaged .bloodify/cases.jsonl or config.json, one that is not in `good`: Python dies with a traceback and
    the port does not crash, or the port says at once what is wrong in the file and Python ends with another message."""
    if not any(name in (".bloodify/cases.jsonl", ".bloodify/config.json") and data not in good for name, data in failure["case"]["files"].items()):
        return False
    original, port = failure["original"], failure["port"]
    says = lambda answer: base64.b64decode(answer["err"]).decode("utf-8", "replace")
    if original["code"] == 1 and not original["out"] and says(original).startswith("Traceback (most recent call last):\n"):
        return port["code"] in (0, 1, 2) and not port["timeout"]
    return (original["code"] == 2 and port["code"] == 1 and not port["out"]
            and bool(re.fullmatch(r"bloodify: (%s)\n" % WRONG, says(port))))


def check_self(port, seconds="120", seed="1"):
    """The port checks itself against the Python version."""
    here, python = os.path.abspath(__file__), shlex.quote(sys.executable)
    program = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(here))), "bin", "bloodify")
    with tempfile.TemporaryDirectory(prefix="bloodify-self-") as folder:
        with open(os.path.join(folder, "port.sh"), "w") as f:
            f.write('#!/bin/sh\nexec %s %s %s -- "$@"\n' % (python, shlex.quote(here), shlex.quote(os.path.abspath(port))))
        os.chmod(os.path.join(folder, "port.sh"), 0o755)
        with open(os.path.join(folder, "inputs.jsonl"), "w") as f:
            subprocess.run([sys.executable, here, "--cases"], stdout=f, check=True)
        run = lambda *a: subprocess.run([os.path.abspath(port), *a], cwd=folder).returncode
        if run("record", "--original", shlex.join([sys.executable, here, sys.executable, program, "--"]), "--inputs", "inputs.jsonl"):
            return 1
        run("check", "--port", "port.sh", "--seconds", seconds, "--seed", seed)
        with open(os.path.join(folder, ".bloodify", "last-check.json"), encoding="utf-8") as f:
            last = json.load(f)
        with open(os.path.join(folder, "inputs.jsonl"), encoding="utf-8") as f:
            good = {base64.b64encode(text.encode()).decode() for line in f for text in json.loads(line)["files"].values()}
    n, wrong = last["counts"], [f for f in last["failures"] if not allowed(f, good)]
    passed = [f for f in last["failures"] if f not in wrong]
    fine = not wrong and not last["error"] and not n["recorded_failed"] and n["recorded"] > 10 and n["varied"] > 0
    print("whole: %d recorded and %d varied commands; differences: %d allowed (%d kinds), %d not allowed (%d kinds)" % (
        n["recorded"], n["varied"], sum(f["count"] for f in passed), len(passed), sum(f["count"] for f in wrong), len(wrong)))
    return 0 if fine else 1


def timeless(args):
    """A variation can turn `--seconds 0` into 1, and then the number of inputs depends on the speed of the computer.
    What is no time, such as x or inf, stays, because both programs must refuse it."""
    args = list(args)
    for i in range(1, len(args)):
        try:
            if args[i - 1] == "--seconds" and 0 < float(args[i]) < float("inf"):
                args[i] = "0"
        except ValueError:
            pass
    return args


def main():
    if sys.argv[1:] == ["--cases"]:
        return cases()
    if sys.argv[1:2] == ["--self"]:
        return check_self(*sys.argv[2:])
    at = sys.argv.index("--")
    for root, _, names in os.walk("."):
        for n in names:
            path = os.path.join(root, n)
            with open(path, "rb") as f:
                if f.read(2) == b"#!":
                    os.chmod(path, 0o755)
    env = {**os.environ, "COLUMNS": "80", "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([*sys.argv[1:at], *timeless(sys.argv[at + 1:])], capture_output=True, env=env)
    # Some versions of Python put quotes around the choices of an argument.
    unquoted = lambda b: re.sub(rb"\(choose from [^)]*\)", lambda m: m[0].replace(b"'", b""), b)
    plain = lambda b: re.sub(rb"(\[Errno \d+\] [^:]*: )b'", rb"\1'", re.sub(rb"(\(seed -?\d+, )[\d.]+ s", rb"\1N s", b))
    for name in ("last-check.json", "REPORT.md"):
        path = os.path.join(".bloodify", name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
            with open(path, "wb") as f:
                f.write(re.sub(rb'(\n "seconds": )[\d.]+', rb"\1N", plain(untimed(data.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape"))))
    sys.stdout.buffer.write(plain(p.stdout))
    sys.stderr.buffer.write(unquoted(plain(p.stderr)))
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
