"""The behaviour that tests/test_core.py checks, as seen from outside, for either program: python3 port/check/test_core.py [part...]

BLOODIFY         the command to test, such as port/out/bloodify-macos-x86_64; the Python version if it is not set
BLOODIFY_WORKER  how its worker starts; "$BLOODIFY --worker", or bloodify/worker.py if BLOODIFY is not set
"""
import base64
import contextlib
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if "BLOODIFY" in os.environ:
    COMMAND = shlex.split(os.environ["BLOODIFY"])
    COMMAND[0] = os.path.abspath(COMMAND[0]) if "/" in COMMAND[0] else COMMAND[0]
    WORKER = [*COMMAND, "--worker"]
else:
    COMMAND, WORKER = [sys.executable, os.path.join(ROOT, "bin", "bloodify")], [sys.executable, os.path.join(ROOT, "bloodify", "worker.py")]
WORKER = shlex.split(os.environ["BLOODIFY_WORKER"]) if "BLOODIFY_WORKER" in os.environ else WORKER

ARCH = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"  # for the stand-in for Docker
ORIGINAL = '''import sys
from decimal import Decimal, InvalidOperation
total = Decimal(0)
try:
    for n, line in enumerate(open(sys.argv[1], encoding="utf-8"), 1):
        name, qty, price = line.rstrip("\\n").split(",")
        value = (int(qty) * Decimal(price)).quantize(Decimal("0.01"))
        print(f"{name.upper():<10}{value:>12}")
        total += value
except (ValueError, InvalidOperation):
    print(f"line {n}: bad", file=sys.stderr)
    sys.exit(1)
print("TOTAL", total)
'''
BUGGY = ORIGINAL.replace('Decimal("0.01"))\n', 'Decimal("0.01"))\n        value = value or Decimal("0.00")\n')
assert BUGGY != ORIGINAL


def b64(data):
    return base64.b64encode(data).decode()


def text(data):
    return base64.b64decode(data).decode("utf-8", "surrogateescape")


def make_case(args, stdin=b"", files=None):
    return {"args": args, "stdin": b64(stdin), "files": {k: b64(v) for k, v in (files or {}).items()}}


@contextlib.contextmanager
def project(original=ORIGINAL):
    """A temporary project as the current folder."""
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(os.path.realpath(d))
        try:
            put("app.py", original)
            yield
        finally:
            os.chdir(old)


def put(name, content, mode=0o644):
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    os.chmod(name, mode)


def port(source):
    put("port", f"#!{sys.executable}\n{source}", 0o755)


def run(*argv, **env):
    p = subprocess.run([*COMMAND, *argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, **env}, timeout=400)
    out = p.stdout.decode()
    crashed = any(line.startswith(("Traceback", "panic")) for line in out.splitlines())  # not one that a message quotes
    assert not crashed and p.returncode in (0, 1, 2), (p.returncode, out)
    return p.returncode, out


def check_some(seed):
    """A short check; a longer one only if a busy machine left no time to vary anything."""
    for seconds in (6, 20, 60):
        start = time.monotonic()
        code, out = run("check", "--port", "port", "--seconds", str(seconds), "--seed", seed)
        assert time.monotonic() - start < seconds + 40, "ran far past --seconds"
        if last()["counts"]["varied"] + last()["counts"]["varied_unstable"] > 2:
            break
    return code, out


def last():
    with open(".bloodify/last-check.json", encoding="utf-8") as f:
        return json.load(f)


