"""python3 tests/test_toolchain.py

Everything but the last test is offline and uses a temporary cache folder. The last one uses the
real cache (BLOODIFY_CACHE or the default) and is skipped if `bloodify setup` has not been run.
"""
import base64
import io
import json
import os
import struct
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bloodify import loader, toolchain

ERROR = toolchain.ToolchainError


def raises(kind, text, call, *args):
    try:
        call(*args)
    except kind as error:
        assert text in str(error), "%r not in %r" % (text, str(error))
    else:
        raise AssertionError("no %s" % kind.__name__)


def make_tar(path, name, kind=tarfile.REGTYPE, link=""):
    with tarfile.open(path, "w:gz") as tar:
        good = tarfile.TarInfo("blood")
        good.size, good.mode = 2, 0o755
        tar.addfile(good, io.BytesIO(b"ok"))
        entry = tarfile.TarInfo(name)
        entry.type, entry.linkname = kind, link
        tar.addfile(entry)


def test_platforms():
    choose = toolchain.native_platform
    assert choose("Darwin", "arm64", macos="15.0", clang="/Library/Developer") == "macos-arm64"
    assert choose("Darwin", "arm64", macos="26.1", clang="/Library/Developer") == "macos-arm64"
    assert choose("Darwin", "arm64", macos="14.7", clang="/Library/Developer") is None
    assert choose("Darwin", "arm64", macos="15.0") is None
    assert choose("Darwin", "x86_64", macos="15.0", clang="/Library/Developer") is None
    assert choose("Linux", "x86_64", glibc="2.27", clang="version 16.0.6") == "linux-x86_64"
    assert choose("Linux", "aarch64", glibc="2.41", clang="version 19.1.7") == "linux-arm64"
    assert choose("Linux", "x86_64", glibc="2.41", clang="version 14.0.0") is None
    assert choose("Linux", "x86_64", glibc="2.9", clang="version 19.1.7") is None
    assert choose("Linux", "x86_64", glibc="", clang="version 19.1.7") is None  # musl
    assert choose("Linux", "riscv64", glibc="2.41", clang="version 19.1.7") is None
    assert set(toolchain.SHA256[toolchain.VERSION]) == {"linux-x86_64", "linux-arm64", "macos-arm64"}


def test_checksum(cache):
    path = os.path.join(cache, "blood-test.tar.gz")
    make_tar(path, "std-store/a")
    raises(ERROR, "SHA-256", toolchain._archive, "blood-test.tar.gz", "0" * 64)
    good = toolchain._sha256(path)
    assert toolchain._archive("blood-test.tar.gz", good) == path  # reused, no download
    os.rename(path, path + ".part")  # a finished download that was not yet renamed
    assert toolchain._archive("blood-test.tar.gz", good) == path


def test_bad_download_is_deleted(cache):
    def fake_curl(argv):
        with open(argv[argv.index("-o") + 1], "wb") as f:
            f.write(b"not the release")
        return 0
    real, toolchain.subprocess.call = toolchain.subprocess.call, fake_curl
    try:
        raises(ERROR, "deleted", toolchain._archive, "blood-bad.tar.gz", "0" * 64)
    finally:
        toolchain.subprocess.call = real
    assert not [name for name in os.listdir(cache) if name.startswith("blood-bad")]


