"""Stops both programs while they work and compares what they say and leave behind: python3 stop.py PORT_BINARY [COMPILED_PORT]

With COMPILED_PORT, a Blood program in a folder that Docker can see, the check of it is stopped as well.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAMS = {"python": [sys.executable, os.path.join(ROOT, "bin", "bloodify")], "port": [os.path.abspath(sys.argv[1])]}
MARK = "stop-check-%d" % os.getpid()


def lines(*argv):
    return subprocess.run(argv, stdout=subprocess.PIPE).stdout.decode("utf-8", "replace").splitlines()


def processes():
    return sorted(re.sub(r"^\s*\d+\s+", "", x) for x in lines("ps", "-axo", "pid,command") if MARK in x)


def run(program, how, where, port):
    folder = tempfile.mkdtemp(prefix=MARK + "-", dir=where)
    temporary = os.path.join(folder, "tmp")
    os.mkdir(temporary)
    env = {**os.environ, "TMPDIR": temporary}
    containers = set(lines("docker", "ps", "-q")) if port else set()
    try:
        for name, seconds in (("app.py", 0), ("slow.py", 60)):
            with open(os.path.join(folder, name), "w") as f:
                f.write("#!%s\nimport subprocess, sys, time\nif len(sys.argv) > 1: subprocess.run(['sleep', '%d', ])\nprint('x')\n" % (sys.executable, seconds))
            os.chmod(os.path.join(folder, name), 0o755)
        say = lambda *a: subprocess.run([*program, *a], cwd=folder, env=env, capture_output=True)
        if how[0] == "record":
            args = ["record", "--original", "%s %s/slow.py" % (sys.executable, folder), "--case", "b"]
        else:
            say("record", "--original", "%s %s/app.py" % (sys.executable, folder), "--case", "a")
            args = ["check", "--port", port or "slow.py", "--seconds", "100", "--seed", "1"]
        p = subprocess.Popen([*program, *args], cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        time.sleep(5 if port else 3)
        running = p.poll() is None
        (os.killpg if how[2] else os.kill)(p.pid, how[1])
        started = time.monotonic()
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            return "did not stop within 30 s"
        quick = time.monotonic() - started < 8
        time.sleep(1.5)
        left = [re.sub(re.escape(folder), "F", x) for x in processes()]
        extra = set(lines("docker", "ps", "-q")) - containers if port else set()
        return {"was running": running, "exit": p.returncode, "out": out.decode(), "err": err.decode().replace(folder, "F"),
                "quick": quick, "left running": left, "containers": len(extra), "temporary": sorted(os.listdir(temporary))}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


signal.signal(signal.SIGINT, signal.default_int_handler)  # a script in the background starts with SIGINT ignored
good = total = 0
kinds = [(c, s, g, None) for c in ("record", "check") for s, g in ((signal.SIGINT, True), (signal.SIGTERM, False))]
if len(sys.argv) > 2:
    kinds += [("check", s, g, os.path.abspath(sys.argv[2])) for s, g in ((signal.SIGINT, True), (signal.SIGTERM, False))]
for kind in kinds:
    a, b = [run(p, kind, os.path.dirname(kind[3]) if kind[3] else None, kind[3]) for p in PROGRAMS.values()]
    total += 1
    good += a == b
    print("%s: %s, %s%s\n  python: %s\n  port:   %s" % ("same" if a == b else "DIFFERS", kind[0], kind[1].name, ", in Docker" if kind[3] else "", a, b))
print("stop: %d of %d match" % (good, total))
