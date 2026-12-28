"""Seeded variations of recorded cases, with values taken from the original's source.

Only stdin, file contents, and arguments that are neither paths nor flags change (docs/design.md).
"""
import random
import re
import time
from decimal import Decimal

from .project import key, text, untext

NUMBER = re.compile(r"[+-]?(?:\d[\d_]*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
TOKEN = re.compile(r'"(?:[^"]|"")*"|' + NUMBER.pattern + r"|[^\W\d]\w*|\r?\n|[^\S\n]+|.", re.S)
# Text a program could take for a place outside its folder. A variant may only repeat recorded ones.
# The second lookbehind keeps a long word from being scanned again from each of its characters.
OUTSIDE = re.compile(r"(?<![\w./~])[/~][\w.\-/]*|(?<![\w.\-/])[\w.\-/]*\.\.[\w.\-/]*")

# Tried most: programs in different languages disagree here more than anywhere else.
LIKELY = ["-0", "0", "-1", "-0.0", "1.005", "2.5"]
INTS = ["0", "-0", "1", "-1", "+5", "007", "00", "-00", "1_000", "10", "2147483648", "-2147483649",
        "9007199254740993", "9223372036854775808", "99999999999999999999", "٣", "１"]
DECIMALS = ["-0", "-0.0", "-0.00", "0.0", "+0.0", "-0.001", "-0.004", "0.005", "1.005", "2.675", "0.125", "0.5",
            "1.5", "2.5", "-2.5", ".5", "5.", "0.1", "1e3", "1E-7", "1e16", "1e400", "1e-400", "123456789.987654321"]
NOT_NUMBERS = ["", " ", "nan", "NaN", "-nan", "inf", "-Infinity", "--1", "1.2.3", "1,5", "0x10", "_1", "1__0", "x", " 3 "]
WORDS = ["", " ", "a", "A", "ß", "SS", "Straße", "É", "é", "e\u0301", "İ", "ı", "ﬁ", "ς", "🙂", "👩‍👧", "चिया", "漢字", "\t",
         "\u00a0", "\u2028", "\x85", "\x1c", "\x7f", "\ufeff", "\\", '"', '""', "'", "null", "true", "0", "a b", "x" * 70]

# A quoted string on one line, or a number that is not part of a name, as most languages write them.
# A ' after two letters is an apostrophe, as in don't.
LITERAL = re.compile(r""""((?:[^"\\\n]|\\.)*)"|(?<!\w\w)'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\\n]|\\.)*)`"""
                     r"|(?<![\w.])(\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d\d?)?)[fFlLuUdD]{0,3}(?![\w.])")
LITERALS = 1000  # strings, and numbers, kept from the source
LONGEST = 30  # characters; longer strings are nearly always messages


def is_number(s):
    return bool(NUMBER.fullmatch(s))


def is_flag(arg):
    return arg.startswith("-") and not is_number(arg)


def is_path(arg, files):
    return (arg in files or "/" in arg or "\\" in arg or arg.startswith(("~", ".."))
            or (bool(re.search(r"\.\w{1,8}$", arg)) and not is_number(arg)))


def tokens(s):
    return TOKEN.findall(s)


def outside(s):
    return set(OUTSIDE.findall(s))


def literals(source):
    """(numbers with their neighbours, strings) in a program's source. Strings that could be a path, a
    file name or a flag are left out, and so are templates."""
    numbers, strings = {}, {}
    for *quoted, number in LITERAL.findall(source):
        s = re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m[1], m[1]), "".join(quoted))
        number = number or s
        if re.fullmatch(r"\d[\d_]*(\.\d+)?([eE][+-]?\d\d?)?", number, re.A) and len(number) <= LONGEST:
            n = Decimal(number)
            step = Decimal(1).scaleb(min(0, n.as_tuple().exponent))  # 1 in the last digit
            if len(numbers) < 3 * LITERALS:
                numbers.update(dict.fromkeys(format(x, "f") for x in (n - step, n, n + step)))
        elif (0 < len(s) <= LONGEST and "{" not in s and len(strings) < LITERALS and not outside(s) and not is_flag(s)
              and not is_path(s.replace("/", ""), ())):
            strings[s] = None
    return list(numbers), list(strings)


