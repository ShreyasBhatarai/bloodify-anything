"""Compares single modules of the port with the original on generated inputs.

    python3 check/fuzz.py PORT_BINARY [COMMAND] [HOW_MANY] [SEED]
    python3 check/fuzz.py --cases > check/cases.jsonl      some of these inputs, for `bloodify record --inputs`

PORT_BINARY is drive.blood built for this machine. Uses Bloodify's own worker, so exit code, stdout, stderr
and files are compared exactly; stderr is left out where the original dies with a traceback."""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)) if "BLOODIFY_ORIGINAL" not in os.environ else os.environ["BLOODIFY_ORIGINAL"])
from bloodify import compare  # noqa: E402
from bloodify.project import b64, make_case, text  # noqa: E402

PIECES = ["", " ", "\n", "\r\n", "\r", "\t", "'", '"', '""', "\\", "/", "..", "../x", "~", "~/a", "/etc/x", "a/b", ".", "-", "_",
          "+", "e", "1e5", "-1.50", "1_0", ".5", "5.", "2e", "+-3", "abc", "Naïve", "ΑΣ", "Σ", "aΣ. b", "ΑΣ\u0301", "ǅ", "ŉ",
          "ﬁx", "İı", "ß", "ᾳ", "ᾼ", "ᲀ", "Ა", "ა", "²", "Ⅷ", "ⅷ", "٣", "१", "\x00", "\x1c", "\x85", "\u2028", "\u00a0",
          "\u0345", "\ufeff", "\ufffe", "🙂", "👩‍👧", "漢字", "각", "\u1112\u1161", "e\u0301", "é", "\u0323\u0307", "\udcff",
          "\udcc3", "\udca9", "$x", "${y}", "{}", "\x7f", "x" * 9]


def random_text(r, most=30):
    out = []
    for _ in range(r.randrange(most)):
        c = r.randrange(0x110000) if r.random() < 0.3 else r.randrange(0x3000)
        surrogate = 0xD800 <= c < 0xE000
        out.append(r.choice(PIECES) if r.random() < 0.8 or surrogate else chr(c))
    return "".join(out)


def raw(s):
    return s.encode("utf-8", "surrogateescape")


def texts(r, n):
    step = 0x800
    for start in range(0, 0x110000, step):  # every character there is, alone and inside a word
        part = [chr(c) for c in range(start, start + step) if not 0xD800 <= c < 0xE000]
        if part and (n > 500 or r.random() < n / 500):
            yield ["text"], raw(" ".join(part)), {}
            yield ["text"], raw(" ".join(f"a{c}Σ {c}aΣ{c} Σ{c}a" for c in part)), {}
    yield ["text"], b"", {}
    yield ["text"], raw(random_text(r, 40) * 300), {}
    yield ["text"], b'"' * 5001 + b"a" + b'""' * 2000, {}
    for _ in range(n):
        yield ["text"], raw(random_text(r)) if r.random() < 0.9 else r.randbytes(r.randrange(60)), {}


def random_json(r, depth=0):
    pick = r.randrange(9 if depth < 4 else 6)
    if pick == 0:
        return r.choice([None, True, False])
    if pick == 1:
        return r.choice([0, -1, 10 ** 25, r.randrange(-10 ** 6, 10 ** 6)])
    if pick == 2:
        return r.choice([0.0, -0.0, 1e16, 1e15, 123456789012345680.0, 1e-4, 1e-5, 0.1, 5e-324, 1.7976931348623157e308,
                         float("nan"), float("inf"), float("-inf"), r.uniform(-1e3, 1e3), r.random() * 10 ** r.randrange(-30, 30)])
    if pick < 6:
        return random_text(r, 6)
    if pick == 6:
        return [random_json(r, depth + 1) for _ in range(r.randrange(4))]
    return {random_text(r, 3): random_json(r, depth + 1) for _ in range(r.randrange(4))}


