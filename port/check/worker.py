"""Compare the worker of the port with worker.py: the same lines in, the same answers out.

usage: python3 check/worker.py PORT_BINARY
"""
import base64
import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIDES = {"python": [sys.executable, os.path.join(os.path.dirname(os.path.dirname(HERE)), "bloodify", "worker.py")], "port": [os.path.abspath(sys.argv[1]), "--worker"]}
PY = [sys.executable, "-c"]
CAT = [*PY, "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"]
ARGS = [*PY, "import os, sys; print([os.fsencode(a) for a in sys.argv[1:]])"]
MESS = [*PY, """import os, sys
print(sorted(os.listdir('.')))
open('new.txt', 'w').write('new'); os.makedirs('deep/er'); open('deep/er/x', 'wb').write(bytes(range(256)))
os.symlink('nowhere', 'link'); os.symlink('deep', 'folder link'); os.mkfifo('pipe'); open('empty', 'w')
open('secret', 'w').write('s'); os.chmod('secret', 0)
if os.path.exists('a/b.txt'): os.remove('a/b.txt')
if os.path.exists('same'): open('same', 'w').write('same')
if os.path.exists('change'): open('change', 'a').write('!')"""]


def b64(data):
    return base64.b64encode(data).decode()


def case(args=(), stdin=b"", files=None, id="0"):
    return {"id": id, "args": list(args), "stdin": b64(stdin), "files": {k: b64(v) for k, v in (files or {}).items()}}


# name: (command, seconds, cases)
RUNS = {
    "stdin back": (CAT, 10, [case(stdin=s) for s in (b"", b"hi\n", bytes(range(256)) * 20, b"x" * 3_000_000)]),
    "arguments": (ARGS, 10, [case(a) for a in ([], [""], ["a b", "'", '"', "\n", "é", "\U0001f600"], ["--relay", "x"], ["\udcff\udc80", "ok"])]),
    "files": (MESS, 10, [case(), case(files={"a/b.txt": b"1", "same": b"same", "change": b"x", "./d//e.txt": b"2", "é ü": b""})]),
    "exit codes": ([*PY, "import sys; sys.exit(int(sys.argv[1]))"], 10, [case([str(n)]) for n in (0, 1, 2, 127, 255)]),
    "signals": (["/bin/sh", "-c"], 10, [case([f"kill -{n} $$"]) for n in (2, 9, 13, 15)]),
    "signal, odd argument": (["/bin/sh", "-c"], 10, [case(["kill -9 $$", "\udcff"]), case(["exit 7", "\udcff"])]),
    "stderr": (["/bin/sh", "-c"], 10, [case(["echo out; echo err >&2; echo out2; exit 3"])]),
    "much stderr": ([*PY, "import sys; sys.stderr.write('e' * 3000000)"], 10, [case()]),
    "stdin never read": (["/bin/sh", "-c"], 10, [case(["echo done"], b"x" * 2_000_000), case(["exec 0<&-; sleep 0.3; echo x"], b"x" * 2_000_000)]),
    "time limit": (["/bin/sh", "-c"], 0.5, [case([s]) for s in ("sleep 9", "echo before; sleep 9", "sleep 9 & exit 3", "trap '' TERM INT; sleep 9; sleep 9")]),
    "child left behind": (["/bin/sh", "-c"], 10, [case(["sleep 7 >/dev/null 2>&1 & echo started"])]),
    "endless output": (["/bin/sh", "-c"], 10, [case(["yes"]), case(["yes >&2"])]),
    "big file": ([*PY, "open('big', 'wb').write(b'x' * (4 * 1024 * 1024 + 5))"], 10, [case()]),
    "session": ([*PY, "import os; print(os.getsid(0) == os.getpid(), os.getpgid(0) == os.getpid()); import signal; print(signal.getsignal(13), signal.getsignal(15), signal.getsignal(2), signal.pthread_sigmask(0, []))"], 10, [case()]),
    "other ids": (CAT, 10, [case(id=i) for i in (5, None, "é\n", [1, {"a": 2.5}])]),
    "many": (CAT, 10, [case(stdin=str(i).encode(), id=str(i)) for i in range(60)]),
    "slow first": (["/bin/sh", "-c"], 10, [case(["sleep 0.6; echo 1"]), case(["echo 2"]), case(["echo 3"])]),
    "no such program": (["/no/such program"], 10, [case()]),
    "not on the path": (["no-such-program-at-all"], 10, [case()]),
    "not executable": (["/etc/hosts"], 10, [case()]),
    "no such program, odd argument": (["/no/such"], 10, [case(["\udcff"])]),
    "unsafe paths": (CAT, 10, [case(files={"../x": b""}, id="7")]),
    "absolute path": (CAT, 10, [case(files={"/tmp/x": b""})]),
    "empty path": (CAT, 10, [case(files={"": b""})]),
    "folder as a file": (CAT, 10, [case(files={".": b""})]),
    "file as a folder": (CAT, 10, [case(files={"a": b"", "a/b": b""})]),
    "rights of files": ([sys.executable, "-c", "import os\nfor r, d, f in sorted(os.walk('.')):\n  for n in ['.', *sorted(f)]: print(r, n, oct(os.stat(os.path.join(r, n)).st_mode))"],
                        10, [case(files={"a": b"1", "d/e/b": b"2"})]),
    "good, then bad": (CAT, 10, [case(stdin=b"1"), case(files={"..": b""}), case(stdin=b"3")]),
}


