"""speed.py [RECORDS]   Linux only. Median [fastest-slowest] time, start-up included, and peak memory of the original and both
ports on made-up JSON. Stops if a program fails; says so if the outputs differ."""
import compileall, hashlib, json, os, pathlib, random, statistics, subprocess, sys, time
r = random.Random(1)
def rec(i): return {"id": i, "name": f"user {r.randrange(10**6)}", "age": r.randrange(90), "score": r.random() * 1000,
                    "tags": [r.choice("abcdef") * 3 for _ in range(4)], "address": {"city": r.choice(["Rome", "Pokhara", "Lima"]), "zip": str(r.randrange(10**5))}}
json.dump({"people": [rec(i) for i in range(int(sys.argv[1]) if sys.argv[1:] else 25000)]}, open("/tmp/big.json", "w"))
json.dump({"a": {"b": [1, 2, 3]}}, open("/tmp/small.json", "w"))
size = os.path.getsize("/tmp/big.json")
B = pathlib.Path(__file__).resolve().parent.parent
compileall.compile_dir(B / "original", quiet=1)  # as an installed Python package is
P = {"original": [sys.executable, f"{B}/original/jp.py"], "bloodify": [f"{B}/bloodify/out"], "blood-anything": [f"{B}/blood-anything/out"]}
J = [("small", "a.b[1]", "/tmp/small.json", 21), ("big: length", "length(people)", "/tmp/big.json", 5),
     ("big: filter", "people[?age > `50`].address.city", "/tmp/big.json", 5), ("big: sort", "sort_by(people, &score)[*].name", "/tmp/big.json", 5),
     ("big: whole", "@", "/tmp/big.json", 5)]
print("big.json", size, "bytes")
for name, e, f, n in J:
    t = {k: [] for k in P}; mem = {k: 0 for k in P}; h = {}
    for i in range(n):
        for k in r.sample(list(P), 3):
            with open(f, "rb") as i_, open("/tmp/out", "wb") as o:
                s = time.perf_counter(); p = subprocess.Popen(P[k] + [e], stdin=i_, stdout=o); _, st, ru = os.wait4(p.pid, 0); d = time.perf_counter() - s
            assert st == 0, (k, name)
            t[k].append(d); mem[k] = max(mem[k], ru.ru_maxrss); h.setdefault(hashlib.sha256(open("/tmp/out", "rb").read()).hexdigest(), set()).add(k)
    print(f"{name:12}", "same" if len(h) == 1 else h, *(f"{k} {statistics.median(v)*1000:.0f}ms [{min(v)*1000:.0f}-{max(v)*1000:.0f}] {mem[k]//1024}MB" for k, v in t.items()), sep="  ", flush=True)
