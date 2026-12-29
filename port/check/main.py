"""Compare the whole command line of the port with the original's: the same commands in two copies of a project.

usage: python3 check/main.py PORT_BINARY [NAME]
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from times import untimed

HERE = os.path.dirname(os.path.abspath(__file__))
SIDES = {"python": [sys.executable, os.path.join(os.path.dirname(os.path.dirname(HERE)), "bin", "bloodify")], "port": [os.path.abspath(sys.argv[1])]}
APP = """import sys
args = sys.argv[1:]
if args[:1] == ["crash"]:
    raise SystemError("boom")
if args[:1] == ["random"]:
    import random
    print(random.random())
elif args[:1] == ["slow"]:
    import time
    time.sleep(60)
elif args[:1] == ["write"]:
    open(args[1], "w").write(sys.stdin.read().upper())
elif args[:1] == ["fail"]:
    sys.exit("failed: " + " ".join(args[1:]))
else:
    total = 0
    for line in sys.stdin:
        name, _, number = line.rstrip("\\n").partition(",")
        try:
            total += int(number)
            print(f"{name.title()}: {int(number):>6}")
        except ValueError:
            print(f"bad line: {line.strip()!r}", file=sys.stderr)
    for a in args:
        try:
            print(a, len(open(a).read().split()))
        except OSError as e:
            sys.exit(f"{a}: {e.strerror}")
    print("total", total)