def feed(argv, cmd, timeout, cases, jobs, **more):
    lines = [{"cmd": cmd, "timeout": timeout, "jobs": jobs, **more}, *cases]
    p = subprocess.run(argv, input="".join(json.dumps(x) + "\n" for x in lines).encode(), capture_output=True, timeout=120)
    answers = [json.loads(x) for x in p.stdout.splitlines()]
    for a in answers:  # the folder has a random name; output that was cut is not the same twice
        if a["truncated"]:
            a["code"] = "cut"
    return {"exit": p.returncode, "answers": answers, "message": readable(p.stderr.decode())}


def readable(s):
    """Without the random folder, and without the b that Python puts before the name of a program."""
    s = re.sub(r"(\[Errno \d+\] [^:]*: )b'", r"\1'", s)
    at = s.find("/bloodify-")
    return s if at < 0 else s[:s.rfind("'", 0, at)] + " FOLDER" + s[s.find("'", at):]


def processes(text):
    if os.path.isdir("/proc"):
        lines = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    lines.append(f.read().replace(b"\0", b" ").decode("utf-8", "replace"))
            except OSError:
                pass
    else:
        lines = subprocess.run(["ps", "-axo", "command"], capture_output=True).stdout.decode("utf-8", "replace").splitlines()
    return sum(text in line and "worker" not in line for line in lines)


def stopped(argv, number, odd):
    """What is left when the worker is told to stop while programs run."""
    folder = os.path.join("/tmp", f"bloodify-check-{os.getpid()}")
    os.mkdir(folder)
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "TMPDIR": folder})
    line = {"cmd": ["/bin/sh", "-c"], "timeout": 60, "jobs": 2}
    p.stdin.write("".join(json.dumps(x) + "\n" for x in (line, *[case(["sleep 4321 & sleep 4321", *odd])] * 3)).encode())
    p.stdin.flush()
    until = time.monotonic() + 10
    while processes("sleep 4321") < 4 and time.monotonic() < until:
        time.sleep(0.05)
    running = processes("sleep 4321") >= 4
    p.send_signal(number)
    code = p.wait(10)
    time.sleep(0.2)
    left = processes("sleep 4321"), len(os.listdir(folder))  # another run at the same time would be counted too
    subprocess.run(["rm", "-rf", folder])
    # The port has a code of its own, see TOLD_TO_STOP in side.blood.
    return {"ran": running, "stopped": code == (128 + number if argv == SIDES["python"] else 3), "left": left}


good = total = 0


def compare(name, python, port):
    global good, total
    total += 1
    good += python == port
    if python != port:
        print(f"DIFFERS: {name}")
        for side, x in ("python", python), ("port", port):
            print(f"  {side}: {json.dumps(x)[:700]}")


for name, (cmd, timeout, cases) in RUNS.items():
    for jobs in (1, 4):
        compare(f"{name}, {jobs} at once", *(feed(argv, cmd, timeout, cases, jobs) for argv in SIDES.values()))
signal.signal(signal.SIGINT, signal.SIG_IGN)  # as a shell does for background jobs
compare("signals, SIGINT ignored", *(feed(argv, *RUNS["signals"], 1) for argv in SIDES.values()))
signal.signal(signal.SIGINT, signal.SIG_DFL)
for number in (signal.SIGTERM, signal.SIGINT):
    for odd in ([], ["\udcff"]):
        compare(f"stopped by {number.name} {odd}", *(stopped(argv, number, odd) for argv in SIDES.values()))


def times(argv):
    """The answer with the time in it, and whether it is right for a program that sleeps for 0.3 seconds."""
    got = feed(argv, ["/bin/sh", "-c", "sleep 0.3"], 10, [case()] * 3, 1, time=True)
    spent = [a.pop("seconds", 0) for a in got["answers"]]
    print("sleep 0.3 took", *spent)
    return got, [0.3 <= s < 0.5 and round(s, 6) == s for s in spent]


compare("time", *map(times, SIDES.values()))
compare("time: false", *(feed(argv, CAT, 10, [case()], 1, time=False) for argv in SIDES.values()))
compare("no input", *(subprocess.run(argv, input=b"", capture_output=True).returncode for argv in SIDES.values()))
print(f"worker: {good} of {total} runs match")
sys.exit(good != total)
