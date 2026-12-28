"""State of the project being converted: .bloodify/ in its root folder. See docs/design.md."""
import base64
import json
import os
import re
import shlex
import shutil

MOST_SOURCE = 1 << 20  # bytes read of each file of the original


class UsageError(Exception):
    """The command was used wrongly; the message says what to do."""


def b64(data):
    return base64.b64encode(data).decode()


def text(data):
    """base64 -> str, lossless for any bytes."""
    return base64.b64decode(data).decode("utf-8", "surrogateescape")


def untext(s):
    return b64(s.encode("utf-8", "surrogateescape"))


def make_case(args, stdin=b"", files=None):
    """stdin and file contents are bytes."""
    for rel in files or {}:
        if not rel or os.path.isabs(rel) or ".." in rel.split("/"):
            raise UsageError(f"file path must be inside the project: {rel!r}")
    if any("\0" in a for a in args):
        raise UsageError("an argument cannot contain a NUL character")
    return {"args": list(args), "stdin": b64(stdin), "files": {k: b64(v) for k, v in (files or {}).items()}}


def key(case):
    return json.dumps([case["args"], case["stdin"], case["files"]], sort_keys=True)


def runs_module(argv):
    """True for python -m NAME, also as -um NAME or -mNAME; not for an -m that belongs to the script."""
    if not re.fullmatch(r"python[\d.]*", os.path.basename(argv[0])):
        return False
    options = iter(argv[1:])
    for a in options:
        if a in ("-W", "-X"):
            next(options, None)  # its value
        elif re.match(r"-[bBdEiIOPqRsSuvx]*m", a):
            return True
        elif not a.startswith("-") or a in ("-", "-c"):
            return False
    return False


class Project:
    def __init__(self, root="."):
        self.root = os.path.abspath(root)
        self.dir = os.path.join(self.root, ".bloodify")
        self.config = self.read("config.json") or {}
        self.cases = []
        path = os.path.join(self.dir, "cases.jsonl")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.cases = [json.loads(line) for line in f if line.strip()]

    def read(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def write(self, name, content):
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, name)
        with open(path + ".tmp", "w", encoding="utf-8", errors="backslashreplace") as f:
            f.write(content)
        os.replace(path + ".tmp", path)

    def save_config(self, **values):
        self.config.update(values)
        self.write("config.json", json.dumps(self.config, indent=1) + "\n")

    def add(self, case):
        """Store a case; one with the same input is replaced and keeps its id."""
        same = next((c for c in self.cases if key(c) == key(case)), None)
        if same:
            case["id"] = same["id"]
            self.cases[self.cases.index(same)] = case
        else:
            case["id"] = f"c{1 + max((int(c['id'][1:]) for c in self.cases), default=0)}"
            self.cases.append(case)
        self.write("cases.jsonl", "".join(json.dumps(c) + "\n" for c in self.cases))
        return case["id"]

    def original(self):
        """The original's argv with project paths made absolute, since cases run in temp folders."""
        argv = self.config.get("original")
        if not argv:
            raise UsageError('no original yet: use record --original "python3 app.py"')
        out = []
        for i, a in enumerate(argv):
            here = os.path.join(self.root, a)
            on_path = i == 0 and "/" not in a and shutil.which(a)
            out.append(os.path.normpath(here) if os.path.exists(here) and a and not on_path else a)
        if not shutil.which(out[0]):
            raise UsageError(f"cannot run the original: {out[0]!r} not found or not executable")
        return out

    def source(self):
        """The text of the original's files: those its command names, except compiled programs."""
        found = ""
        for path in filter(os.path.isfile, self.original()):
            with open(path, "rb") as f:
                data = f.read(MOST_SOURCE)
            if b"\0" not in data:
                found += data.decode("utf-8", "replace")
        return found

    def set_original(self, command):
        try:
            argv = shlex.split(command)
        except ValueError as e:
            raise UsageError(f"--original: {e}")
        if not argv:
            raise UsageError("--original is empty")
        if runs_module(argv):
            raise UsageError("python -m cannot find the module, since each case runs in its own folder; "
                             'use the path of a script instead, such as --original "python3 app.py"')
        if self.cases and self.config.get("original") not in (None, argv):
            raise UsageError("cases were recorded from another original; remove .bloodify/cases.jsonl first")
        previous = self.config.get("original")
        self.config["original"] = argv
        try:
            self.original()
        except UsageError:
            self.config["original"] = previous
            raise
        self.save_config()