"""
PORT = "#!" + sys.executable + "\n"
# name: what the port does wrong
PORTS = {
    "same": PORT + APP,
    "wrong": PORT + APP.replace(":>6", "").replace("name.title()", "name.capitalize()").replace("e.strerror", "'no file'").replace("bad line", "bad  line"),
    "exit": PORT + APP.replace('sys.exit("failed: "', 'print("failed: "'),
    "files": PORT + APP.replace(".upper()", ""),
    "slow": PORT + APP.replace("raise", "import time; time.sleep(60); raise"),
    "random": PORT + APP.replace('print("total", total)', 'import random; print("total", random.random())'),
    # Ends each output with one of 20 signs, chosen by the input: more kinds of mismatch than a check looks for, so that
    # both programs stop at the same input whatever their speed, with time left for shrinking.
    "signs": PORT + "import io, sys, zlib; sys.stdin = io.StringIO(sys.stdin.buffer.read().decode('utf-8', 'surrogateescape'))\n"
             + "seen = repr((sys.argv[1:], sys.stdin.getvalue())).encode()\n" + APP
             + "print('!#$%&*+-/;<=>?@^|~:'[zlib.crc32(seen) % 20])\n",
    "gone": "#!/no/such/interpreter\n",
}
INPUTS = [
    {"args": [], "stdin": "ann,3\nbob smith,40\n"}, {"args": ["a.txt"], "stdin": "x,1\n", "files": {"a.txt": "one two  three\n"}},
    {"args": ["missing"]}, {"args": ["fail", "now"]}, {"args": ["write", "out.txt"], "stdin": "é hello\n"}, {"args": [], "stdin": "bad\n5\nq,x\n"},
]
RECORD = ["record", "--original", f"{sys.executable} app.py", "--inputs", "inputs.jsonl"]
# name: files of the project, and the commands to run in it
RUNS = {
    "record, check, report": ({}, [RECORD, ["check", "--port", "same", "--seconds", "0", "--seed", "1"], ["report"], ["check", "--seconds=0", "--seed", "2"]]),
    "one case": ({"in.txt": "a,1\n", "d/f.txt": "x y"}, [
        ["record", "--original", f"{sys.executable} app.py", "--case", "d/f.txt", "--file", "d/f.txt", "--stdin", "in.txt"],
        ["record", "--case", "d/f.txt /etc/hosts 'a b.txt'"], ["record", "--case", ""], ["record", "--case", "x", "--file", "../outside"], ["report"]]),
    "unstable": ({}, [RECORD, ["record", "--case", "random"], ["check", "--port", "same", "--seconds", "0", "--seed", "1"], ["report"]]),
    "crash": ({}, [RECORD, ["record", "--case", "crash"], ["check", "--port", "exit", "--seconds", "0", "--seed", "1"], ["report"]]),
    "too slow": ({}, [["record", "--original", f"{sys.executable} app.py", "--case", "slow"]]),
    **{f"port {p}": ({}, [RECORD, ["check", "--port", p, "--seconds", "0", "--seed", "3"], ["report"]]) for p in ("exit", "files", "gone")},
    "port random": ({}, [RECORD, ["check", "--port", "random", "--seconds", "0", "--seed", "3"]]),
    "hang": ({}, [RECORD, ["record", "--case", "crash"], ["check", "--port", "slow", "--seconds", "0", "--seed", "3"], ["report"]]),
    **{f"varied, seed {n}": ({}, [RECORD, ["check", "--port", "signs", "--seconds", "200", "--seed", str(n)], ["report"], ["check", "--seconds", "0", "--seed", "1"]]) for n in (11, 12)},
    "changed later": ({}, [RECORD, ["check", "--port", "same", "--seconds", "0", "--seed", "1"], ["record", "--case", "missing2"], ["report"]]),
    "wrong use": ({}, [["check"], ["report"], ["record"], RECORD, ["check"], ["check", "--port", "nope"], ["check", "--port", "same", "--seconds", "-1"],
                       ["record", "--original", "python3 other.py"], ["record", "--original", "/no/such"], ["record", "--original", "python3 -m x"]]),
    # A stored case with a key that no version knows keeps it, also when it is found again or stored anew.
    "unknown keys": ({".bloodify/config.json": '{"more": [1, 2.50], "original": ["%s", "app.py"], "port": "x"}' % sys.executable, ".bloodify/cases.jsonl":
                      '{"note": "é", "id": "c4", "args": ["fail", "now"], "stdin": "", "files": {}, "unstable": false, "expected": {"id": "0", "code": 9, "out": "", "err": "", "files": {}, "timeout": false, "truncated": false, "x": 1}}\n'
                      '{"args": [], "found": "f", "stdin": "", "files": {}, "note": {"b": 1, "a": []}, "id": "c2", "unstable": false, "expected": {"id": "0", "code": 0, "out": "", "err": "", "files": {}, "timeout": false, "truncated": false}}\n'},
                     [["record", "--case", "x"], ["check", "--port", "exit", "--seconds", "0", "--seed", "1"], ["record", "--case", ""], ["report"]]),
    "very long": ({}, [["record", "--original", f"{sys.executable} app.py", "--case", ""], ["check", "--port", "signs", "--seconds", "1e300", "--seed", "4"]]),
    "no cases": ({}, [["check", "--port", "same"]]),
    "inputs": ({"empty": "\n\n", "list": "[1]\n", "key": '{"arg": []}', "type": '{"args": [1]}', "type2": '{"stdin": null}', "files": '{"files": []}', "path": '{"files": {"../x": ""}}', "bom": '\ufeff{"args": ["x"]}'},
               [["record", "--original", f"{sys.executable} app.py", "--inputs", f] for f in ("empty", "list", "key", "type", "type2", "files", "path", "nofile", ".", "bom")]),
    "values with spaces": ({}, [["record", f"--original={sys.executable} app.py", "--case=sum 'a b'"], ["record", "--cas=a b"],
                                ["record", "--case", "--nope=a b"], ["record", "--case", "--stdin=a b"], ["record", "--nope=a b"],
                                ["check", "--seconds=1 2"], ["check", "-h=1 2"], ["check", "-hx y"], ["check", "-h=1"], ["--help=1 2"], ["-x y"]]),
    "arguments": ({}, [[], ["-h"], ["--help"], ["record", "-h"], ["check", "--help"], ["report", "-h"], ["blood", "-h"], ["setup", "-h"], ["nope"], ["check", "--seconds"], ["check", "--seconds", "x"],
                       ["check", "--seconds", ""], ["check", "--seconds", "1_0"], ["check", "--seed", "1.5"], ["check", "--seed", " +7 "], ["check", "--seed", "-7"], ["check", "--bad"], ["check", "extra", "--x"],
                       ["check", "--se", "1"], ["check", "--sec", "1"], ["record", "--fi"], ["record", "--case", "-v"], ["record", "--case", "-n 5"], ["record", "--case=-v"], ["record", "--case", "-5"],
                       ["check", "--", "extra"], ["-x"], ["-x", "check"], ["--help=3"], ["check", "--help=3"], ["check", "-hx"], ["record", "-"], ["record", "--original", "a 'b"], ["record", "--original", ""]]),
}


def make(folder, files):
    os.makedirs(folder)
    everything = {"app.py": APP, "inputs.jsonl": "".join(json.dumps(x) + "\n" for x in INPUTS), **PORTS, **files}
    for name, content in everything.items():
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(content)
        if name in PORTS:
            os.chmod(path, 0o755)


def plain(s):
    """Without what differs from run to run: seconds, random numbers, and the b that Python puts before the name of a program.
    Also without the quotes that some versions of Python put around the choices of an argument."""
    s = re.sub(r"\(choose from [^)]*\)", lambda m: m[0].replace("'", ""), untimed(s))
    s = re.sub(r'"(out|err)": "([A-Za-z0-9+/=]+)"', lambda m: f'"{m[1]}": {base64.b64decode(m[2])!r}', s)
    s = re.sub(r"(\(seed \d+, )[\d.]+ s", r"\1N s", s)
    s = re.sub(r'"seconds": [\d.]+', '"seconds": N', s)
    s = re.sub(r"\b0\.\d{6,}", "0.N", s)
    s = re.sub(r"\(choose from [^)]*\)", lambda m: m[0].replace("'", ""), s)
    return re.sub(r"(\[Errno \d+\] [^:]*: )b'", r"\1'", s)


def run(argv, files, commands):
    top = os.path.join(os.path.realpath(tempfile.gettempdir()), f"bloodify-main-{os.getpid()}")  # the same for both
    folder = os.path.join(top, "p")
    try:
        make(folder, files)
        with open(os.path.join(top, "outside"), "w") as f:
            f.write("x")
        out = []
        for c in commands:
            p = subprocess.run([*argv, *c], cwd=folder, capture_output=True, timeout=300, env={**os.environ, "COLUMNS": "80", "NO_COLOR": "1"})
            state = {}
            for root, _, names in os.walk(os.path.join(folder, ".bloodify")):
                for n in names:
                    with open(os.path.join(root, n), encoding="utf-8") as f:
                        state[n] = plain(f.read()) + "\nrights %o" % os.fstat(f.fileno()).st_mode
            out.append({"command": c, "exit": p.returncode, "out": plain(p.stdout.decode()), "err": plain(p.stderr.decode()), **state})
        return out
    finally:
        shutil.rmtree(top)


good = total = 0
for name, (files, commands) in RUNS.items():
    if len(sys.argv) > 2 and sys.argv[2] not in name:
        continue
    a, b = (run(argv, files, commands) for argv in SIDES.values())
    for x, y in zip(a, b):
        total += 1
        parts = [k for k in {**x, **y} if x.get(k) != y.get(k)]
        good += not parts
        for k in parts:
            u, v = (str(z.get(k)).split("\n") for z in (x, y))
            at = next((i for i, (p, q) in enumerate(zip(u, v)) if p != q), min(len(u), len(v)))
            print(f"DIFFERS: {name}: {' '.join(x['command'])[-60:]}: {k}, line {at + 1}\n  python: {(u + [''])[at][:300]!r}\n  port:   {(v + [''])[at][:300]!r}")
print(f"command line: {good} of {total} commands match")
sys.exit(good != total)
