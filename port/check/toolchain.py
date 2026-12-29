"""Compares `setup`, `blood` and compiled ports in both programs: python3 toolchain.py PORT_BINARY DRIVER_BINARY [--docker]

Docker and curl are replaced by small scripts that fail in different ways. With --docker the real ones are used too: both
programs set up a cache of their own from the archive in the user's cache, build a program and check it.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_toolchain as t  # noqa: E402
from times import untimed  # noqa: E402
from bloodify import loader, toolchain  # noqa: E402

PORT, DRIVER = [os.path.abspath(p) for p in sys.argv[1:3]]
PYTHON = os.path.join(ROOT, "bin", "bloodify")
good = total = 0


def same(name, a, b):
    global good, total
    total += 1
    good += a == b
    if a != b:
        print("DIFFERS: %s\n  python: %r\n  port:   %r" % (name, a, b))


def tree(folder):
    found = []
    for root, folders, files in os.walk(folder):
        found += [(os.path.relpath(os.path.join(root, n), folder), os.stat(os.path.join(root, n)).st_mode & 0o777) for n in folders + files]
    return sorted(found)


def loaders(top):
    elf, listing = t.make_loader()
    cases = {"good": (elf, listing), "one check": t.make_loader(checks=1), "je": t.make_loader(jump=b"\x0f\x84", name="je"),
             "other bytes": (elf.replace(b"\x0f\x85", b"\x0f\x86"), listing), "no message": (elf.replace(b"ISA", b"XXX"), listing),
             "no listing": (elf, ""), "zeros": (b"\0" * 100, listing), "empty": (b"", ""), "cut": (elf[:0x110], listing),
             "far segment": (elf[:72] + b"\0\1" + elf[74:], listing)}
    if "--docker" in sys.argv:
        state = toolchain._ready()
        read = lambda *c: subprocess.run(["docker", "run", "--rm", state["image"], *c], stdout=subprocess.PIPE, check=True).stdout
        path = "/lib64/ld-linux-x86-64.so.2"
        cases["the real loader"] = read("cat", path), read("objdump", "-d", path).decode()
    for name, (elf, listing) in cases.items():
        try:
            want = 0, loader.patch(elf, listing)
        except loader.LoaderError as error:
            want = 1, str(error)
        except Exception as error:
            want = 1, type(error).__name__  # a crash of the original; the port must refuse the file as well
        a, b, out = [os.path.join(top, n) for n in ("elf", "listing", "patched")]
        with open(a, "wb") as f:
            f.write(elf)
        with open(b, "w") as f:
            f.write(listing)
        p = subprocess.run([DRIVER, "loader", a, b, out], capture_output=True)
        got = p.returncode, open(out, "rb").read() if p.returncode == 0 else p.stderr.decode().strip()
        if want[1] in ("error", "IndexError"):
            print("the original crashes on loader %r (%s); the port says: %s" % (name, want[1], got[1]))
            got = got[0], want[1]
        same("loader: " + name, want, got)


def archives(top):
    path = os.path.join(top, "x.tar.gz")
    names = {"up": ("../evil",), "root": ("/evil",), "up inside": ("a/../../evil",), "symlink": ("link", tarfile.SYMTYPE, "/etc"),
             "hard link": ("link", tarfile.LNKTYPE, "blood"), "good": ("std-store/a",), "dots": ("a..b/c",), "blanks": (" a b/c",),
             "pipe": ("p", tarfile.FIFOTYPE)}
    for name, args in [*names.items(), ("cut", None), ("no archive", None), ("empty", None)]:
        t.make_tar(path, *(args or ("std-store/a",)))
        data = open(path, "rb").read()
        if name in ("cut", "no archive"):
            with open(path, "wb") as f:
                f.write(data[:len(data) // 2] if name == "cut" else b"hello")
        elif name == "empty":
            open(path, "w").close()
        seen = []
        for who in ("python", "port"):
            folder = os.path.join(top, "blood")
            os.makedirs(os.path.join(folder, ".unpack-old", "x"))
            if who == "python":
                try:
                    toolchain._extract(path, os.path.join(folder, "v"))
                    result = 0, ""
                except toolchain.ToolchainError as error:
                    result = 1, str(error)
            else:
                p = subprocess.run([DRIVER, "extract", path, os.path.join(folder, "v")], capture_output=True)
                result = p.returncode, p.stderr.decode().strip()
            seen.append((result, tree(folder)))
            shutil.rmtree(folder)
        # Python and tar have other words for why an archive cannot be read.
        same("archive: " + name, *[((r[0], re.sub(r"(Cannot unpack [^:]*): .*", r"\1", r[1], flags=re.S)), files) for r, files in seen])


def command(program, cache, args, folder, path=None, more=None):
    env = {**os.environ, "BLOODIFY_CACHE": cache, "COLUMNS": "80", "NO_COLOR": "1", **(more or {})}
    if path:
        env["PATH"] = path
    p = subprocess.run([*program, *args], cwd=folder, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=280)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def failures(top):
    """Whole commands with a docker and a curl that fail."""
    archive = "blood-%s-linux-x86_64.tar.gz" % toolchain.VERSION
    ok = 'case "$*" in version*) echo amd64;; *) exit 1;; esac'
    state = json.dumps({"mode": "docker", "blood": "/", "arch": "amd64", "image": "sha256:0", "user": None, "loader": None})
    cases = {
        "no docker": (None, None, {}), "docker is off": ("echo 'Cannot connect' >&2; exit 1", None, {}),
        "docker is silent": ("exec sleep 60", None, {}), "another arch": ("echo s390x", None, {}),
        "no curl": (ok, None, {}), "curl fails": (ok, "echo 'curl: (6) no host' >&2; exit 6", {}),
        "bad download": (ok, 'while [ "$1" != -o ]; do shift; done; echo bad > "$2"', {}),
        "bad archive in the cache": (ok, None, {archive: "x"}), "bad rest of a download": (ok, "exit 33", {archive + ".part": "x"}),
        "the image is gone": (ok, None, {"setup-%s.json" % toolchain.VERSION: state}),
        "damaged state": (ok, None, {"setup-%s.json" % toolchain.VERSION: "{"}),
        "empty state": (ok, None, {"setup-%s.json" % toolchain.VERSION: "null"}),
        "blood is gone": (ok, None, {"setup-%s.json" % toolchain.VERSION: state.replace('"/"', '"/no/such"')}),
    }
    shows = 'case "$1" in version) echo amd64;; image) ;; *) printf "<%s> " "$@"; echo;; esac'  # the arguments of `docker run`
    for name, more in ("an image without git", {}), ("an image with git", {"git": True}):
        cases[name] = shows, None, {"setup-%s.json" % toolchain.VERSION: json.dumps({**json.loads(state), **more})}
    verbs = [["pkg", verb, "x"] for verb in ("add", "fetch", "lock", "update")]
    verbs += [["build"], ["run", "pkg", "add"], ["pkg"], ["pkg", "why", "add"], ["add"], ["pkg", "Add"]]
    for name, (docker, curl, files) in cases.items():
        for args in [["blood", *v] for v in verbs] if docker == shows else (["setup"], ["blood", "--", "--version"], ["blood"]):
            seen = []
            for program in ([sys.executable, PYTHON], [PORT]):
                bin, cache, folder = [os.path.join(top, n) for n in ("bin", "cache", "folder")]
                for x in (bin, cache, folder):
                    os.mkdir(x)
                for tool, text in (("docker", docker), ("curl", curl)):
                    if text:
                        with open(os.path.join(bin, tool), "w") as f:
                            f.write("#!/bin/sh\n%s\n" % text)
                        os.chmod(os.path.join(bin, tool), 0o755)
                for tool in ("sh", "sleep", "uname", "sw_vers", "xcode-select", "getconf", "tar", "sysctl", "id"):
                    if shutil.which(tool):
                        os.symlink(shutil.which(tool), os.path.join(bin, tool))
                for n, text in files.items():
                    with open(os.path.join(cache, n), "w") as f:
                        f.write(text)
                seen.append((command(program, cache, args, folder, bin), tree(cache)))
                for x in (bin, cache, folder):
                    shutil.rmtree(x)
            (code, out, *rest), left = seen[1]
            # Only the port gives this container a name, to remove it after a signal.
            seen[1] = (code, re.sub(r"<--name> <bloodify-[0-9a-f]{32}> ", "", out), *rest), left
            same("%s: %s" % (name, " ".join(args)), *seen)


def real(top):
    """Setup from the archive in the user's cache, a build, a check of the result, and the same with a wrong program."""
    archive = "blood-%s-linux-x86_64.tar.gz" % toolchain.VERSION
    seen = []
    for program in ([sys.executable, PYTHON], [PORT]):
        cache, folder = os.path.join(top, "cache"), os.path.join(top, "a, b")
        os.mkdir(cache)
        os.mkdir(folder)
        os.link(os.path.join(toolchain._cache(), archive), os.path.join(cache, archive))
        results = [command(program, cache, ["setup"], folder), command(program, cache, ["setup"], folder)]
        with open(os.path.join(cache, "setup-%s.json" % toolchain.VERSION)) as f:
            results.append(f.read())
        results.append([x for x in tree(cache) if x[0].count("/") < 3])
        for n, text in {
                "package.blood": 'Package {\n    name: "hi"\n    version: "0.1.0"\n    entry: "hi.main"\n}\n',
                "main.blood": 'namespace hi\n\npub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n'
                              '    std.sys.Stdio.write_out("hello\\n")?\n}\n',
                "app.py": "import sys\nprint('hello' if len(sys.argv) < 2 else 'hello you')\n"}.items():
            with open(os.path.join(folder, n), "w") as f:
                f.write(text)
        for args in (["blood", "build", "-o", "hi.bin"], ["blood", "no-such-verb"], ["blood", "--", "--version"],
                     ["record", "--original", "python3 app.py", "--case", ""], ["check", "--port", "hi.bin", "--seconds", "0", "--seed", "1"],
                     ["record", "--case", "me"], ["check", "--port", "hi.bin", "--seconds", "0", "--seed", "1"], ["report"]):
            code, out, err = command(program, cache, args, folder)
            results.append((args, code, re.sub(r"[\d.]+ s\b|[\d.]+ ?ms\b", "N s", untimed(out)), re.sub(r"[\d.]+ ?m?s\b", "N s", err)))
        codes = [r[1] for r in results if len(r) == 4]
        if [bool(x) for x in codes] != [False, True, False, False, False, False, True, True]:
            print("not the expected exit codes, so this compares only refusals: %r" % codes)
            same("real: exit codes of %s" % program[-1], 0, 1)
        results.append(os.stat(os.path.join(folder, "hi.bin")).st_uid == os.getuid())
        seen.append(results)
        shutil.rmtree(cache)
        shutil.rmtree(folder)
    for a, b in zip(*seen):
        same("real: %r" % (a[0],) if isinstance(a, tuple) else "real", a, b)


# Under the home folder, because Docker Desktop does not share every temporary folder.
with tempfile.TemporaryDirectory(dir=toolchain._cache() if "--docker" in sys.argv else None, prefix="check-") as top:
    top = os.path.realpath(top)
    loaders(top)
    archives(top)
    failures(top)
    if "--docker" in sys.argv:
        real(top)
print("toolchain: %d of %d match" % (good, total))
sys.exit(good != total)
