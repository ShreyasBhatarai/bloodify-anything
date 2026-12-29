"""python3 tests/test_core.py [part...]   Plain asserts; at most 2 parts run at once."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from bloodify import cli, compare, measure, vary  # noqa: E402
from bloodify.project import Project, b64, make_case, text  # noqa: E402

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


@contextlib.contextmanager
def project(original=ORIGINAL):
    """A temporary project as the current folder."""
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        try:
            put("app.py", original)
            yield
        finally:
            os.chdir(old)


def put(name, content, mode=0o644):
    with open(name, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    os.chmod(name, mode)


def port(source):
    put("port", f"#!{sys.executable}\n{source}", 0o755)


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:  # argparse
            code = e.code
    return code, out.getvalue()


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
    return Project().read("last-check.json")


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
        compare.MAX_KINDS = 1  # stop once found, so a busy machine only makes this slower
        code, out = run("check", "--port", "port", "--seconds", "60", "--seed", str(seed))
        assert code == 1, out
        hits = [f for f in last()["failures"] if "-0.00" in text(f["original"]["out"]) and f["title"].startswith("stdout")]
        assert hits, out
        small = "".join(text(v) for v in hits[0]["case"]["files"].values())
        assert "the original has '-' where the port has" in out and hits[0]["title"] in out, out
        assert small.count("\n") <= 1 and len(small) <= 12, small  # such as ",1,-0"
        saved = [c for c in Project().cases if c.get("found")]
        assert hits[0]["id"] in [c["id"] for c in saved]
        code, out = run("report")
        assert code == 1 and "## Failing" in out and os.path.exists(".bloodify/REPORT.md"), out
        # The saved case alone finds it again, and a corrected port passes it.
        code, out = run("check", "--seconds", "0")
        assert code == 1 and last()["counts"]["varied"] == 0, out
        assert len([c for c in Project().cases if c.get("found")]) == len(saved)
        port(ORIGINAL)
        code, out = run("report")
        assert code == 1 and "port changed" in out, out
        code, out = run("check", "--seconds", "0")
        assert code == 0, out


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


def test_speed_and_size():
    with project():
        record_two()
        port("import time\ntime.sleep(0.2)\n" + ORIGINAL)
        assert run("check", "--port", "port", "--seconds", "0")[0] == 0
        code, out = run("report")
        s, z = last()["speed"], last()["size"]
        assert len(s["original"]) == len(s["port"]) >= measure.LEAST and min(s["port"]) > 0.2, s
        assert z == {"original": len(ORIGINAL), "port": os.path.getsize("port")}, z
        assert "The port was slower" in out and "one at a time" in out and "speed on other inputs" in out, out
        port("print(1)\n")
        assert run("check", "--port", "port", "--seconds", "0")[0] == 1
        out = run("report")[1]
        assert "Time per run" not in out and "- speed\n" in out and "Size: the port" in out, out
    runs = [0.050, 0.052, 0.054, 0.056, 0.060]
    assert "noise" in measure.verdict(runs, [x - 0.002 for x in runs])
    assert measure.verdict(runs, [x / 10 for x in runs]) == "The port was quicker."
    far = {"speed": {"original": runs, "port": [0.001] * 5, "cases": 2, "machine": "Mac", "docker": True}}
    said = "\n".join(measure.describe(far))
    assert "cannot be compared" in said and "quicker" not in said, said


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


def test_worker_errors():
    with project():
        record_two()
        put("port", "#!/no/such/interpreter\n", 0o755)
        code, out = run("check", "--port", "port", "--seconds", "1")
        assert code == 1 and "CHECK FAILED" in out and "cannot run" in out, out
        assert run("report")[0] == 1
        p = Project()
        for worker, said in ((["false"], "worker for the port"), (["echo", "{}"], "bad answer")):
            result = compare.Check(p, worker, ["x"], 1, 1).run()
            assert said in result["error"], result["error"]
        limits = compare.START, compare.TIMEOUT
        compare.START = -10
        side = compare.Side("port", ["sleep", "60"], ["x"], timeout=1)
        try:
            side.run(p.cases[:1])
            raise AssertionError("a hanging worker was accepted")
        except compare.WorkerError as e:
            assert "stopped answering" in str(e), e
        finally:
            side.close()
            compare.START, compare.TIMEOUT = limits


def test_wrong_use():
    with project():
        assert run("check", "--port", "port")[0] == 2
        for seconds in ("inf", "nan", "x"):
            code, out = run("check", "--port", "port", "--seconds", seconds)
            assert code == 2 and "argument --seconds" in out, out
        assert run("report")[0] == 2
        assert run("record", "--case", "x")[0] == 2
        assert run("record", "--original", "no-such-program-here")[0] == 2
        for module in ("python3 -m app", "python3.9 -u -W ignore -m app", "/usr/bin/python3 -um app", "python -mapp"):
            code, out = run("record", "--original", module)
            assert code == 2 and "path of a script" in out and not Project().config and not Project().cases, out
        Project().set_original("python3 -u app.py -m x")  # this -m belongs to the script
        assert run("record", "--original", "python3 app.py", "--file", "/etc/hosts")[0] == 2
        put("in.jsonl", '{"args":["x"],"files":{"../x":"1"}}\n')
        assert run("record", "--original", "python3 app.py", "--inputs", "in.jsonl")[0] == 2
        put("in.jsonl", '{"args":["x"],"files":{"x":"é,1,2\\n"}}\n{"args":["y"]}\n')
        code, out = run("record", "--original", "python3 app.py", "--inputs", "in.jsonl")
        assert code == 0 and "2 case(s)" in out, out
        assert Project().original()[1] == os.path.join(os.getcwd(), "app.py")


def test_titles():
    def said(a, b, **more):
        o = {"code": 0, "out": b64(a.encode()), "err": "", "files": {}, "timeout": False}
        p = {**o, "out": b64(b.encode()), **more}
        kind = compare.kind_of([f for f in compare.FIELDS if o[f] != p[f]], o, p)
        return kind, compare.title({"kind": kind, "original": o, "port": p})
    assert said("a\nb -0.00\n", "a\nb  0.00\n")[1] == "stdout line 2: the original has '-' where the port has ' '"
    assert said("x\n", "\u2028x\n")[1] == r"stdout line 1: the original has nothing where the port has '\u2028'"
    assert said("é", "e\u0301")[1] == r"stdout line 1: the original has '\xe9' where the port has 'e\u0301'"
    assert said("चिया", "x")[1] == "stdout line 1: the original has 'चिया' where the port has 'x'"
    assert said("a\nb", "a")[1] == "stdout: only the original has a line 2"
    assert said("a", "a", code=3)[1] == "exit code 3 instead of 0"
    assert said("a", "a", files={"x": None})[1] == "file 'x' is created, changed or deleted on one side only"
    assert said("a", "a", files={"x": ""})[1] == "file 'x' is created, changed or deleted on one side only"  # empty
    kinds = [said(a, b)[0] for a, b in (("x", "x\u2028"), ("x", "x\x85"), ("1.5", "1.6"), ("22.5", "22.9"), ("a b", "a  b"))]
    assert kinds[0] == kinds[1] != kinds[2] == kinds[3] != kinds[4], kinds


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def test_stop():
    """Being stopped while programs run leaves none behind, also those of a worker that hangs."""
    program = "import os, time\nopen(os.environ['PIDS'], 'a').write(f'{os.getpid()}\\n')\ntime.sleep(60)\n"
    for how in ("signal", "hang"):
        with project(program):
            port(program)
            os.environ.update(PIDS=os.path.abspath("pids"), TMPDIR=os.getcwd())
            Project().save_config(original=["python3", "app.py"])
            case = make_case([])
            Project().add({**case, "unstable": False, "expected": {"code": 0}})
            if how == "signal":
                p = subprocess.Popen([sys.executable, os.path.join(ROOT, "bin", "bloodify"), "check", "--port", "port"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            else:
                side = compare.Side("port", compare.HOST, [os.path.abspath("port")])
                side.p.stdin.write((side.first + json.dumps({"id": "0", **case}) + "\n").encode())
                side.p.stdin.flush()
            while not os.path.exists("pids") or len(open("pids").read().split()) < (2 if how == "signal" else 1):
                time.sleep(0.05)
            if how == "signal":
                p.terminate()
                _, err = p.communicate(timeout=60)
                assert p.returncode == 130 and b"stopped" in err, (p.returncode, err)
            else:
                side.stop()
            end = time.monotonic() + 20
            while any(alive(int(x)) for x in open("pids").read().split()) and time.monotonic() < end:
                time.sleep(0.05)
            assert not [x for x in os.listdir(".") if x.startswith("bloodify-")], how
            assert not [x for x in map(int, open("pids").read().split()) if alive(x)], how


def worker(program, *cases, timeout=40, jobs=1):
    """Feeds cases straight to worker.py."""
    lines = [{"cmd": [sys.executable, "-c", program], "timeout": timeout, "jobs": jobs}]
    lines += [{"id": str(i), **c} for i, c in enumerate(cases)]
    p = subprocess.run(compare.HOST, input="\n".join(map(json.dumps, lines)) + "\n", capture_output=True, text=True)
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


def test_vary_is_safe():
    cases = [make_case(["-v", "--out=x", "data/in.txt", "in.csv", "report", "5"], b"see /tmp/a and x/y, 5 or ../b\n",
                       {"in.csv": b'a,"b ""c""",3\n/usr/lib,~/x,1.5\n'}),
             make_case(["-v", "--out=x", "json", "7"], b"</b>1</i>\n")]
    for c in cases:
        c["expected"] = {"code": 0}
    v, args = vary.Varier(cases, 1), set()
    one = [json.dumps(v.next()) for _ in range(4000)]
    for c in map(json.loads, one):
        assert c["args"][:2] == ["-v", "--out=x"] and len(c["args"]) in (4, 6), c
        if len(c["args"]) == 6:
            assert c["args"][2:4] == ["data/in.txt", "in.csv"], c
        for a in c["args"][2:]:
            assert a in ("data/in.txt", "in.csv") or "/" not in a and not (a.startswith("-") and not a[1:2] in ("", *"0123456789.niNI")), a
        for t in [c["stdin"], *c["files"].values()]:
            assert vary.outside(text(t)) <= {"/tmp/a", "../b", "/usr/lib", "~/x", "/b", "/i"}, text(t)
        args.update(c["args"])
    assert len(set(one)) == 4000 and {"report", "json", "5", "7"} < args
    v = vary.Varier(cases, 1)
    assert [json.dumps(v.next()) for _ in range(4000)] == one, "a seed must repeat"
    flags_only = make_case(["-v"])
    flags_only["expected"] = {"code": 0}
    assert vary.Varier([flags_only], 1).next() is None
    empty = make_case(["in.csv"], b"", {"in.csv": b""})
    empty["expected"] = {"code": 0}
    v = vary.Varier([empty], 1)
    assert any([v.next()["files"]["in.csv"] for _ in range(300)]), "an empty file must be varied too"