def stored():
    if not os.path.exists(".bloodify/cases.jsonl"):
        return []
    with open(".bloodify/cases.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def original():
    with open(".bloodify/config.json", encoding="utf-8") as f:
        return json.load(f)["original"]


def record_two():
    put("a.csv", "rice,10,55.25\nmustard oil,3,210\n")
    put("b.csv", "salt,2,20.5\n")
    for name in ("a.csv", "b.csv"):
        code, out = run("record", "--original", "python3 app.py", "--case", name, "--file", name)
        assert code == 0 and "exit 0" in out, out


def finds_bug(seed):
    with project():
        record_two()
        port(BUGGY)
        for seconds in ("12", "40"):  # the longer one only if a busy machine did not get far
            code, out = run("check", "--port", "port", "--seconds", seconds, "--seed", str(seed))
            hits = [f for f in last()["failures"] if "-0.00" in text(f["original"]["out"]) and f["title"].startswith("stdout")]
            if hits:
                break
        assert code == 1 and hits, out
        small = "".join(text(v) for v in hits[0]["case"]["files"].values())
        assert "the original has '-' where the port has" in out and hits[0]["title"] in out, out
        assert small.count("\n") <= 1 and len(small) <= 12, small  # such as ",1,-0"
        saved = [c for c in stored() if c.get("found")]
        assert hits[0]["id"] in [c["id"] for c in saved]
        code, out = run("report")
        assert code == 1 and "## Failing" in out and os.path.exists(".bloodify/REPORT.md"), out
        # The saved case alone finds it again, and a corrected port passes it.
        code, out = run("check", "--seconds", "0")
        assert code == 1 and last()["counts"]["varied"] == 0, out
        assert len([c for c in stored() if c.get("found")]) == len(saved)
        port(ORIGINAL)
        code, out = run("report")
        assert code == 1 and "port changed" in out, out
        code, out = run("check", "--seconds", "0")
        assert code == 0, out
        print("seed", seed, "smallest input", repr(small))


def test_bug_seeds_1_to_3():
    for seed in (1, 2, 3):
        finds_bug(seed)


def test_bug_seeds_4_to_6():
    for seed in (4, 5, 6):
        finds_bug(seed)


def test_identical():
    with project():
        record_two()
        port(ORIGINAL)
        code, out = check_some("5")
        assert code == 0 and not last()["failures"] and last()["counts"]["varied"] > 2, out
        assert last()["counts"]["recorded"] == 2 and 0 in last()["exit_codes"], out
        code, out = run("report")
        assert code == 0 and "Not covered" in out and "no case has any" in out, out
        for claim in ("identical", "proven", "correct"):
            assert claim not in out.lower(), claim


def test_unstable():
    with project("import time\nprint(time.time_ns())\n"):
        code, out = run("record", "--original", "python3 app.py")
        assert code == 0 and "UNSTABLE" in out, out
        port("print(1)\n")
        code, out = run("check", "--port", "port", "--seconds", "1")
        assert code == 1 and "NOTHING WAS COMPARED" in out, out
    # Unstable only for some inputs: the port must not be blamed.
    with project("import sys, time\nn = int(sys.argv[1])\nprint(n if n == 5 else time.time_ns())\n"):
        assert run("record", "--original", "python3 app.py", "--case", "5")[0] == 0
        port("import sys\nn = int(sys.argv[1])\nprint(n)\n")
        check_some("1")
        assert last()["counts"]["varied_unstable"] and not last()["failures"], last()


def fake_docker(worker):
    """A ready Docker whose container runs `worker` for a compiled port. Returns the environment for it."""
    here = os.getcwd()
    put("bin/docker", "#!/bin/sh\ncase \"$1\" in version) echo %s;; run) %s;; *) echo sha256:0;; esac\n" % (ARCH, worker), 0o755)
    put("cache/setup-0.0.25.json", json.dumps({"mode": "docker", "blood": here, "arch": ARCH, "image": "sha256:0",
                                               "user": None, "loader": None, "loader_target": None}))
    put("port", "not a script", 0o755)
    return {"PATH": f"{here}/bin:{os.environ['PATH']}", "BLOODIFY_CACHE": f"{here}/cache"}


def test_worker_errors():
    with project():
        record_two()
        put("port", "#!/no/such/interpreter\n", 0o755)
        code, out = run("check", "--port", "port", "--seconds", "1")
        assert code == 1 and "CHECK FAILED" in out and "cannot run" in out, out
        assert run("report")[0] == 1
        for worker, said in (("exit 1", "worker for the port"), ("echo '{}'", "bad answer")):
            code, out = run("check", "--port", "port", "--seconds", "1", **fake_docker(worker))
            assert code == 1 and "CHECK FAILED" in out and said in last()["error"], (out, last()["error"])


def test_hanging_worker():
    """Waits for the whole limit, about 80 seconds."""
    with project():
        record_two()
        code, out = run("check", "--port", "port", "--seconds", "1", **fake_docker("exec sleep 300"))
        assert code == 1 and "stopped answering" in last()["error"], out


def test_wrong_use():
    with project():
        assert run("check", "--port", "port")[0] == 2
        assert run("report")[0] == 2
        assert run("record", "--case", "x")[0] == 2
        assert run("record", "--original", "no-such-program-here")[0] == 2
        for module in ("python3 -m app", "python3.9 -u -W ignore -m app", "/usr/bin/python3 -um app", "python -mapp"):
            code, out = run("record", "--original", module)
            assert code == 2 and "path of a script" in out and not os.path.exists(".bloodify"), out
        assert run("record", "--original", "python3 -u app.py -m x")[0] == 0  # this -m belongs to the script
        os.remove(".bloodify/cases.jsonl")
        assert run("record", "--original", "python3 app.py", "--file", "/etc/hosts")[0] == 2
        put("in.jsonl", '{"args":["x"],"files":{"../x":"1"}}\n')
        assert run("record", "--original", "python3 app.py", "--inputs", "in.jsonl")[0] == 2
        put("in.jsonl", '{"args":["x"],"files":{"x":"é,1,2\\n"}}\n{"args":["y"]}\n')
        code, out = run("record", "--original", "python3 app.py", "--inputs", "in.jsonl")
        assert code == 0 and "2 case(s)" in out, out
        assert original() == ["python3", "app.py"] and text(stored()[0]["expected"]["out"]).startswith("É "), stored()


def test_titles():
    pairs = [  # stdout of the original and of the port, and the title
        ("a\nb -0.00\n", "a\nb  0.00\n", "stdout line 2: the original has '-' where the port has ' '"),
        ("x\n", "\u2028x\n", r"stdout line 1: the original has nothing where the port has '\u2028'"),
        ("é", "e\u0301", r"stdout line 1: the original has '\xe9' where the port has 'e\u0301'"),
        ("चिया", "x", "stdout line 1: the original has 'चिया' where the port has 'x'"),
        ("a\nb", "a", "stdout: only the original has a line 2"),
        ("a", "a!3", "exit code 3 instead of 0"),
        ("a", "a!f", "file 'x' is created, changed or deleted on one side only"),
        ("a", "a!e", "file 'x' is created, changed or deleted on one side only"),
        ("x", "x\u2028", None), ("x", "x\x85", None), ("1.5", "1.6", None), ("22.5", "22.9", None), ("a b", "a  b", None)]
    program = f"""import sys
out, _, more = {{!r}}[int(sys.argv[1])].partition("!")
sys.stdout.buffer.write(out.encode())
if more == "3": sys.exit(3)
if more: open("x", "w").write("" if more == "e" else "1")
"""
    kinds = []
    for i, (a, b, title) in enumerate(pairs):
        with project(program.format([x[0] for x in pairs])):
            assert run("record", "--original", "python3 app.py", "--case", str(i))[0] == 0
            port(program.format([x[1] for x in pairs]))
            assert run("check", "--port", "port", "--seconds", "0")[0] == 1
            (failure, ) = last()["failures"]
            assert title in (None, failure["title"]), (title, failure["title"])
            kinds.append(failure["kind"])
    kinds = kinds[8:]
    assert kinds[0] == kinds[1] != kinds[2] == kinds[3] != kinds[4], kinds


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def test_stop():
    """Being stopped while programs run leaves none behind, also those of a worker that is stopped alone."""
    program = "import os, time\nopen(os.environ['PIDS'], 'a').write(f'{os.getpid()}\\n')\ntime.sleep(60)\n"
    for how in ("command", "worker"):
        with project(program):
            port(program)
            env = {**os.environ, "PIDS": os.path.abspath("pids"), "TMPDIR": os.getcwd()}
            case = make_case([])
            put(".bloodify/config.json", json.dumps({"original": ["python3", "app.py"]}))
            put(".bloodify/cases.jsonl", json.dumps({**case, "unstable": False, "id": "c1", "expected": {
                "id": "0", "code": 0, "out": "", "err": "", "files": {}, "timeout": False, "truncated": False}}) + "\n")
            if how == "command":
                p = subprocess.Popen([*COMMAND, "check", "--port", "port"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            else:
                p = subprocess.Popen(WORKER, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                for x in ({"cmd": [os.path.abspath("port")], "timeout": 30, "jobs": 1}, {"id": "0", **case}):
                    p.stdin.write(json.dumps(x).encode() + b"\n")
                p.stdin.flush()
            while not os.path.exists("pids") or len(open("pids").read().split()) < (2 if how == "command" else 1):
                assert p.poll() is None, p.stderr.read()
                time.sleep(0.05)
            p.terminate()
            code = p.wait(timeout=60)
            err = p.stderr.read()
            assert (code == 130 and b"stopped" in err) if how == "command" else code == (3 if "BLOODIFY" in os.environ else 143), (code, err)
            end = time.monotonic() + 20
            pids = [int(x) for x in open("pids").read().split()]
            while any(map(alive, pids)) and time.monotonic() < end:
                time.sleep(0.05)
            assert not [x for x in os.listdir(".") if x.startswith("bloodify-")], how
            assert not [x for x in pids if alive(x)], how


def worker(program, *cases, timeout=40, jobs=1):
    """Feeds cases straight to the worker."""
    lines = [{"cmd": [sys.executable, "-c", program], "timeout": timeout, "jobs": jobs}]
    lines += [{"id": str(i), **c} for i, c in enumerate(cases)]
    p = subprocess.run(WORKER, input="\n".join(map(json.dumps, lines)) + "\n", capture_output=True, text=True)
    return [json.loads(x) for x in p.stdout.splitlines()], p


def test_worker():
    prog = """import os, sys
data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data[::-1]); print(sys.argv[1:], file=sys.stderr)
print(sorted(os.listdir("."))); open("new", "w").write("n"); open("d/a", "a").write("+"); os.remove("b"); sys.exit(7)"""
    case = make_case(["é", ""], b"\xff\x00ab", {"d/a": b"1", "b": b"2", "keep": b"3"})
    (r, again), _ = worker(prog, case, case)
    assert r["code"] == 7 and text(r["out"]) == "ba\0\udcff['b', 'd', 'keep']\n", r
    assert text(r["err"]) == "['é', '']\n" and r["files"] == {"new": b64(b"n"), "d/a": b64(b"1+"), "b": None}, r
    assert {**again, "id": "0"} == r, "cases are not isolated"
    (r, ), _ = worker("import os, sys; print(os.fsencode(sys.argv[1]))", make_case(["a\udcff\udcc3"]))
    assert text(r["out"]) == "b'a\\xff\\xc3'\n", "an argument that is not UTF-8 was changed"
    # A child that keeps the pipes open is ended with its parent; big input to a program that ignores it is fine.
    start = time.monotonic()
    (r, ), _ = worker("import subprocess; subprocess.Popen(['sleep', '60']); print('x', flush=True)",
                      make_case([], b"x" * 10 ** 6), timeout=6)
    assert r["timeout"] and text(r["out"]) == "x\n" and time.monotonic() - start < 50, r
    (r, ), _ = worker("while True: print('y' * 1000)", make_case([]))
    assert r["truncated"] and not r["timeout"], "output was not capped"
    # Several at once: each case waits until all four have started. Answers keep the order of the cases.
    with tempfile.TemporaryDirectory() as shared:
        got, _ = worker("""import os, sys, time
open(os.path.join(sys.argv[1], sys.argv[2]), "w").close()
while len(os.listdir(sys.argv[1])) < 4: time.sleep(0.02)
time.sleep(float(sys.argv[2])); print(sys.argv[2])""", *[make_case([shared, x]) for x in ("0.6", "0.4", "0", "0.2")], jobs=4)
        assert [(text(r["out"]), r["timeout"]) for r in got] == [(x + "\n", False) for x in ("0.6", "0.4", "0", "0.2")], got
    for bad in ("/tmp/x", "../x", "a/../../x"):
        got, p = worker("print(1)", {"args": [], "stdin": "", "files": {bad: ""}})
        assert not got and p.returncode and "unsafe" in p.stderr, p


def test_speed_and_size():
    with project():
        record_two()
        port("import time\ntime.sleep(0.2)\n" + ORIGINAL)
        assert run("check", "--port", "port", "--seconds", "0")[0] == 0
        code, out = run("report")
        s, z = last()["speed"], last()["size"]
        assert len(s["original"]) == len(s["port"]) >= 5 and min(s["port"]) > 0.2 > min(s["original"]), s
        assert z == {"original": len(ORIGINAL), "port": os.path.getsize("port")}, z
        assert "The port was slower" in out and "one at a time" in out and "speed on other inputs" in out, out
        port("print(1)\n")
        assert run("check", "--port", "port", "--seconds", "0")[0] == 1
        out = run("report")[1]
        assert "Time per run" not in out and "- speed\n" in out and "Size: the port" in out, out


def test_source_values():
    """A mistake at a limit that only the source of the original names is found, and so is one in a special word."""
    app = "n, word = input().split()\nprint('many' if int(n) > 4711 else 'few', 'free' if word == 'staff' else 'full')\n"
    for change in (("> 4711", ">= 4711"), ("'staff'", "'nobody'")):
        with project(app):
            put("in", "3 guest\n")
            assert run("record", "--original", "python3 app.py", "--stdin", "in")[0] == 0
            port(app)
            assert run("check", "--port", "port", "--seconds", "3", "--seed", "1")[0] == 0
            port(app.replace(*change))
            code, out = run("check", "--port", "port", "--seconds", "40", "--seed", "1")
            assert code == 1 and "stdout" in out, out


def test_vary_is_safe():
    """The original notes every input it gets: none may hold a path or an option that was not in a recorded case."""
    sys.path.insert(0, ROOT)
    from bloodify.vary import outside
    log = "import json, os, sys\nd = sys.stdin.buffer.read().decode('utf-8', 'surrogateescape')\n" \
          "f = {n: open(n, encoding='utf-8', errors='surrogateescape', newline='').read() for n in ['in.csv'] if os.path.exists(n)}\n" \
          "with open(os.environ['SEEN'], 'a') as o: o.write(json.dumps([sys.argv[1:], d, f]) + '\\n')\n"
    with project(log):
        put("cases.jsonl", "".join(json.dumps(x) + "\n" for x in (
            {"args": ["-v", "--out=x", "data/in.txt", "in.csv", "report", "5"], "stdin": "see /tmp/a and x/y, 5 or ../b\n",
             "files": {"in.csv": 'a,"b ""c""",3\n/usr/lib,~/x,1.5\n'}}, {"args": ["-v", "--out=x", "json", "7"], "stdin": "</b>1</i>\n"})))
        seen = os.path.abspath("seen")
        assert run("record", "--original", "python3 app.py", "--inputs", "cases.jsonl", SEEN=seen)[0] == 0
        port("")
        runs = []
        for _ in range(2):
            put("seen", "")
            code, out = run("check", "--port", "port", "--seconds", "15", "--seed", "1", SEEN=seen)
            assert code == 0, out
            runs.append(set(open("seen").read().splitlines()))
        args = set()
        for a, stdin, files in map(json.loads, set.union(*runs)):
            assert a[:2] == ["-v", "--out=x"] and len(a) in (4, 6), a
            assert len(a) == 4 or a[2:4] == ["data/in.txt", "in.csv"], a
            for x in a[2:]:
                assert x in ("data/in.txt", "in.csv") or "/" not in x and not (x.startswith("-") and not x[1:2] in ("", *"0123456789.niNI")), x
            for t in [stdin, *files.values()]:
                assert outside(t) <= {"/tmp/a", "../b", "/usr/lib", "~/x", "/b", "/i"}, t
            args.update(a)
        few, many = sorted(runs, key=len)
        assert len(few) > 20 and {"report", "json", "5", "7"} < args, len(few)
        assert len(few - many) <= 16, "a seed must repeat"  # only the last round of a run may be cut elsewhere
        print(len(few), len(many), "inputs seen")
    with project(log):  # nothing but an option: there is nothing to vary
        assert run("record", "--original", "python3 app.py", "--case=-v", SEEN=os.devnull)[0] == 0
        port("")
        code, out = run("check", "--port", "port", "--seconds", "5", SEEN=os.devnull)
        assert code == 0 and "no new variation" in out, out


def test_moved_and_slow_cases():
    """A moved project keeps its crash cases, and a long replay still leaves time for varied inputs."""
    slow = "import sys, time\ntime.sleep(0.3)\nprint(int(sys.stdin.read()) * 2)\n"
    with project(slow):
        cases = [{"args": [], "stdin": s, "files": {}} for s in ["x", *map(str, range(1, 12))]]
        put("cases.jsonl", "".join(json.dumps(c) + "\n" for c in cases))
        code, out = run("record", "--original", "python3 app.py", "--inputs", "cases.jsonl")
        assert code == 0, out
        os.mkdir("moved")
        for name in ("app.py", ".bloodify"):
            os.rename(name, f"moved/{name}")
        os.chdir("moved")
        port(slow)
        code, out = run("check", "--port", "port", "--seconds", "1")
        n = last()
        assert not n["unstable"] and n["counts"]["recorded"] == 12, out
        assert n["counts"]["crashed"] and n["counts"]["varied"], out


def main():
    names, failed = sys.argv[1:], 0
    for name in names or [n for n in globals() if n.startswith("test_")]:
        start = time.monotonic()
        try:
            globals()[name]()
            print(f"ok   {name} {time.monotonic() - start:.1f}s", flush=True)
        except Exception as error:
            failed += 1
            print(f"FAIL {name} {time.monotonic() - start:.1f}s {type(error).__name__}: {str(error)[:1500]}", flush=True)
    print("all passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