BROKEN = ['{"a":1,}', "[1,]", "[1 2]", "[", "{", '{"a"', '{"a":', '{"a":1', "{a:1}", '"abc', '"a\nb"', '"\\x"', '"\\u12"', '"\\u12g4"',
          '"\\ud83d\\ude00"', '"\\ud83d\\u0041"', '"\\ud83d"', '"\\ud83d\\ude0"', '"\\ud83d\\uzzzz"', '"\\udc80x"', "", " ", "nul",
          "01", "-", "-0", "-0.0", "1.", "1.e3", ".5", "1e400", "-1e400", "1E+2", "+1", "NaN", "-NaN", "-Infinity", "Infinity", "1 2",
          "\ufeff1", "[1]\n\n x", '{"a":1,"b":2,"a":3}', "'a'", "[" * 200 + "]" * 200, "9" * 4300, "9" * 4301, "-" + "9" * 4301,
          '"\\', '"\\u', '"\\u0041', '"\\ud800\\u', "[1,\n2,\n,3]", "\t[ ]\r\n", "{ }", '{"a" :1 , "b": [ ] }', "true false", "tru"]


def jsons(r, n):
    for s in BROKEN:
        yield ["json"], raw(s), {}
    for _ in range(n):
        s = json.dumps(random_json(r), indent=r.choice([None, None, 2]), ensure_ascii=r.random() < 0.5)
        while r.random() < 0.5 and s:
            i = r.randrange(len(s))
            s = r.choice([s[:i] + s[i + 1:], s[:i] + r.choice('"\\{}[],:01e.-n \n\x01') + s[i:], s[:i]])
        yield ["json"], s.encode("utf-8", "surrogateescape"), {}


def shells(r, n):
    for _ in range(n):
        yield ["shell"], raw("".join(r.choice(["'", '"', "\\", " ", " ", "\t", "\n", "\r", "a", "é", "#", "$x", "\v", "''"])
                                     for _ in range(r.randrange(14)))), {}


def randoms(r, n):
    for seed in [0, 1, -1, 2 ** 32 - 1, 2 ** 32, -2 ** 64, 10 ** 39, *(r.randrange(10 ** r.randrange(1, 25)) for _ in range(n))]:
        yield ["random", str(seed), str(r.choice([10, 700]))], b"", {}


def random_answer(r, like=None):
    a = {"id": str(r.randrange(9)), "code": r.choice([0, 0, 1, 2, -9, 101]), "out": b64(raw(random_text(r, 8))), "err": b64(raw(random_text(r, 3))),
         "files": {random_text(r, 3): r.choice([None, "", b64(raw(random_text(r, 5)))]) for _ in range(r.randrange(3))},
         "timeout": r.random() < 0.1, "truncated": r.random() < 0.1}
    if like and r.random() < 0.8:
        a.update({k: like[k] for k in a if r.random() < 0.75})
        if r.random() < 0.6:  # one small change, sometimes only in how the text looks
            t = text(like["out"]) + r.choice(["", "x" * 190 + "\n" + "y" * 210])
            i = r.randrange(len(t) + 1)
            swap = r.choice([("é", "e\u0301"), ("ﬁ", "fi"), ("각", "\u1100\u1161\u11a8"), ("a", "b"), ("\u0323\u0307", "\u0307\u0323"), ("²", "2"), ("", " ")])
            like["out"], a["out"] = (b64(raw(t[:i] + s + t[i:])) for s in swap)
    return a


def random_input(r):
    return {"args": [random_text(r, 4).replace("\0", "") for _ in range(r.randrange(4))], "stdin": b64(raw(random_text(r, 6))),
            "files": {f"d/{i}{random_text(r, 2).replace('/', '').replace('..', '')}": b64(raw(random_text(r, 6))) for i in range(r.randrange(3))}}


def random_times(r, i):
    return [r.choice([0.001, 0.00225, 0.02]) * (1 + r.random() / 2 ** r.randrange(9)) + i * r.choice([0, 0.01]) for _ in range(r.choice([5, 6, 7, 20]))]


