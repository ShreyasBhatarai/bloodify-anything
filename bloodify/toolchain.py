"""Install the Blood compiler and run it, natively or in Docker."""
import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from . import loader

VERSION = "0.0.25"
SHA256 = {
    "0.0.25": {
        "linux-x86_64": "0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84",
        "linux-arm64": "68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249",
        "macos-arm64": "d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566",
    },
    "0.0.19": {
        "linux-x86_64": "1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8",
        "linux-arm64": "248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90",
        "macos-arm64": "7cbb55dae59d7224e2d1fb1c6a204a4d360105c258f7a8a0e463637ced922128",
    },
}
URL = "https://github.com/anomalyco/blood/releases/download/v{0}/{1}"
HERE = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS = ("add", "fetch", "lock", "update")  # the `blood pkg` commands that get a network in Docker
MEMORY = "1500m"
DOCKER_WAIT = 15  # seconds before a silent Docker counts as not answering


class ToolchainError(Exception):
    pass


def _cache():
    return os.path.abspath(os.path.expanduser(os.environ.get("BLOODIFY_CACHE") or "~/.cache/bloodify"))


def _base():
    return os.environ.get("BLOODIFY_BASE_IMAGE") or "debian:trixie-slim"


def _state_path():
    return os.path.join(_cache(), "setup-%s.json" % VERSION)


def _output(argv):
    """Standard output of a command, or "" if it is missing or fails."""
    try:
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=30).stdout.decode(errors="replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


# --- choosing where Blood runs

def _numbers(text):
    match = re.search(r"(\d+)(?:\.(\d+))?", text or "")
    return (int(match.group(1)), int(match.group(2) or 0)) if match else (0, 0)


def native_platform(system, machine, macos="", glibc="", clang=""):
    """The Blood build that runs directly on such a host, or None."""
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}.get(machine.lower())
    if system == "Darwin" and arch == "arm64" and _numbers(macos) >= (15, 0) and clang:
        return "macos-arm64"
    if system == "Linux" and arch and _numbers(glibc) >= (2, 27) and _numbers(clang) >= (16, 0):
        return "linux-" + arch
    return None


def _host_platform():
    system = platform.system()
    if system == "Darwin":  # running `clang` without the tools opens an install window
        clang = _output(["xcode-select", "-p"])
    else:
        clang = _output(["clang", "--version"])
        clang = clang[clang.find("version"):] if "version" in clang else ""
    libc, version = platform.libc_ver() if system == "Linux" else ("", "")
    return native_platform(system, platform.machine(), platform.mac_ver()[0],
                           version if libc == "glibc" else "", clang)


def _host_has_avx2():
    if platform.system() == "Darwin":
        return "AVX2" in _output(["sysctl", "-n", "machdep.cpu.leaf7_features"]).split()
    try:
        with open("/proc/cpuinfo") as f:
            return "avx2" in f.read().split()
    except OSError:
        return False


# --- installing a release

def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _archive(name, expected):
    """Path of the verified release archive, downloaded if the cache does not have it."""
    path = os.path.join(_cache(), name)
    if os.path.exists(path):
        if _sha256(path) == expected:
            return path
        raise ToolchainError("%s does not match its pinned SHA-256. Delete it and run setup again." % path)
    part = path + ".part"
    if not (os.path.exists(part) and _sha256(part) == expected):
        url = URL.format(VERSION, name)
        print("Downloading %s" % url, file=sys.stderr)
        try:
            code = subprocess.call(["curl", "-fL", "--proto", "=https", "--proto-redir", "=https",
                                    "--retry", "5", "-C", "-", "-o", part, url])
        except OSError:
            raise ToolchainError("curl is needed to download Blood. Install it, or save %s as %s." % (url, path))
        if code:
            raise ToolchainError("Downloading %s failed (curl exit code %d). Run setup again to continue it, "
                                 "or save the file as %s." % (url, code, path))
        if _sha256(part) != expected:
            os.remove(part)
            raise ToolchainError("%s does not match its pinned SHA-256, so it was deleted." % url)
    os.replace(part, path)
    return path


def _extract(archive, target):
    """Unpack into `target` in one step: it exists only once it is complete."""
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".unpack-", dir=parent)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            for member in members:
                if not (member.isreg() or member.isdir()) or member.name.startswith("/") \
                        or ".." in member.name.split("/"):
                    raise ToolchainError("%s holds an unsafe entry: %r" % (archive, member.name))
            safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
            tar.extractall(work, members, **safe)
        os.chmod(work, 0o755)
        os.rename(work, target)
    except (tarfile.TarError, EOFError) as error:
        raise ToolchainError("Cannot unpack %s: %s" % (archive, error))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _install(build):
    """Folder of the unpacked release for one platform."""
    target = os.path.join(_cache(), "blood", "%s-%s" % (VERSION, build))
    if not os.path.isdir(target):
        name = "blood-%s-%s.tar.gz" % (VERSION, build)
        _extract(_archive(name, SHA256[VERSION][build]), target)
    return target


