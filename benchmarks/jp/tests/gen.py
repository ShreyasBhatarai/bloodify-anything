"""Random cases: a JSON document, then an expression grown step by step from the value it has reached so far.
The original package evaluates each prefix, so most expressions reach real data instead of null."""
import json, pathlib, random, sys, warnings

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "original"))
import jmespath  # noqa: E402

assert "original" in jmespath.__file__, jmespath.__file__
warnings.simplefilter("ignore")
KEYS = ["a", "b", "c", "name", "age", "tags", "id", "items", "x y", "é", "0", "_k"]
STRS = ["", "a", "b", "bob", "Ann", "Zoë", "😀", "it's", 'say "x"', "a b", "10", "2.5", "-3", "1e3", "x\ny", "\t", "\\", "`", "ß", "null", " 7 "]
NUMS = [0, 1, 2, 3, -1, -7, 10, 31, 0.0, -0.0, 0.1, 0.2, 0.3, 1.0, 2.5, -2.5, 0.125, 7.5, 1e16, 1e-7, 1e22, 123456.789, 9007199254740993, 10**25, 2**63]


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def scalar(self):
        r = self.r
        return r.choice([r.choice(STRS), r.choice(STRS), r.choice(NUMS), r.choice(NUMS), r.randint(-50, 50), round(r.uniform(-9, 9), r.randint(1, 6)), True, False, None])

    def value(self, depth):
        r, k = self.r, self.r.random()
        if depth == 0 or k < .15:
            return self.scalar()
        if k < .45:  # records of one shape, with the odd gap
            shape = {key: r.choice(["n", "n", "s", "s", "v"]) for key in r.sample(KEYS, r.randint(1, 4))}
            one = {"n": lambda: r.choice(NUMS), "s": lambda: r.choice(STRS), "v": lambda: self.value(depth - 1)}
            return [{key: one[t]() for key, t in shape.items() if r.random() > .06} for _ in range(r.randint(0, 6))]
        if k < .55:
            return [r.choice(NUMS) for _ in range(r.randint(0, 7))]
        if k < .65:
            return [r.choice(STRS) for _ in range(r.randint(0, 7))]
        if k < .72:
            return [self.value(depth - 1) for _ in range(r.randint(0, 4))]
        return {key: self.value(depth - 1) for key in r.sample(KEYS, r.randint(0, 5))}

    def key(self, k):
        bare = k and k.isascii() and k.replace("_", "a").isalnum() and not k[0].isdigit()
        return k if bare and self.r.random() < .9 else json.dumps(k, ensure_ascii=self.r.random() < .3)

    def lit(self, v=None):
        r = self.r
        v = self.scalar() if v is None else v
        if isinstance(v, str) and r.random() < .7:
            return "'" + v.replace("'", "\\'") + "'"
        return "`" + json.dumps(v, ensure_ascii=r.random() < .5).replace("`", "\\`") + "`"

    def pick(self, v):
        """A key of v, or of the first object in v; sometimes one that is not there."""
        d = v if isinstance(v, dict) else next((x for x in v if isinstance(x, dict)), {}) if isinstance(v, list) else {}
        return self.key(self.r.choice(list(d)) if d and self.r.random() < .93 else self.r.choice(KEYS))

    def cond(self, el):
        r = self.r
        path, v = "@", el
        if isinstance(el, dict) and el:
            k = r.choice(list(el)); path, v = self.key(k), el[k]
        op = r.choice(["==", "!=", "<", "<=", ">", ">="])
        other = v if r.random() < .4 and not isinstance(v, (dict, list)) else None
        c = r.choice([path, "!" + path, f"{path} {op} {self.lit(other)}", f"{path} {op} {self.lit(other)}", f"{path}{op}{self.lit(other)}",
                      f"type({path}) == {self.lit(r.choice(['string', 'number', 'null']))}"])
        if r.random() < .2:
            c = f"{c} {r.choice(['&&', '||'])} {self.cond(el)}"
        return f"({c})" if r.random() < .1 else c

    def step(self, e, v, inside):
        """One more operation on e, whose value (or whose elements' value, inside a projection) is v."""
        r = self.r
        n = lambda: r.choice(["", str(r.randint(-4, 5))])
        out = []
        if isinstance(v, dict):
            k, k2 = self.pick(v), self.pick(v)
            out += [f"{e}.{k}"] * 6 + [f"{e}.*", f"{e}.[{k}, {k2}]", f"{e}.{{x: {k}, {k2}: {k}}}", f"{e}.{{{k}:{k}}}"]
            fs = ["keys(@)", "values(@)", "length(@)", "type(@)", "to_string(@)", "to_array(@)", "merge(@, `{\"a\": 9, \"new\": []}`)", f"not_null({k}, {k2})",
                  f"{k} || {k2}", f"{k} && {k2}", f"{k} == {k2}", f"{k} < {k2}", f"[{k}, {k2}]", f"!{k}"]
        elif isinstance(v, list):
            k = self.pick(v)
            el = r.choice(v) if v else None
            out += [f"{e}[{r.randint(-3, 4)}]", f"{e}[*]", f"{e}[*]", f"{e}[]", f"{e}[{n()}:{n()}]", f"{e}[{n()}:{n()}:{r.choice([1, 2, -1, -2, 3])}]"]
            out += [f"{e}[?{self.cond(el)}]"] * 3 + [f"{e}[*].{k}", f"{e}[].{k}"] * (2 if isinstance(el, dict) else 0)
            fs = ["length(@)", "reverse(@)", "to_string(@)", "sort(@)", "max(@)", "min(@)", "sum(@)", "avg(@)", "join(', ', @)", f"contains(@, {self.lit(el)})",
                  "map(&to_string(@), @)", "map(&to_number(@), @)", "map(&type(@), @)", "[0]", "[]"]
            if isinstance(el, dict):
                fs += [f"sort_by(@, &{k})", f"sort_by(@, &{k})[*].{k}", f"max_by(@, &{k})", f"min_by(@, &{k})", f"map(&{k}, @)", f"[*].{{k: {k}, t: type({k})}}"]
        elif isinstance(v, str):
            fs = ["length(@)", "reverse(@)", "to_number(@)", "to_string(@)", "to_array(@)", f"starts_with(@, {self.lit(v[:1])})", f"ends_with(@, {self.lit(v[-1:])})",
                  f"contains(@, {self.lit(r.choice(STRS))})", f"@ == {self.lit(v)}", f"@ < {self.lit(r.choice(STRS))}", f"join(@, `[\"p\", \"q\"]`)"]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            fs = ["abs(@)", "ceil(@)", "floor(@)", "to_string(@)", "to_number(@)", f"@ >= {self.lit(r.choice(NUMS))}", f"sum([@, {self.lit(r.choice(NUMS))}])", f"avg([@, {self.lit(r.choice(NUMS))}])"]
        else:
            fs = ["type(@)", "!@", "to_string(@)", f"@ || {self.lit()}", f"not_null(@, {self.lit()})", "to_array(@)"]
        if r.random() < .06:  # any function on any value: mostly type errors
            fs = [f"{r.choice(['abs', 'avg', 'keys', 'length', 'max', 'sort', 'sum', 'ceil', 'reverse', 'values', 'min', 'floor', 'nope'])}(@)"]
        f = r.choice(fs)
        if inside and "(@" in f and r.random() < .5 and f.startswith(("length", "type", "to_", "keys", "values", "abs", "ceil", "floor", "reverse")):
            return f"{e}.{f}", True
        s = r.choice(out) if out and r.random() < .68 else f"{e} | {f}"
        return s, (inside or "[*]" in s or "[?" in s or "[]" in s or ".*" in s or ":" in s) and " | " not in s[len(e):]

    def case(self, i):
        r = self.r
        data = self.value(4)
        while not data or not isinstance(data, (dict, list)):
            data = self.value(4)
        e, v, inside = "@", data, False
        for _ in range(r.randint(1, 6)):
            e2, inside2 = self.step(e, v, inside)
            try:
                v2 = jmespath.search(e2, data)
            except Exception:  # an error is a good last step
                e = e2
                break
            if v2 is None and r.random() < .7:
                continue
            e, inside, v = e2, inside2, v2
            if inside:
                v = next((x for x in v if x is not None), None) if isinstance(v, list) else v
        if e.startswith("@.") and r.random() < .9 or e.startswith("@["):
            e = e[1:].lstrip(".")
        k, cat, args = r.random(), "random search", None
        if k < .12:
            e, cat = self.damage(e), "random damaged"
        text = json.dumps(data, ensure_ascii=r.random() < .3, indent=r.choice([None, None, 1]))
        if k > .85:
            return {"cat": "random ast", "args": ["--ast", e], "stdin": ""}
        if k > .75:
            return {"cat": cat, "args": r.choice([["-f", "in.json", e], [e, "--filename=in.json"]]), "stdin": "", "files": {"in.json": text}}
        return {"cat": cat, "args": [e], "stdin": text}

    def damage(self, e):
        r = self.r
        for _ in range(r.randint(1, 2)):
            i = r.randrange(len(e) + 1)
            e = r.choice([e[:i] + e[i + 1:], e[:i] + r.choice(list(".,:[](){}@&|!=<>`'\"*-0a \\é")) + e[i:], e[:i], e[:i] + e[i + 1:i + 2] + e[i:i + 1] + e[i + 2:]])
        return e


def cases(seed, count):
    g = Gen(seed)
    return [g.case(i) for i in range(count)]


if __name__ == "__main__":
    for c in cases(int(sys.argv[1]), int(sys.argv[2])):
        print(c["cat"], c["args"])
