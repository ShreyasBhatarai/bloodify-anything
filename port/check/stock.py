"""Both programs on examples/stock, with real compiled ports: python3 stock.py PORT_BINARY [BUGGY_PORT [SEEDS]]

1. Each builds the example's port and checks it with the same seed: the same answers, for the recorded cases exactly.
2. BUGGY_PORT is a compiled port of stock.py that prints 0.00 for -0.00. Each must find that from ordinary cases
   without any -0, for every seed.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STOCK = os.path.join(ROOT, "examples", "stock")
sys.path.insert(0, ROOT)
from bloodify.project import text  # noqa: E402

PROGRAMS = {"python": [sys.executable, os.path.join(ROOT, "bin", "bloodify")], "port": [os.path.abspath(sys.argv[1])]}


def run(who, folder, *args):
    p = subprocess.run([*PROGRAMS[who], *args], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, re.sub(r"(\(seed \d+, )[\d.]+ s", r"\1N s", p.stdout.decode())


def start(who, top, cases):
    folder = os.path.join(top, who)
    os.mkdir(folder)
    shutil.copy(os.path.join(STOCK, "stock.py"), folder)
    with open(os.path.join(folder, "cases.jsonl"), "w", encoding="utf-8") as f:
        f.writelines(cases)
    recorded = run(who, folder, "record", "--original", "python3 stock.py", "--inputs", "cases.jsonl")
    assert recorded[0] == 0, recorded
    return folder, recorded


def last(folder):
    with open(os.path.join(folder, ".bloodify", "last-check.json"), encoding="utf-8") as f:
        return json.load(f)


with open(os.path.join(STOCK, "cases.jsonl"), encoding="utf-8") as f:
    CASES = f.readlines()
failed = 0
with tempfile.TemporaryDirectory(dir=os.path.expanduser("~/.cache/bloodify"), prefix="stock-") as top:  # Docker can see it
    top, seen = os.path.realpath(top), {}
    for who in PROGRAMS:
        folder, recorded = start(who, top, CASES)
        shutil.copytree(os.path.join(STOCK, "port"), os.path.join(folder, "port"), ignore=shutil.ignore_patterns("out", ".blood"))
        assert run(who, os.path.join(folder, "port"), "blood", "--", "build", "-o", "out")[0] == 0
        exact = run(who, folder, "check", "--port", "port/out", "--seconds", "0", "--seed", "1")
        cases = open(os.path.join(folder, ".bloodify", "cases.jsonl"), encoding="utf-8").read()
        varied = run(who, folder, "check", "--port", "port/out", "--seconds", "30", "--seed", "1")
        seen[who] = recorded, exact, cases, varied[0], [(x["kind"], x["title"]) for x in last(folder)["failures"]]
        print(who, "exit", varied[0], varied[1].strip().splitlines()[-1])
    same = seen["python"] == seen["port"]
    failed += not same
    print("examples/stock:", "the same result" if same else "DIFFERS: %r" % seen)
    for who in PROGRAMS:
        shutil.rmtree(os.path.join(top, who))
    if len(sys.argv) > 2:
        ordinary = [c for c in CASES if "-0" not in c]
        assert len(ordinary) < len(CASES)
        for seed in (sys.argv[3].split(",") if len(sys.argv) > 3 else "123456"):
            for who in PROGRAMS:
                folder, _ = start(who, top, ordinary)
                shutil.copy(sys.argv[2], os.path.join(folder, "port"))
                code, out = run(who, folder, "check", "--port", "port", "--seconds", "30", "--seed", seed)
                hits = [x for x in last(folder)["failures"] if "-0.00" in text(x["original"]["out"]) and "-0.00" not in text(x["port"]["out"])]
                failed += not (code == 1 and hits)
                print("buggy port, seed %s, %s: %s" % (seed, who, "found " + "; ".join("%s %s %r" % (
                    x["title"], x["case"]["args"], text(x["case"]["stdin"]) + "".join(map(text, x["case"]["files"].values()))) for x in hits[:1])
                    if hits else "NOT FOUND " + out[-300:]), last(folder)["counts"]["varied"], "varied", flush=True)
                shutil.rmtree(folder)
print("all as wanted" if not failed else "%d wrong" % failed)
sys.exit(bool(failed))
