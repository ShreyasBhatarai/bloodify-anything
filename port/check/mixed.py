"""Every pair of comparer and worker gives the same result: python3 mixed.py PORT_BINARY

A `docker` that starts the wanted worker lets each program use the other's worker for a compiled port.
"""
import json
import os
import re
import shutil
import sys

os.environ.pop("BLOODIFY", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core as t  # noqa: E402
from times import untimed  # noqa: E402

BINARY = os.path.abspath(sys.argv[1])
WORKERS = {"python": t.WORKER, "port": [BINARY, "--worker"]}
seen = {}
for comparer, command in (("python", t.COMMAND), ("port", [BINARY])):
    for worker, start in WORKERS.items():
        t.COMMAND = command
        # The original is nearly cat, and the compiled port is cat.
        with t.project("import sys\nfor n in sys.argv[1:]: sys.stdout.write(open(n).read())\nif len(sys.argv) < 2: sys.stdout.write(sys.stdin.read().rstrip('!'))\n"):
            for args, stdin in (("", "x y\n"), ("", "no!"), ("d/f", ""), ("d/f d/f", "1,2\n3,4\n")):
                t.put("in", stdin)
                t.put("d/f", "1 é\n")
                more = ["--file", "d/f"] if args else []
                assert t.run("record", "--original", "python3 app.py", "--case", args, "--stdin", "in", *more)[0] == 0
            env = t.fake_docker("exec " + " ".join("'%s'" % x for x in start))
            os.remove("port")
            shutil.copy("/bin/cat", "port")
            code, out = t.run("check", "--port", "port", "--seconds", "0", "--seed", "1", **env)
            out, last = untimed(out), untimed(json.dumps(t.last())).replace(os.getcwd(), "HERE")
            seen[comparer, worker] = code, re.sub(r"[\d.]+ s,", "N s,", out).replace(os.getcwd(), "HERE"), re.sub(r'"seconds": [\d.]+', "", last)
for pair, result in seen.items():
    print("comparer %s, worker of the port %s: exit %d, %s" % (*pair, result[0], result[1].strip().splitlines()[-1]))
same = len(set(seen.values())) == 1
print("mixed: all 4 pairs give the same result" if same else "DIFFERS\n%s" % "\n".join(map(repr, seen.values())))
sys.exit(not same)
