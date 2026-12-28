"""score.py PORT... [--seeds 1,2,3] [--count 300] [--show 3] [--json FILE]

Compares ports with the original jp.py: exit code, stdout, stderr and files, byte for byte. The original runs twice, and
a case whose two answers differ is dropped, because it cannot say anything about a port. Exit code 1 on any difference."""
import argparse, collections, compileall, json, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
PLAIN = [sys.executable, "-S", "-E", "-B"]


def python_disagrees(case):
    """Python itself gives two answers. 3.14 reads this argument as an expression, 3.13 as an unknown option. And input
    that is not UTF-8 ("b64") is an error in the en_US.UTF-8 locale, but passes through in C.UTF-8."""
    return case["args"] == ["-3[:-1]"] or "b64" in case


def run(cmd, cases):
    p = subprocess.run([*PLAIN, str(HERE / "run_cases.py"), *cmd], input=json.dumps(cases).encode(), stdout=subprocess.PIPE, check=True)
    out = json.loads(p.stdout)
    assert len(out) == len(cases)
    return out


def load(seeds, count):
    import fixed, gen
    cases = fixed.CASES + [dict(c, seed=s) for s in seeds for c in gen.cases(s, count)]
    compileall.compile_dir(HERE.parent / "original", quiet=1)  # or every start compiles the library again
    original = [*PLAIN, str(HERE.parent / "original/jp.py")]
    a, b = run(original, cases), run(original, cases)
    keep = [i for i in range(len(cases)) if a[i] == b[i] and not python_disagrees(cases[i]) and " at 0x" not in a[i]["out"] + a[i]["err"] and a[i]["code"] != "timeout"]
    return [cases[i] for i in keep], [a[i] for i in keep], len(cases) - len(keep)


def crashed(want):
    return "Traceback (most recent call last):" in want["err"]


def same(w, g):
    """A Python traceback cannot be copied: for those cases the text on stderr is not compared, only that there is some."""
    if crashed(w):
        return dict(w, err="") == dict(g, err="") and bool(g["err"].strip())
    return w == g


def cause(w, g):
    if g["code"] == "timeout":
        return "timeout"
    if g["code"] == 101 or isinstance(g["code"], int) and (g["code"] < 0 or g["code"] >= 128):
        return f"port crashed (exit {g['code']})"
    if g["code"] != w["code"]:
        return f"exit code {g['code']}, original {w['code']}" + (" with a traceback" if crashed(w) else "")
    if w["files"] != g["files"] or w["gone"] != g["gone"]:
        return "files written"
    if w["out"] != g["out"]:
        a, b = w["out"], g["out"]
        num = lambda s: re.sub(r"-?\d[\d.eE+-]*|NaN|nan|-?Infinity|-?inf", "#", s)
        if num(a) == num(b): return "stdout: numbers"
        if "".join(a.split()) == "".join(b.split()): return "stdout: spaces and line breaks"
        if sorted(a.split()) == sorted(b.split()): return "stdout: order"
        if re.sub(r"\\u?[0-9a-fx]*|\W", "", a) == re.sub(r"\\u?[0-9a-fx]*|\W", "", b): return "stdout: quotes and escapes"
        return "stdout: different result"
    if crashed(w): return "nothing on stderr where the original has a traceback"
    m = re.match(r"[\w-]+(?=:)", w["err"])
    kind = m.group(0) if m else "usage"
    return f"stderr: {kind}, " + ("spaces and caret" if "".join(w["err"].split()) == "".join(g["err"].split()) else "wording")


def compare(port, cases, want, dropped, a):
    print(f"\n#### {port}")
    got = run([str(port)], cases)
    total, ok, groups = collections.Counter(), collections.Counter(), collections.defaultdict(list)
    for c, w, g in zip(cases, want, got):
        side = "random" if "seed" in c else "fixed"
        for k in (side, c["cat"], "all"): total[k] += 1
        if same(w, g):
            for k in (side, c["cat"], "all"): ok[k] += 1
        else:
            groups[cause(w, g)].append((c, w, g))
    for k in total:
        if k not in ("all", "fixed", "random"): print(f"  {ok[k]:5}/{total[k]:<5} {k}")
    print(f"fixed  {ok['fixed']}/{total['fixed']}\nrandom {ok['random']}/{total['random']} (seeds {a.seeds})\nall    {ok['all']}/{total['all']} match")
    print(f"{sum(map(crashed, want))} cases compare without stderr text (Python traceback); {dropped} unstable cases dropped")
    for name, items in sorted(groups.items(), key=lambda x: -len(x[1])):
        print(f"\n== {len(items)} x {name}  [{', '.join(f'{k} {n}' for k, n in collections.Counter(c['cat'] for c, _, _ in items).most_common(4))}]")
        for c, w, g in sorted(items, key=lambda x: len(json.dumps(x[0])))[: a.show]:
            print("  args", c["args"], " stdin", repr(c.get("stdin", ""))[:160])
            for f in ("code", "out", "err"):
                if w[f] != g[f]: print(f"    {f}: want {w[f]!r}"[:400] + f"\n    {f}:  got {g[f]!r}"[:400])
    return {"fixed": [ok["fixed"], total["fixed"]], "random": [ok["random"], total["random"]],
            "groups": {k: len(v) for k, v in groups.items()}, "failed": [c for v in groups.values() for c, _, _ in v]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("ports", nargs="+", metavar="PORT"); p.add_argument("--seeds", default="1,2,3")
    p.add_argument("--count", type=int, default=300); p.add_argument("--show", type=int, default=3); p.add_argument("--json")
    a = p.parse_args()
    ports = [pathlib.Path(p).resolve(strict=True) for p in a.ports]
    cases, want, dropped = load([int(s) for s in a.seeds.split(",") if s], a.count)
    results = {str(port): compare(port, cases, want, dropped, a) for port in ports}
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))
    return any(r["failed"] for r in results.values())


if __name__ == "__main__":
    sys.exit(main())