def test_extract(cache):
    path, target = os.path.join(cache, "x.tar.gz"), os.path.join(cache, "blood", "v")
    for bad in [("../evil",), ("/evil",), ("a/../../evil",), ("link", tarfile.SYMTYPE, "/etc"),
                ("link", tarfile.LNKTYPE, "blood")]:
        make_tar(path, *bad)
        raises(ERROR, "unsafe", toolchain._extract, path, target)
        assert os.listdir(os.path.dirname(target)) == [], "left something behind"
    make_tar(path, "std-store/a")
    with open(path, "rb") as f:
        data = f.read()
    with open(path, "wb") as f:
        f.write(data[:len(data) // 2])
    raises(ERROR, "unpack", toolchain._extract, path, target)
    assert os.listdir(os.path.dirname(target)) == []
    make_tar(path, "std-store/a")
    toolchain._extract(path, target)
    assert os.access(os.path.join(target, "blood"), os.X_OK) and os.path.exists(target + "/std-store/a")


def test_mount():
    assert toolchain._mount("/a,b", "/c") == ["--mount", '"type=bind","source=/a,b","target=/c","readonly"']


def test_silent_docker(cache):
    """A Docker that never answers gives a message, not a hang."""
    fake = os.path.join(cache, "docker")
    with open(fake, "w") as f:
        f.write("#!/bin/sh\nexec sleep 60\n")
    os.chmod(fake, 0o755)
    path, wait = os.environ["PATH"], toolchain.DOCKER_WAIT
    os.environ["PATH"], toolchain.DOCKER_WAIT = cache + os.pathsep + path, 1
    try:
        raises(ERROR, "did not answer", toolchain._container_arch)
    finally:
        os.environ["PATH"], toolchain.DOCKER_WAIT = path, wait


def test_network(cache):
    """Only the four package commands that may download get a network, and only they may write the cache."""
    state = {"mode": "docker", "blood": cache, "arch": "amd64", "image": "i", "user": None, "loader": None}
    ran, real = [], (toolchain._ready, toolchain.subprocess.call)
    toolchain._ready, toolchain.subprocess.call = lambda: state, lambda argv, **_: ran.append(argv) or 0

    def network(argv):
        assert argv.count("--network") == 1, argv
        return argv[argv.index("--network") + 1]

    def cache_mount(argv):
        return next(a for a in argv if "target=/packages" in a)
    try:
        raises(ERROR, "bloodify setup", toolchain.blood, ["pkg", "add", "csv"], cache)  # an image without git
        state["git"] = True
        for verb in ("add", "fetch", "lock", "update"):
            toolchain.blood(["pkg", verb, "x"], cache)
            assert network(ran[-1]) == "bridge" and "readonly" not in cache_mount(ran[-1]), ran[-1]
        for args in (["build"], ["check"], ["test"], ["run", "pkg", "add"], ["pkg"], ["pkg", "why", "add"], ["add"], []):
            toolchain.blood(args, cache)
            assert network(ran[-1]) == "none" and "readonly" in cache_mount(ran[-1]), ran[-1]
        argv, _ = toolchain.worker_argv(os.path.join(cache, "port"))
        assert network(argv) == "none" and not any("/packages" in a for a in argv), argv
    finally:
        toolchain._ready, toolchain.subprocess.call = real


def make_loader(checks=2, jump=b"\x0f\x85", name="jne"):
    """A tiny ELF file with two error blocks, each behind one jump, and its disassembly."""
    text, strings, base = 0x100, 0x200, 0x1000  # addresses are file offsets + base
    elf = bytearray(0x300)
    elf[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<H", elf, 18, 62)
    struct.pack_into("<Q", elf, 32, 64)
    struct.pack_into("<HH", elf, 54, 56, 1)
    struct.pack_into("<IIQQQQ", elf, 64, 1, 5, 0, base, base, 0x300)
    message = loader.MESSAGE.encode()
    elf[strings:strings + len(message) + 1] = message + b"\0"
    second = strings + 0x40
    elf[second:second + len(message) + 6] = b"%s: " + message + b"\n\0"
    lines = []

    def add(offset, raw, what):
        elf[offset:offset + len(raw)] = raw
        lines.append("    %x:\t%s \t%s" % (base + offset, raw.hex(" "), what))
    for i in range(checks):
        at, block = text + i * 0x10, text + 0x80 + i * 0x20
        add(at, b"\x85\xc0", "test   %eax,%eax")
        add(at + 2, jump + b"\x78\x00\x00\x00", "%s    %x <f>" % (name, base + block))
        add(at + 8, b"\xc3", "ret")
    for i, target in enumerate((strings, second)):
        block = text + 0x80 + i * 0x20
        add(block, b"\x48\x8b\x72\x08", "mov    0x8(%rdx),%rsi")
        add(block + 4, b"\x48\x8d\x0d\x00\x00\x00\x00", "lea    0x0(%%rip),%%rcx        # %x <s>" % (base + target))
        add(block + 11, b"\xc3", "ret")
    return bytes(elf), "\n".join(lines)


def test_loader():
    elf, listing = make_loader()
    assert loader.find_sites(elf, listing) == [0x1102, 0x1112]
    patched = loader.patch(elf, listing)
    changed = [i for i in range(len(elf)) if elf[i] != patched[i]]
    assert changed == list(range(0x102, 0x108)) + list(range(0x112, 0x118))
    raises(loader.LoaderError, "nothing jumps", loader.patch, *make_loader(checks=1))
    raises(loader.LoaderError, "unexpected instruction", loader.patch, *make_loader(jump=b"\x0f\x84", name="je"))
    raises(loader.LoaderError, "does not match", loader.patch, elf.replace(b"\x0f\x85", b"\x0f\x86"), listing)
    raises(loader.LoaderError, "found 0", loader.patch, elf.replace(b"ISA", b"XXX"), listing)
    raises(loader.LoaderError, "found 0", loader.patch, elf, "")
    raises(loader.LoaderError, "not an x86-64", loader.patch, b"\0" * 100, listing)


def test_real_program():
    """Build with blood(), run with worker_argv()."""
    try:
        toolchain._ready()
    except ERROR as error:
        print("skipped test_real_program: %s" % error)
        return
    # Under the home folder, because Docker Desktop does not share every temporary folder.
    with tempfile.TemporaryDirectory(dir=toolchain._cache(), prefix="test, ") as folder:
        folder = os.path.realpath(folder)
        with open(os.path.join(folder, "package.blood"), "w") as f:
            f.write('Package {\n    name: "hi"\n    version: "0.1.0"\n    entry: "hi.main"\n}\n')
        with open(os.path.join(folder, "main.blood"), "w") as f:
            f.write('namespace hi\n\npub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n'
                    '    std.sys.Stdio.write_out("hello from Blood\\n")?\n}\n')
        assert toolchain.blood(["build", "-o", "hi.bin"], folder) == 0
        assert toolchain.blood(["no-such-verb"], folder) != 0
        port = os.path.join(folder, "hi.bin")
        assert os.stat(port).st_uid == os.getuid()
        argv, seen = toolchain.worker_argv(port)
        lines = [{"cmd": [seen], "timeout": 10}, {"id": "a", "args": [], "stdin": "", "files": {}}]
        result = subprocess.run(argv, input="".join(json.dumps(x) + "\n" for x in lines).encode(),
                                stdout=subprocess.PIPE, timeout=120)
        answer = json.loads(result.stdout)
        assert (answer["id"], answer["code"]) == ("a", 0), answer
        assert base64.b64decode(answer["out"]) == b"hello from Blood\n", answer
    print("real program built and run with Blood %s" % toolchain.VERSION)


def main():
    real = os.environ.get("BLOODIFY_CACHE")
    for name, test in sorted(globals().items()):
        if not name.startswith("test_") or test is test_real_program:
            continue
        with tempfile.TemporaryDirectory() as cache:
            os.environ["BLOODIFY_CACHE"] = cache
            test(*([cache] if test.__code__.co_argcount else []))
        print("ok", name)
    os.environ.pop("BLOODIFY_CACHE")
    if real:
        os.environ["BLOODIFY_CACHE"] = real
    test_real_program()


if __name__ == "__main__":
    main()