SOURCE = r'''if (kind == "VIP10" && n > 144 || w >= 0.5f) { /* don't, N/A */ s = "N/A"; f = `it's`; x2 = 1_000_000; }
open("/etc/passwd"); open("../up"); rm("C:\\Users"); run("--force", '-n', "~root", "data.db"); t = "a\tb"; y = 1e400;
'''


def test_literals():
    numbers, strings = vary.literals(SOURCE)
    assert {"143", "144", "145", "0.4", "0.5", "0.6", "999999", "1000000", "1000001"} <= set(numbers), numbers
    assert not {"2", "10"} & set(numbers), "digits inside a name are not a number"
    assert strings == ["VIP10", "N/A", "it's", "a\tb"], strings  # no paths, files or flags
    many = vary.literals("".join(f'"w{i}" {i}\n' for i in range(100000)))
    assert max(map(len, many)) <= 3 * vary.LITERALS, "a big source must not take over"
    start = time.monotonic()
    vary.literals("'\"`" * 50000 + "\\" * 300000 + "9" * 300000)
    assert time.monotonic() - start < 5


def test_source_values():
    """Values from the source reach stdin and files. Its words never become arguments: they may be commands."""
    case = make_case(["show", "7", "o.csv"], b"rice,3,abc\n", {"o.csv": b"rice,3,abc\n"})
    case["expected"] = {"code": 0}
    v, args, texts = vary.Varier([case], 1, SOURCE + '"purge" "nan" "-0x"'), set(), []
    made = [v.next() for _ in range(3000)]
    for c in made:
        args.update(c["args"])
        texts += [text(c["stdin"]), text(c["files"]["o.csv"])]
    assert {"143", "144", "145"} <= args and not {"purge", "VIP10", "N/A", "--force", "-n", "-0x", "data.db"} & args, args
    for word in ("VIP10", "N/A", "purge", "144"):
        assert any(word in t for t in texts), word
    for t in [*texts, *args]:
        assert not vary.outside(t) and "Users" not in t and "data.db" not in t, t
    v = vary.Varier([case], 1, SOURCE + '"purge" "nan" "-0x"')
    assert [v.next() for _ in range(3000)] == made, "a seed must repeat"


