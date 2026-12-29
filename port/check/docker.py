"""Bloodify in Docker with real downloads: python3 docker.py PORT_BINARY DRIVER

Needs Docker and the network, and a DRIVER from `sh port/build.sh test`. On a Mac the Linux build must be beside PORT_BINARY.
It uses a cache folder of its own, so it downloads Blood and builds the image as on a new computer, and it runs the
programs with a PATH without clang, because Blood would run without Docker where it finds one.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PORT, DRIVER = [os.path.abspath(p) for p in sys.argv[1:3]]
FILES = {
    "package.blood": 'Package {\n    name: "rows"\n    version: "0.1.0"\n    entry: "rows.main"\n}\n',
    "main.blood": """namespace rows

pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {
    let data = std.sys.Stdio.read_all_bytes(1 << 20)?
    let n = csv.count_rows(data.view_of(), csv.Options.rfc4180()) ?? 0
    std.sys.Stdio.write_out("$n\\n")?
}
""",
    "rows.py": "import csv, sys\nprint(sum(1 for _ in csv.reader(sys.stdin)))\n",
    "one.csv": "name,qty\nrice,3\n",
    "two.csv": 'name,note\nrice,"two\nlines"\ntea,"a ""b"""\n',
}
SLOW = {
    "package.blood": 'Package {\n    name: "slow"\n    version: "0.1.0"\n    entry: "slow.main"\n}\n',
    "main.blood": "namespace slow\n\npub fn main() needs { std.sys.Clock } { std.time.sleep(std.time.seconds(60)) }\n",
}
good = total = 0


def ok(name, fine, detail=""):
    global good, total
    total += 1
    good += bool(fine)
    print("%s: %s%s" % ("ok" if fine else "FAIL", name, "" if fine else "\n" + str(detail)[-3000:]), flush=True)
    return fine


def without_clang(folder):
    """Fills the folder with links to all programs in PATH, except those that let Blood run without Docker."""
    os.mkdir(folder)
    for place in os.environ["PATH"].split(os.pathsep):
        for name in os.listdir(place) if os.path.isdir(place) and os.access(place, os.R_OK) else ():
            link = os.path.join(folder, name)
            if not name.startswith("clang") and name != "xcode-select" and not os.path.lexists(link):
                os.symlink(os.path.join(os.path.abspath(place), name), link)
    return folder


def run(*argv, **more):
    start = time.monotonic()
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ENV, **more)
    print("   %s: exit %d, %.0f s" % (" ".join(map(os.path.basename, argv))[:100], p.returncode, time.monotonic() - start), flush=True)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def docker(*argv):
    return set(subprocess.run(["docker", *argv], stdout=subprocess.PIPE, check=True).stdout.decode().split())


def write(folder, files):
    os.mkdir(folder)
    for name, text in files.items():
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)


def images():
    return docker("image", "ls", "--format", "{{.Repository}}:{{.Tag}}", "bloodify-blood")


def containers():
    return docker("ps", "-aq")


def checks(top):
    cache, folder = os.path.join(top, "cache"), os.path.join(top, "rows")
    code, out = run(PORT, "setup")
    if not ok("a first setup downloads Blood and builds the image", code == 0 and "Building the container image" in out
              and "runs in Docker" in out, out):
        return
    with open(os.path.join(cache, "setup-0.0.25.json")) as f:
        state = json.load(f)
    ok("the setup is for Docker, with git in the image", state["mode"] == "docker" and state["git"] is True, state)
    code, out = run(PORT, "setup")
    ok("a second setup has nothing to build", code == 0 and "Building" not in out, out)

    write(folder, FILES)
    code, out = run(PORT, "blood", "--", "build", "-o", "rows.bin", cwd=folder)
    ok("no build without the package", code != 0 and not os.path.exists(os.path.join(folder, "rows.bin")), out)
    code, out = run(PORT, "blood", "--", "pkg", "add", "csv", cwd=folder)
    with open(os.path.join(folder, "package.blood")) as f:
        manifest = f.read()
    ok("pkg add downloads csv", code == 0 and "csv" in manifest and os.path.exists(os.path.join(folder, "package.lock"))
       and os.listdir(os.path.join(cache, "packages")), out + manifest)
    code, out = run(PORT, "blood", "--", "build", "-o", "rows.bin", cwd=folder)
    if not ok("a build with the package, without a network", code == 0 and os.path.exists(os.path.join(folder, "rows.bin")), out):
        return

    for name in ("one.csv", "two.csv"):
        code, out = run(PORT, "record", "--original", "python3 rows.py", "--stdin", name, cwd=folder)
        ok("record " + name, code == 0, out)
    code, out = run(PORT, "check", "--port", "rows.bin", "--seconds", "0", "--seed", "1", cwd=folder)
    ok("the compiled port gives the same answers", code == 0 and "2 of 2 match" in out, out)
    with open(os.path.join(folder, ".bloodify", "last-check.json")) as f:
        speed = json.load(f).get("speed") or {}
    ok("its time per run was measured in Docker", speed.get("docker") is True and len(speed["port"]) >= 5 and min(speed["port"]) > 0, speed)
    code, out = run(PORT, "report", cwd=folder)
    ok("the report does not compare the two times", code == 0 and "in a Linux container on it" in out and "cannot be compared" in out
       and "The port was" not in out, out)
    print(*re.findall("^- (?:Time|The original ran|Size).*", out, re.M), sep="\n")

    slow = os.path.join(top, "slow")
    write(slow, SLOW)
    code, out = run(PORT, "blood", "--", "build", "-o", "slow.bin", cwd=slow)
    ok("build a slow port", code == 0, out)
    code, out = run(sys.executable, os.path.join(HERE, "stop.py"), PORT, os.path.join(slow, "slow.bin"))
    ok("stopping leaves nothing behind, as in Python", code == 0 and out.count(", in Docker") == 2, out)
    code, out = run(sys.executable, os.path.join(HERE, "toolchain.py"), PORT, DRIVER, "--docker")
    ok("toolchain.py with the real Docker", code == 0, out)


# In the home folder, because Docker Desktop does not share every temporary folder.
top = os.path.realpath(tempfile.mkdtemp(prefix=".bloodify-docker-", dir=os.path.expanduser("~")))
ENV = {**os.environ, "BLOODIFY_CACHE": os.path.join(top, "cache"), "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1",
       # The same image under a longer name: Bloodify then builds one more, also where it has built one before.
       "BLOODIFY_BASE_IMAGE": "docker.io/library/debian:trixie-slim"}
old_images, old_containers = images(), containers()
try:
    ENV["PATH"] = without_clang(os.path.join(top, "bin"))
    checks(top)
    left = containers() - old_containers
    ok("no container is left", not left, left)
finally:
    for tag in images() - old_images:
        subprocess.run(["docker", "image", "rm", tag], stdout=subprocess.DEVNULL)
    shutil.rmtree(top, ignore_errors=True)
print("docker: %d of %d as wanted" % (good, total))
sys.exit(good != total)