def measured(r):
    """Speed and size as a check keeps them, or parts of them: a wrong port has no speed."""
    speed = {"original": random_times(r, 0), "port": random_times(r, 1), "cases": r.randrange(1, 21), "machine": "macOS-12.7.6 x86_64",
             "docker": r.random() < 0.3}
    size = {"original": r.choice([0, 950, 48213]), "port": r.choice([50, 1000, 999950, 1234567, 10 ** 9 + 250])}
    return r.choice([{}, {"speed": None, "size": size}, {"speed": speed, "size": size}, {"speed": speed, "size": size}, {"size": size}])


def random_outcome(r):
    n = {k: r.choice([0, 0, 1, 3, 250]) for k in ("recorded", "recorded_failed", "varied", "varied_failed", "varied_unstable", "unfinished", "crashed")}
    failures = []
    for _ in range(r.choice([0, 0, 1, 1, 2, 4])):
        o = random_answer(r)
        failures.append({"kind": random_text(r, 3), "count": r.randrange(1, 400), "id": r.choice([None, "c1", "c12"]), "case": random_input(r),
                         "original": o, "port": random_answer(r, o), "title": random_text(r, 6).encode("utf-8", "replace").decode()})
    return {"counts": n, "failures": failures, "unstable": [{"id": f"c{i}", "why": "two answers"} for i in range(r.choice([0, 0, 1, 3]))],
            "exit_codes": sorted(r.sample([0, 1, 2, -9, 255], r.randrange(4))), "shapes": sorted({random_text(r, 4) for _ in range(r.randrange(3))}),
            "used": {k: r.random() < 0.5 for k in ("stdin", "input files", "stderr", "files written")},
            "stopped": r.choice([None, "time was up", "stopped early: é"]), "error": r.choice([None, None, None, "it broke\nbadly"]),
            "seconds": r.choice([0.0, 5.3, 61.0, 1200.4, 3]), "seed": r.choice([0, 7, 999999, 10 ** 30, -3]), **measured(r)}


def reports(r, n):
    for i in range(n):
        warnings = [random_text(r, 4).replace("\0", "").encode("utf-8", "replace").decode() for _ in range(r.choice([0, 0, 0, 1, 2]))]
        dump = json.dumps(random_outcome(r), indent=1) + "\n"
        yield ["report", *warnings], b"", {".bloodify/last-check.json": raw(dump)}
    for s in (b"", b"null", b"{", b"[]", b"\xff", b"{}"):
        yield ["report"], b"", {".bloodify/last-check.json": s}
    yield ["report"], b"", {}


def adds(r, n):
    for _ in range(n):
        inputs = [random_input(r) for _ in range(r.randrange(1, 5))]
        inputs += [r.choice(inputs) for _ in range(r.randrange(3))]
        lines = []
        for c in inputs:
            c = dict(c)
            if r.random() < 0.7:
                c.update(expected=random_answer(r), unstable=r.random() < 0.3)
            if r.random() < 0.05:
                c["files"] = {r.choice(["../x", "/abs", "", "a/../b", "a..b", "..\udcff"]): ""}
            if r.random() < 0.03:
                c["args"] = ["a\0b"]
            lines.append(json.dumps(c))
        files = {"inputs.jsonl": raw("\n".join(lines))}
        if r.random() < 0.6:
            old = [{**r.choice([random_input(r), r.choice(inputs)]), "expected": random_answer(r), "unstable": False,
                    **({"found": random_text(r, 4)} if r.random() < 0.4 else {}), "id": f"c{r.randrange(1, 40)}"} for _ in range(r.randrange(4))]
            files[".bloodify/cases.jsonl"] = raw(r.choice(["\n", "\r\n", "\n \n"]).join(map(json.dumps, old)))
        yield ["add"], b"", files