def test_source_files():
    with project():
        Project().save_config(original=["python3", "app.py"])
        assert Project().source() == ORIGINAL
        put("tool", "\x7fELF\0'x'", 0o755)
        Project().save_config(original=["./tool", "app.py"])
        assert Project().source() == ORIGINAL, "a compiled program is not source"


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


def test_long_words():
    start = time.monotonic()
    assert vary.outside("x" * 131072 + ",a/../b,~/c,/etc,x..y") == {"a/../b", "~/c", "/etc", "x..y"}
    assert time.monotonic() - start < 2


def main():
    names = sys.argv[1:]
    if names:
        for name in names:
            globals()[name]()
        return 0
    waiting, running, failed = [n for n in globals() if n.startswith("test_")], [], 0
    while waiting or running:
        while waiting and len(running) < 2:
            name = waiting.pop(0)
            log = tempfile.TemporaryFile("w+")
            running.append((name, time.monotonic(), log, subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), name], stdout=log, stderr=log)))
        time.sleep(0.05)
        for job in [j for j in running if j[3].poll() is not None]:
            running.remove(job)
            name, start, log, p = job
            print(f"{'ok  ' if p.returncode == 0 else 'FAIL'} {name} {time.monotonic() - start:.1f}s", flush=True)
            if p.returncode:
                failed += 1
                log.seek(0)
                print(log.read())
    print("all passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
