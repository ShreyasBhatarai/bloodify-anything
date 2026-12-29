"""Lets Bloodify check a whole `bloodify` command against another one.

    python3 whole.py --cases > inputs.jsonl     projects with their state, and one command for each
    python3 whole.py COMMAND... -- ARGS         runs `COMMAND... ARGS` here, without what differs from run to run

    bloodify record --original "python3 /abs/whole.py python3 /abs/bin/bloodify --" --inputs inputs.jsonl
    bloodify check --port port.sh               port.sh:  #!/bin/sh
                                                          exec python3 /abs/whole.py /abs/port/out/bloodify-... -- "$@"

Run-to-run differences are the seconds a check took and the b that Python puts before the name of a program. A case
cannot have programs among its files, so a file that starts with #! is made one here. __pycache__ is not made.
"""
import json
import os
import re
import subprocess
import sys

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


def main():
    if sys.argv[1:] == ["--cases"]:
        return cases()
    at = sys.argv.index("--")
    for root, _, names in os.walk("."):
        for n in names:
            path = os.path.join(root, n)
            with open(path, "rb") as f:
                if f.read(2) == b"#!":
                    os.chmod(path, 0o755)
    env = {**os.environ, "COLUMNS": "80", "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([*sys.argv[1:at], *sys.argv[at + 1:]], capture_output=True, env=env)
    plain = lambda b: re.sub(rb"(\[Errno \d+\] [^:]*: )b'", rb"\1'", re.sub(rb"(\(seed -?\d+, )[\d.]+ s", rb"\1N s", b))
    for name in ("last-check.json", "REPORT.md"):
        path = os.path.join(".bloodify", name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
            with open(path, "wb") as f:
                f.write(re.sub(rb'(\n "seconds": )[\d.]+', rb"\1N", plain(untimed(data.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape"))))
    sys.stdout.buffer.write(plain(p.stdout))
    sys.stderr.buffer.write(plain(p.stderr))
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