def originals(r, n):
    words = ["python3", "python", "sh", "app.py", "./app.py", "sub/../app.py", "sub", "sub//x.py", "nope", "-u", "-m", "-um", "-mjson", "-W", "ignore",
             "-X", "-c", "-", "--", "-bBm", "/bin/sh", "/usr/bin/../bin/env", "python3.9", "''", "'a b.py'", '"', "\\", "é.py", "..", ".", "run.sh", "/", "//bin/sh"]
    config = [None, {"original": ["python3", "app.py"], "port": "x"}, {"port": "é", "other": [1.5, None]}, {"original": None}, {"original": []}]
    for _ in range(n):
        files = {f: b"x" for f in ("app.py", "sub/x.py", "a b.py", "é.py", "python") if r.random() < 0.7}
        c = r.choice(config)
        if c is not None:
            files[".bloodify/config.json"] = raw(json.dumps(c))
        if r.random() < 0.3:
            files[".bloodify/cases.jsonl"] = raw(json.dumps({**random_input(r), "unstable": True, "id": "c1"}) + "\n")
        line = " ".join(r.choice(words) for _ in range(r.randrange(5)))
        yield ["original", *([line] if r.random() < 0.9 else [])], b"", files


LINES = ["sku,name,qty,price\n", "A-1,\"Bolt, 5mm\",10,1.005\n", "b2, Größe ,-3,2.50\r\n", "x = 1_000 # note\n", "../up/file /etc/hosts ~/x\n",
         "\n", "tail without end", "\u2028odd\x85breaks\n", "\udcff\udcfe 12\n", "\"a \"\"q\"\" b\" Σίσυφος ﬁn\n", "{\"k\": [1, 2.5e3, null]}\n"]


def recorded(r, args):
    """A cases.jsonl, more like real input than random_input is."""
    out = []
    for i in range(r.randrange(1, 5)):
        body = lambda: b64(raw("".join(r.choice(LINES) if r.random() < 0.9 else random_text(r, 5) for _ in range(r.randrange(6)))))  # noqa: E731
        c = {"args": [r.choice(args) for _ in range(r.randrange(4))], "stdin": body() if r.random() < 0.6 else "",
             "files": {f: body() for f in ("data.csv", "é/b.txt", "in") if r.random() < 0.4}}
        out.append(json.dumps({**c, "expected": random_answer(r), "unstable": r.random() < 0.1, "id": f"c{i + 1}"}))
    return {".bloodify/cases.jsonl": raw("\n".join(out) + "\n")}


ARGS = ["report", "data.csv", "--top", "-n", "5", "-5", "1.5", "a/b", "é", "in", "x.y", "", "Straße", "a.b\n", "..", "~u", "-1.2.3", "٣", "x\udcff"]


CODE = ['"', "'", "`", "\\", "\n", " ", " ", "(", ",", ".", "-", "+", "_", "/", "{", "e", "E", "f", "UL", "x", "don't", "0", "1", "7", "42", "٣", "é",
        "1.50", "0.0", "1e30", "2E-7", "1_000", "9" * 28, "4" * 27 + "50", "1234567890.12345678901234567", '"VIP10"', "'gold'", "`a b`",
        "'100'", '"-n"', '"x.csv"', '"/etc/x"', '"../y"', '"a\\tb"', '"1.5e3"', "'it''s'", '"~u"', "\udcff", "'٣'", "0e5", "12.5f", "3.L"]


def code(r, most):
    return raw("".join(r.choice(CODE) for _ in range(r.randrange(most))))


def sources(r, n):
    for _ in range(n):
        yield ["literals"], code(r, 40), {}
    yield ["literals"], b"".join(b'"w%d" %d\n' % (i, i) for i in range(4000)), {}


def varies(r, n):
    for _ in range(n):  # with values from the source of the original
        files = {"app.py": code(r, 60), "lib.py": code(r, 9), "tool": r.choice([b"\x7fELF\0'word' 77", b"\xff 'caf\xe9' \xe2\x82 88"]),
                 ".bloodify/config.json": raw(json.dumps({"original": r.sample(["./tool", "app.py", "lib.py", "sh", "none.py"], 3)}))}
        yield ["vary", str(r.randrange(10 ** 6)), str(r.choice([5, 200]))], b"", {**recorded(r, ARGS), **files}
    for _ in range(n):
        yield ["vary", str(r.randrange(10 ** 6)), str(r.choice([5, 60]))], b"", recorded(r, ARGS)
    empty = {"stdin": "", "files": {"in": ""}, "expected": random_answer(r), "unstable": False, "id": "c1"}
    for args in ([], ["a"], ["a", "5"]):
        for seed in range(4):
            yield ["vary", str(seed), "400"], b"", {".bloodify/cases.jsonl": raw(json.dumps({"args": args, **empty}))}
            yield ["vary", str(seed), "400"], b"", {".bloodify/cases.jsonl": raw(json.dumps({"args": args, **empty, "files": {}}))}


