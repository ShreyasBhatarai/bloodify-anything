"""Stops both programs while they work and compares what they say and leave behind: python3 stop.py PORT_BINARY [COMPILED_PORT]

With COMPILED_PORT, a Blood program in a folder that Docker can see, the check of it is stopped as well. It must run
for a minute, like the one that docker.py builds: a check of a quick port can end before it is stopped. "speed" stops a
check of a right port while it measures the time per run. "early" stops it while Docker creates
the container, with a stand-in for a slow docker (SLOW). The Python version leaves that one behind, so only the port must not.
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
# What was measured with Docker 1-4 s behind: `docker run` ends at once on a signal, and the container is created all the same.
SLOW = """#!/bin/sh
[ "$1" = run ] && [ "$2" = --name ] || exec %(docker)s "$@"
shift
(trap "" INT TERM; sleep 2; exec %(docker)s create "$@") < /dev/null > /dev/null 2>&1 &
trap "exit 130" INT
trap "exit 143" TERM
echo "$2" > "%(started)s"
while :; do sleep 0.1; done
"""


def lines(*argv):
    return subprocess.run(argv, stdout=subprocess.PIPE).stdout.decode("utf-8", "replace").splitlines()


def processes():
    return sorted(re.sub(r"^\s*\d+\s+", "", x) for x in lines("ps", "-axo", "pid,command") if MARK in x)


def run(program, how, where, port):
    folder = tempfile.mkdtemp(prefix=MARK + "-", dir=where)
    temporary = os.path.join(folder, "tmp")
    os.mkdir(temporary)
    env = {**os.environ, "TMPDIR": temporary}
    containers = set(lines("docker", "ps", "-aq")) if port else set()
    started = os.path.join(folder, "started")  # SLOW writes the name of the container there
    try:
        for name, seconds in (("app.py", 0), ("slow.py", 60)):
            with open(os.path.join(folder, name), "w") as f:
                f.write("#!%s\nimport subprocess, sys, time\nif len(sys.argv) > 1: subprocess.run(['sleep', '%d', ])\nprint('x')\n" % (sys.executable, seconds))
            os.chmod(os.path.join(folder, name), 0o755)
        log = os.path.join(folder, "runs")  # timed.py writes one x there for each run
        with open(os.path.join(folder, "timed.py"), "w") as f:
            f.write("#!%s\nimport time\nwith open(%r, 'a') as f: f.write('x')\ntime.sleep(0.5)\nprint('x')\n" % (sys.executable, log))
        os.chmod(os.path.join(folder, "timed.py"), 0o755)
        say = lambda *a: subprocess.run([*program, *a], cwd=folder, env=env, capture_output=True)
        if how[0] == "record":
            args = ["record", "--original", "%s %s/slow.py" % (sys.executable, folder), "--case", "b"]
        elif how[0] == "speed":
            say("record", "--original", "%s %s/timed.py" % (sys.executable, folder), "--case", "")
            os.remove(log)
            args = ["check", "--port", "timed.py", "--seconds", "0", "--seed", "1"]
        else:
            say("record", "--original", "%s %s/app.py" % (sys.executable, folder), "--case", "a")
            args = ["check", "--port", port or "slow.py", "--seconds", "100", "--seed", "1"]
        if how[0] == "early":
            with open(os.path.join(folder, "docker"), "w") as f:
                f.write(SLOW % {"docker": shutil.which("docker"), "started": started})
            os.chmod(os.path.join(folder, "docker"), 0o755)
            env["PATH"] = folder + ":" + env["PATH"]
        p = subprocess.Popen([*program, *args], cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        if how[0] == "speed":  # the comparison itself needs only one run of each program
            until = time.monotonic() + 30
            while time.monotonic() < until and p.poll() is None and not (os.path.exists(log) and os.path.getsize(log) >= 6):
                time.sleep(0.05)
        elif how[0] == "early":
            until = time.monotonic() + 60
            while time.monotonic() < until and p.poll() is None and not (os.path.exists(started) and os.path.getsize(started)):
                time.sleep(0.05)
        else:
            time.sleep(5 if port else 3)
        running = p.poll() is None
        if running:
            (os.killpg if how[2] else os.kill)(p.pid, how[1])
        told = time.monotonic()
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            return {"was running": running, "exit": "did not stop within 30 s"}
        quick = time.monotonic() - told < 8
        time.sleep(5 if how[0] == "early" else 1.5)
        left = [re.sub(re.escape(folder), "F", x) for x in processes()]
        extra = set(lines("docker", "ps", "-aq")) - containers if port else set()
        return {"was running": running, "exit": p.returncode, "out": out.decode(), "err": err.decode().replace(folder, "F"),
                "quick": quick, "left running": left, "containers": len(extra), "temporary": sorted(os.listdir(temporary))}
    finally:
        if os.path.exists(started):
            with open(started) as f:
                subprocess.run(["docker", "rm", "-f", f.read().strip()], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)


signal.signal(signal.SIGINT, signal.default_int_handler)  # a script in the background starts with SIGINT ignored
good = total = 0
kinds = [(c, s, g, None) for c in ("record", "check", "speed") for s, g in ((signal.SIGINT, True), (signal.SIGTERM, False))]
if len(sys.argv) > 2:
    kinds += [(c, s, g, os.path.abspath(sys.argv[2])) for c in ("check", "early") for s, g in ((signal.SIGINT, True), (signal.SIGTERM, False))]
for kind in kinds:
    a, b = [run(p, kind, os.path.dirname(kind[3]) if kind[3] else None, kind[3]) for p in PROGRAMS.values()]
    total += 1
    fine = a["was running"] and b["was running"]  # two programs that had ended already prove nothing
    # The Python leaves a temporary folder behind now and then; the port must not.
    fine = fine and (b["containers"] == 0 and b["exit"] == a["exit"] == 130 if kind[0] == "early" else {**a, "temporary": []} == b)
    good += fine
    print("%s: %s, %s%s\n  python: %s\n  port:   %s" % ("same" if fine else "DIFFERS or was not running", kind[0], kind[1].name, ", in Docker" if kind[3] else "", a, b))
print("stop: %d of %d match" % (good, total))
sys.exit(good != total)