class Varier:
    def __init__(self, cases, seed, source=""):
        self.r = random.Random(seed)
        self.cases = cases
        texts = [t for c in cases for t in map(text, [c["stdin"], *c["files"].values()]) if t]
        self.lines = sorted({line for t in texts for line in t.splitlines(True)})
        words = {t for s in texts for t in tokens(s) if len(t) < 200}
        self.numbers = sorted(filter(is_number, words))
        self.words = sorted(w for w in words if w[0].isalpha() or (w[0] == '"' and len(w) > 2))
        self.near, self.literals = literals(source)
        self.lengths = [int(n) for n in self.near if n.isdigit() and 0 < int(n) <= 200]
        self.args = sorted({a for c in cases for a in self.free_args(c, values=True)})
        self.known = {p for t in texts + self.args for p in outside(t)}
        self.seen = {key(c) for c in cases}
        # Inputs the original accepts reach more of the program than inputs it rejects.
        self.weights = [4 if c["expected"]["code"] == 0 else 1 for c in cases]

    @staticmethod
    def free_args(case, values=False):
        free = [i for i, a in enumerate(case["args"]) if not is_flag(a) and not is_path(a, case["files"])]
        return [case["args"][i] for i in free] if values else free

    def safe(self, s):
        return outside(s) <= self.known

    def safe_arg(self, new, old, files):
        return (self.safe(new) and "\0" not in new and not is_path(new, files)
                and not (is_flag(new) and not (is_number(old) and re.match(r"-[\d.niNI]", new))))

    def next(self):
        """A new case, or None when no new variation can be made."""
        for _ in range(300):
            base = self.r.choices(self.cases, self.weights)[0]
            case = {"args": list(base["args"]), "stdin": base["stdin"], "files": dict(base["files"])}
            # A third only put one likely value in place of one number. The rest get 1 change half
            # of the time, then 2, 3...: most variants stay close to a real input.
            simple = self.r.random() < 0.33
            while True:
                self.change(case, simple)
                if simple or self.r.random() < 0.5:
                    break
            if key(case) not in self.seen:
                self.seen.add(key(case))
                return case
        return None

    def change(self, case, simple=False):
        r = self.r
        free = self.free_args(case)
        sites = [("stdin", None)] * bool(case["stdin"]) + [("files", f) for f in sorted(case["files"])]
        if free and (not sites or r.random() < 0.2):
            i = r.choice(free)
            old = case["args"][i]
            if r.random() < (0.4 if self.near and is_number(old) else 0.7):
                new = r.choice(self.args)
            else:
                # A word of the source could be a command that nobody chose to run, so it is not used here.
                new = self.number(old) if is_number(old) else self.word(old, [])
            if self.safe_arg(new, old, case["files"]):
                case["args"][i] = new
        elif sites:
            site, name = r.choice(sites)
            old = text(case["stdin"] if site == "stdin" else case["files"][name])
            new = self.edit(old, simple)
            if self.safe(new):
                if site == "stdin":
                    case["stdin"] = untext(new)
                else:
                    case["files"][name] = untext(new)

    def number(self, old):
        r = self.r
        if self.near and r.random() < 0.3:
            return r.choice(["", "", "", "-"]) + r.choice(self.near)
        pick = r.random()
        if pick < 0.35:
            return r.choice(LIKELY)
        if pick < 0.5:
            return r.choice(INTS)
        if pick < 0.65:
            return r.choice(DECIMALS)
        if pick < 0.72:
            return r.choice(NOT_NUMBERS)
        if pick < 0.82 and self.numbers:
            return r.choice(self.numbers)
        bare = old.lstrip("+-")
        return r.choice(["-" + bare, "+" + bare, "0" + bare, bare + "0", bare + "5", bare[:-1] or "0",
                         bare[:-1] + r.choice("0123456789"), " " + old, old + " "])

    def word(self, old, literals):
        r = self.r
        if literals and r.random() < 0.3:
            return r.choice(literals)
        if self.lengths and old and r.random() < 0.05:  # as long as a limit in the source
            n = r.choice(self.lengths)
            return (old * n)[:n]
        pick = r.random()
        if pick < 0.35:
            return r.choice(WORDS)
        if pick < 0.6 and self.words:
            return r.choice(self.words)
        i = r.randrange(len(old) + 1)
        return r.choice([old.upper(), old.lower(), old.swapcase(), old.title(), " " + old, old + " ", f'"{old}"',
                         old[:i] + old[i + 1:], old[:i] + r.choice(WORDS) + old[i:]])

    def edit(self, s, simple=False):
        """One change to a text."""
        r = self.r
        if simple:
            parts = tokens(s)
            numbers = [i for i, t in enumerate(parts) if is_number(t)]
            if (self.near or self.literals) and r.random() < 0.6:  # one value of the source, in any place
                spots = numbers + [i for i, t in enumerate(parts) if t[0].isalpha()]
                if spots:
                    i = r.choice(spots)
                    use_number = self.near and (not self.literals or r.random() < (0.7 if i in numbers else 0.1))
                    parts[i] = r.choice(self.near if use_number else self.literals)
                    return "".join(parts)
            if numbers:
                parts[r.choice(numbers)] = r.choice(LIKELY)
                return "".join(parts)
        if not s:
            return "".join(r.choices(self.lines, k=r.randint(1, 3))) if self.lines else r.choice(WORDS + INTS)
        pick = r.random()
        if pick < 0.2:
            return self.edit_lines(s)
        if pick < 0.28:
            return r.choice([s.rstrip("\r\n"), s + "\n", s.replace("\r\n", "\n").replace("\n", "\r\n"),
                             s.replace("\n", "\n\n", 1), "\ufeff" + s, "", s.replace("\r\n", "\n").replace("\n", "\r")])
        parts = tokens(s)
        kinds = {"number": [], "word": [], "other": []}
        for i, t in enumerate(parts):
            kinds["number" if is_number(t) else "word" if t[0].isalpha() or len(t) > 1 and t[0] == '"' else "other"].append(i)
        kind = r.choices(["number", "word", "other"], [6, 3, 1])[0]
        if not kinds[kind]:
            kind = max(kinds, key=lambda k: len(kinds[k]))
        i = r.choice(kinds[kind])
        old = parts[i]
        if kind != "other" and r.random() < 0.15:  # swap two of a kind
            j = r.choice(kinds[kind])
            parts[i], parts[j] = parts[j], old
        elif kind == "number":
            parts[i] = self.number(old)
        elif kind == "word" and old[0] == '"' and r.random() < 0.7:  # keep the quotes
            parts[i] = '"' + self.word(old[1:-1], self.literals).replace('"', '""') + '"'
        elif kind == "word":
            parts[i] = self.word(old, self.literals)
        else:
            parts[i] = r.choice(["", old * 2, " " + old, old + " ", r.choice(parts), old + r.choice(WORDS),
                                 old + r.choice(self.literals or WORDS)])
        return "".join(parts)

    def edit_lines(self, s):
        r = self.r
        lines = s.splitlines(True)
        if not lines[-1].endswith(("\n", "\r")):
            lines[-1] += "\n"
        i, j = r.randrange(len(lines)), r.randrange(len(lines))
        op = r.randrange(5)
        if op == 0:
            lines.insert(j, lines[i])
        elif op == 1:
            del lines[i]
        elif op == 2:
            lines[i], lines[j] = lines[j], lines[i]
        elif op == 3:
            new = r.choice(self.lines or lines)
            lines.insert(i, r.choice(self.literals) + "\n" if self.literals and r.random() < 0.5 else new)
        else:  # first half of one line with the second half of another
            a, b = tokens(lines[i]), tokens(r.choice(self.lines or lines))
            cut = r.randint(0, min(len(a), len(b)))
            lines[i] = "".join(a[:cut] + b[cut:])
        return "".join(lines)


