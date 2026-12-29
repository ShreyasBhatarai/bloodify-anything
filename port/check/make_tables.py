"""Writes unicode_tables.blood and normal_tables.blood from this Python's own Unicode data. Run: python3 check/make_tables.py

The port has to agree with the Python it is compared with, so the tables come from that Python."""
import os
import textwrap
import unicodedata

ALL = [chr(c) for c in range(0x110000)]


def edges(belongs):
    """Where membership changes: a character belongs if an odd number of edges are at or below it."""
    out, was = [], False
    for c in ALL:
        if bool(belongs(c)) != was:
            out.append(ord(c))
            was = not was
    return out


def cased(c):
    return (c + "a").title()[-1] == "a"


def ignorable(c):
    """Skipped when Python looks for the end of a word, to choose between σ and ς."""
    return ("a" + c + "Σ").lower()[-1] == "ς" and ("!" + c + "Σ").lower()[-1] == "σ"


def runs(change):
    """(first, last, step, delta) for characters that become one other character."""
    left = {ord(c): ord(change(c)) - ord(c) for c in ALL if change(c) != c and len(change(c)) == 1}
    out = []
    while left:
        lo = min(left)
        delta = left.pop(lo)
        step = 1 if left.get(lo + 1) == delta else 2 if lo + 1 not in left and left.get(lo + 2) == delta else 1
        hi = lo
        while left.get(hi + step) == delta and (step == 1 or hi + 1 not in left):
            hi += step
            del left[hi]
        out += [lo, hi, step, delta]
    return out


def numbers(name, about, values, kind="u32"):
    body = textwrap.fill(", ".join(map(str, values)), 116, initial_indent="    ", subsequent_indent="    ")
    return f"/// {about}\npub const {name}: [{kind}; {len(values)}] = [\n{body},\n]\n"


def pairs(name, about, entries):
    quoted = [f'({ord(c)}, "' + "".join(f"\\u{{{ord(x):x}}}" for x in s) + '")' for c, s in entries]
    body = textwrap.fill(", ".join(quoted), 116, initial_indent="        ", subsequent_indent="        ",
                         break_on_hyphens=False)
    return f"/// {about}\npub fn {name}() -> Vec<(u32, str)> {{\n    [\n{body},\n    ]\n}}\n"


def literal(s):
    """Text for a Blood string. Marks and letters stay readable; blanks and invisible characters do not hide."""
    return "".join("\\" + c if c in '"\\' else "$$" if c == "$" else f"\\u{{{ord(c):x}}}"
                   if c != " " and unicodedata.category(c)[0] in "ZC" else c for c in s)


def decompositions():
    """Lines of entries: a character, the length of its form (0 to 9, then a to z), and the form."""
    lines = [""]
    for c in ALL:
        form = unicodedata.normalize("NFKD", c)
        if form != c and not 0xAC00 <= ord(c) <= 0xD7A3:  # Hangul has a rule instead
            entry = literal(c) + "0123456789abcdefghijklmnopqrstuvwxyz"[len(form)] + literal(form)
            if len(lines[-1]) + len(entry) > 104:
                lines.append("")
            lines[-1] += entry
    return "    [\n" + "".join(f'        "{x}",\n' for x in lines) + "    ]"


def classes():
    """(first, last, class) for characters that combine with the one before."""
    out = []
    for c in ALL:
        n = unicodedata.combining(c)
        if n and out and out[-2] == ord(c) - 1 and out[-1] == n:
            out[-2] = ord(c)
        elif n:
            out += [ord(c), ord(c), n]
    return out


several = [(c, c.upper()) for c in ALL if len(c.upper()) > 1]
titles = [(c, c.title()) for c in ALL if c.title() != c.upper()]
made = f"// Made by check/make_tables.py from Python's Unicode {unicodedata.unidata_version} data. Do not edit.\n"
parts = [
    made + "namespace bloodify.unicode\n",
    numbers("ALNUM", "`str.isalnum`: letters and numbers of every script.", edges(str.isalnum)),
    numbers("NUMBERS", "`str.isalnum` without `str.isalpha`.", edges(lambda c: c.isalnum() and not c.isalpha())),
    numbers("DECIMALS", "`str.isdecimal`, which is `\\d` in a pattern.", edges(str.isdecimal)),
    numbers("PRINTABLE", "`str.isprintable`.", edges(str.isprintable)),
    numbers("CASED", "Characters after which `str.title` writes small letters.", edges(cased)),
    numbers("IGNORABLE", "Characters skipped when looking for the end of a word.", edges(ignorable)),
    numbers("UPPER", "first, last, step and change, for each run of characters.", runs(str.upper), "i64"),
    numbers("LOWER", "first, last, step and change, for each run of characters.", runs(str.lower), "i64"),
    pairs("wide_upper", "Characters whose capital form is more than one character.", several),
    pairs("title_forms", "Characters whose title form is not their capital form.", titles),
]
normal = [
    made + "namespace bloodify.normal\n",
    numbers("CLASSES", "first, last and combining class, for each run of characters.", classes()),
    "/// Characters with a decomposition: each one, the length of its form in base 36, and the form.\n"
    "fn decompositions() -> Vec<str> {\n" + decompositions() + "\n}\n",
]
here = os.path.dirname(os.path.abspath(__file__))
for name, content in (("unicode_tables.blood", parts), ("normal_tables.blood", normal)):
    with open(os.path.join(here, "..", name), "w", encoding="utf-8") as f:
        f.write("\n".join(content))