def shrinks(r, n):
    for _ in range(n):
        needle = r.choice(["Bolt", "5", "é", " ", "\n", "..", "q", ",", "Größe", "1_000", "nowhere", "\"", "Σ"])
        yield ["shrink", needle, str(r.choice([1, 2, 4]))], b"", recorded(r, ARGS)


KINDS = {"text": texts, "literals": sources, "json": jsons, "shell": shells, "random": randoms, "report": reports, "add": adds, "original": originals,
         "vary": varies, "shrink": shrinks}


def older_message(case, o, p):
    """The one difference that is allowed. For text that ends right after a whole \\uXXXX, Python 3.14.4 says
    "Invalid \\uXXXX escape" and 3.14.11 "Unterminated string starting at". The port follows the newer one."""
    return (case["args"] == ["json"] and re.search(r"\\u[0-9a-fA-F]{4}$", text(case["stdin"])) and o["code"] == p["code"] == 1
            and text(o["out"]).startswith("Invalid \\uXXXX escape: ") and text(p["out"]).startswith("Unterminated string starting at: "))


def write_cases():
    def fit(case):  # small, and without Python's own JSON errors, whose words change between releases
        try:
            return len(case[1]) < 4000 and (case[0] != ["json"] or json.loads(case[1].decode("utf-8", "surrogateescape")) is not ...)
        except ValueError:
            return False
    for kind, make in KINDS.items():
        r = random.Random(kind)
        for args, stdin, files in r.sample(list(filter(fit, make(r, 60))), 10):
            files = {k: v.decode("utf-8", "surrogateescape") for k, v in files.items()}
            print(json.dumps({"args": args, "stdin": stdin.decode("utf-8", "surrogateescape"), "files": files}))


def main():
    if sys.argv[1] == "--cases":
        return write_cases()
    port = os.path.abspath(sys.argv[1])
    chosen = [sys.argv[2]] if len(sys.argv) > 2 and sys.argv[2] != "all" else list(KINDS)
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    pair = compare.Pair([sys.executable, os.path.join(HERE, "drive.py")], compare.HOST, [port])
    failed = 0
    for kind in chosen:
        r = random.Random(seed)
        cases = [make_case(*c) for c in KINDS[kind](r, count)]
        good = crashed = older = 0
        shown = []
        for at in range(0, len(cases), 16):
            part = cases[at:at + 16]
            for case, (o, p) in zip(part, pair.run(part)):
                crashed += pair.crashed(o)
                fields = pair.differs(o, p)
                if fields == []:
                    good += 1
                elif fields == ["out"] and older_message(case, o, p):
                    older += 1
                else:
                    shown.append((case, fields, o, p))
        print(f"{kind}: {good} of {len(cases)} match; the original died with a traceback on {crashed}"
              + (f"; {older} have the message of a newer Python" if older else ""), flush=True)
        for case, fields, o, p in shown[:3]:
            print("  differs:", fields, "args", ascii(case["args"]), "exit", o["code"], p["code"])
            for f in ("out", "err"):
                line, x, y, _, _ = compare.first_difference(text(o[f]), text(p[f]))
                if x != y:
                    print(f"    {f} line {line}\n      original {ascii(x)[:300]}\n      port     {ascii(y)[:300]}")
            if fields == ["files"]:
                print("    files", ascii({k: v and text(v)[:200] for k, v in o["files"].items()})[:600], "\n         ", ascii({k: v and text(v)[:200] for k, v in p["files"].items()})[:600])
        failed += len(shown)
    pair.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