class TimeUp(Exception):
    pass


def shrink(case, failing, safe, until, jobs):
    """Remove, then simplify, parts of the input while it still fails in the same way.

    failing(cases) says for each case whether it does. `jobs` candidates are tried at once and the first
    in order wins, so the result does not depend on speed unless time runs out."""
    def put(site, new):
        if site is None:
            return {**case, "stdin": untext(new)}
        return {**case, "files": {**case["files"], site: untext(new)}}

    def first(site, texts):
        nonlocal case
        if time.monotonic() > until:
            raise TimeUp
        good = [i for i, t in enumerate(texts) if safe(t)]
        for i, bad in zip(good, failing([put(site, texts[i]) for i in good]) if good else []):
            if bad:
                case = put(site, texts[i])
                return i
        return None

    def cut(site, s, split):
        parts = split(s)
        size = len(parts)
        while size:
            i = 0
            while i < len(parts):
                starts = range(i, len(parts), size)[:jobs]
                won = first(site, ["".join(parts[:k] + parts[k + size:]) for k in starts])
                if won is None:
                    i = starts[-1] + size
                else:
                    i = starts[won]
                    del parts[i:i + size]
            size //= 2
        return "".join(parts)

    def simplify(site, s):
        parts = tokens(s)
        for i, t in enumerate(parts):
            plain = "1" if NUMBER.fullmatch(t) else "a" if t[0].isalpha() or len(t) > 2 and t[0] == '"' else t
            if t != plain and not (len(t) == 1 and t.isascii()):
                if first(site, ["".join(parts[:i] + [plain] + parts[i + 1:])]) is not None:
                    parts[i] = plain
        return "".join(parts)

    try:
        before = None
        while before != case:
            before = case
            for site in [None, *case["files"]]:
                s = text(case["stdin"] if site is None else case["files"][site])
                for split in (lambda t: t.splitlines(True), tokens, list):
                    s = cut(site, s, split)
                simplify(site, s)
    except TimeUp:
        pass
    return case