# --- Docker

def _docker(*args, **options):
    options.setdefault("stdout", subprocess.PIPE)
    options.setdefault("stderr", subprocess.PIPE)
    try:
        return subprocess.run(("docker",) + args, **options)
    except OSError:
        raise ToolchainError("Blood does not run directly on this computer, and Docker is not installed. "
                             "Install Docker, or use macOS 15+ on Apple Silicon with the Xcode Command Line "
                             "Tools, or Linux with glibc 2.27+ and Clang 16+.")
    except subprocess.TimeoutExpired:
        raise ToolchainError("Docker is installed but did not answer within %d seconds. "
                             "Check that it is running, then try again." % DOCKER_WAIT)


def _quick(*args):
    return _docker(*args, timeout=DOCKER_WAIT, stdin=subprocess.DEVNULL)


def _text(data):
    return data.decode(errors="replace").strip()


def _container_arch():
    result = _quick("version", "--format", "{{.Server.Arch}}")
    if result.returncode:
        raise ToolchainError("Docker is installed but not answering: " + _text(result.stderr))
    arch = _text(result.stdout)
    if arch not in ("amd64", "arm64"):
        raise ToolchainError("Blood has no build for Docker containers on %s." % arch)
    return arch


def _build_image(arch):
    """Image id of the container image, built if it is missing."""
    with open(os.path.join(HERE, "Dockerfile"), "rb") as f:
        recipe = f.read()
    key = hashlib.sha256(recipe + _base().encode() + arch.encode()).hexdigest()[:12]
    tag = "bloodify-blood:" + key
    if _quick("image", "inspect", tag).returncode:
        print("Building the container image from %s" % _base(), file=sys.stderr)
        result = _docker("build", "--platform", "linux/" + arch, "--build-arg", "BASE=" + _base(),
                         "-t", tag, "-", input=recipe, stdout=sys.stderr, stderr=None)
        if result.returncode:
            raise ToolchainError("Building the container image failed; Docker's output is above.")
    return _text(_quick("image", "inspect", "--format", "{{.Id}}", tag).stdout)


def _mount(source, target, writable=False):
    fields = ["type=bind", "source=" + source, "target=" + target] + ([] if writable else ["readonly"])
    # Docker reads this as one CSV row.
    return ["--mount", ",".join('"%s"' % field.replace('"', '""') for field in fields)]


def _run_args(state, *options, network="none"):
    argv = ["run", "--rm", "-i", "--init", "--network", network, "--memory", MEMORY,
            "--platform", "linux/" + state["arch"], "-e", "HOME=/tmp",
            "-e", "PATH=/opt/blood:/usr/local/bin:/usr/bin:/bin"]
    argv += _mount(state["blood"], "/opt/blood")
    if state["user"]:
        argv += ["--user", state["user"]]
    if state["loader"]:
        argv += _mount(state["loader"], state["loader_target"])
    return argv + list(options) + [state["image"]]


def _in_container(state, *command):
    return _docker(*(_run_args(state) + list(command)), stdin=subprocess.DEVNULL)


def _container_user():
    """Files made in a container belong to the host user; Docker Desktop and rootless Docker do that alone."""
    if platform.system() != "Linux" or "rootless" in _text(_quick("info", "--format", "{{.SecurityOptions}}").stdout):
        return None
    return "%d:%d" % (os.getuid(), os.getgid())


def _patch_loader(state):
    """Point `state` at a loader without the CPU level check (see loader.py)."""
    def read(*command):
        result = _in_container(state, *command)
        if result.returncode:
            raise ToolchainError("Reading the container's loader failed: " + _text(result.stderr))
        return result.stdout

    target = _text(read("readlink", "-f", "/lib64/ld-linux-x86-64.so.2"))
    try:
        patched = loader.patch(read("cat", target), read("objdump", "-d", target).decode())
    except loader.LoaderError as error:
        raise ToolchainError("Docker hides this computer's AVX2 support from Blood, and the workaround does not "
                             "fit the image %s: %s." % (_base(), error))
    path = os.path.join(_cache(), "loader-%s.so" % hashlib.sha256(patched).hexdigest()[:12])
    _write(path, patched, 0o755)
    state.update(loader=path, loader_target=target)


# --- setup

def _write(path, data, mode=0o644):
    with open(path + ".new", "wb") as f:
        f.write(data)
    os.chmod(path + ".new", mode)
    os.replace(path + ".new", path)


@contextlib.contextmanager
def _lock():
    import fcntl  # not on Windows, which setup refuses first
    os.makedirs(_cache(), exist_ok=True)
    with open(os.path.join(_cache(), "lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _check_version(result, where):
    """Blood's version line; None if the CPU level check stopped it."""
    if result.returncode == 0:
        return _text(result.stdout)
    error = _text(result.stderr)
    if loader.MESSAGE in error:
        return None
    raise ToolchainError("Blood does not start %s: %s" % (where, error or "exit code %d" % result.returncode))


def setup():
    if platform.system() == "Windows":
        raise ToolchainError("Bloodify does not run on Windows itself. Run it inside WSL.")
    unsupported = ToolchainError("This computer's CPU is too old for Blood: it needs AVX2 "
                                 "(Intel Haswell, AMD Zen, or newer).")
    with _lock():
        build = _host_platform()
        if build:
            folder = _install(build)
            result = subprocess.run([os.path.join(folder, "blood"), "--version"], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            version = _check_version(result, "on this computer")
            if not version:
                raise unsupported
            _write(_state_path(), json.dumps({"mode": "native", "blood": folder}).encode())
            return "%s is ready and runs directly on this computer (%s)." % (version, folder)

        arch = _container_arch()
        folder = _install({"amd64": "linux-x86_64", "arm64": "linux-arm64"}[arch])
        state = {"mode": "docker", "blood": folder, "arch": arch, "image": _build_image(arch),
                 "user": _container_user(), "loader": None, "git": True}
        done = []
        version = _check_version(_in_container(state, "blood", "--version"), "in Docker")
        if not version:
            if not _host_has_avx2():
                raise unsupported
            _patch_loader(state)
            version = _check_version(_in_container(state, "blood", "--version"), "in Docker")
            if not version:
                raise ToolchainError("Blood still reports an unsupported CPU with the patched loader.")
            done.append("Docker hides this CPU's AVX2 support, so Bloodify's containers use a copy of their system "
                        "loader without the CPU level check (%s). Nothing else is changed." % state["loader"])
        _write(_state_path(), json.dumps(state).encode())
    done.insert(0, "%s is ready and runs in Docker (%s, image from %s)." % (version, folder, _base()))
    return "\n".join(done)


def _ready():
    try:
        with open(_state_path()) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = None
    needed = [path for path in (state["blood"], state.get("loader")) if path] if state else []
    if not state or not all(os.path.exists(path) for path in needed):
        raise ToolchainError("Blood %s is not set up. Run `bloodify setup`." % VERSION)
    if state["mode"] == "docker":
        _container_arch()  # says so if Docker is not answering
        if _quick("image", "inspect", state["image"]).returncode:
            raise ToolchainError("The container image is gone. Run `bloodify setup`.")
    return state


# --- running

def _project(cwd):
    """The folder to mount: the nearest one with `.bloodify`, else `cwd`."""
    folder = cwd
    while not os.path.isdir(os.path.join(folder, ".bloodify")):
        if os.path.dirname(folder) == folder:
            return cwd
        folder = os.path.dirname(folder)
    return folder


def blood(args, cwd):
    state = _ready()
    cwd = os.path.realpath(cwd)
    if state["mode"] == "native":
        return subprocess.call([os.path.join(state["blood"], "blood")] + list(args), cwd=cwd)
    downloads = len(args) > 1 and args[0] == "pkg" and args[1] in DOWNLOADS
    if downloads and not state.get("git"):
        raise ToolchainError("Downloading packages needs a newer container image. Run `bloodify setup`.")
    packages = os.path.join(_cache(), "packages")
    os.makedirs(packages, exist_ok=True)
    options = _mount(_project(cwd), _project(cwd), writable=True) + ["-w", cwd]
    options += _mount(packages, "/packages", writable=downloads) + ["-e", "BLOOD_PKG_CACHE=/packages"]
    if sys.stdin.isatty() and sys.stdout.isatty():
        options.append("-t")
    return subprocess.call(["docker"] + _run_args(state, *options, network="bridge" if downloads else "none") + ["blood"] + list(args))


def worker_argv(port_path):
    state = _ready()
    port = os.path.realpath(port_path)
    worker = os.path.join(HERE, "worker.py")
    if state["mode"] == "native":
        return [sys.executable, worker], port
    folder = os.path.dirname(port)
    options = _mount(worker, "/worker.py") + _mount(folder, folder)
    return ["docker"] + _run_args(state, *options) + ["python3", "/worker.py"], port
