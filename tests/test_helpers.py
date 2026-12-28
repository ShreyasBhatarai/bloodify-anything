"""python3 tests/test_helpers.py [NAME...]

Compares the Blood files in skills/bloodify/helpers with the Python they copy, on thousands of generated
inputs with a fixed seed and on hand-picked ones. Needs Python 3.14, the version the helpers match, and is
skipped without it or if `bloodify setup` has not been run. NAME (such as json) runs only that helper's inputs.
"""
import base64
import csv
import decimal
import glob
import io
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from bloodify import toolchain

HELPERS = os.path.join(ROOT, "skills", "bloodify", "helpers")


# --- json

CHARS = list("abz09 _/<&\"\\\n\r\t\b\f\0\x01\x1f\x7f\x80\x9féßЖ中\u2028\ud7ff\ue000\ufeff\uffff😀\U0010ffff")
PRIVATE = "\U0010d800"  # stands for a lone surrogate in the helper, so it refuses the real one


def some_text(rng):
    return "".join(rng.choice(CHARS) for _ in range(rng.choice((0, 1, 1, 2, 3, 8, 30))))


def some_float(rng):
    kind = rng.randrange(4)
    if kind == 0:
        return struct.unpack("<d", rng.randbytes(8))[0]  # any double, also NaN and infinity
    if kind == 1:
        return rng.randrange(-10**6, 10**6) / 10 ** rng.randrange(8)
    if kind == 2:
        return float("%d.%de%d" % (rng.randrange(10), rng.randrange(10**rng.randrange(1, 18)), rng.randrange(-8, 20)))
    return rng.choice((1, -1)) * 10.0 ** rng.randrange(-330, 309)


def json_string(rng, text):
    """JSON for a string, with each character written plainly or as an escape."""
    out = []
    for c in text:
        how = rng.randrange(4)
        if how == 0 or c < " " or c in "\"\\":
            out.append(json.dumps(c)[1:-1])
        elif how == 1 and c <= "\uffff":
            out.append(("\\u%04x" if rng.random() < .5 else "\\u%04X") % ord(c))
        else:
            out.append(c)
    if rng.random() < .1:
        out.insert(rng.randrange(len(out) + 1), "\\u%04x" % rng.randrange(0xd800, 0xe000))
    if rng.random() < .1:
        out.append("\\/")
    return '"%s"' % "".join(out)


def json_doc(rng, depth=0):
    space = rng.choice(("", "", "", " ", "\n", "\t", "\r\n  "))
    kind = rng.randrange(6 if depth < 4 else 4)
    if kind == 0:
        text = rng.choice(("null", "true", "false", "NaN", "Infinity", "-Infinity", "-0", "0", "-0.0", "0e5", "1E+2"))
    elif kind == 1:
        text = str(rng.randrange(-10**rng.choice((1, 3, 20, 60)), 10**rng.choice((1, 3, 20, 60))))
    elif kind == 2:
        text = rng.choice(("%s", "%r", "%.3f", "%.25e", "%.17g", "%E")) % some_float(rng)
        text = {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity", "NAN": "NaN", "INF": "Infinity",
                "-INF": "-Infinity"}.get(text, text)
    elif kind == 3:
        text = json_string(rng, some_text(rng))
    elif kind == 4:
        text = "[%s]" % ",".join(json_doc(rng, depth + 1) for _ in range(rng.randrange(5)))
    else:
        keys = [json_string(rng, some_text(rng)) for _ in range(rng.randrange(1, 5))]
        text = "{%s}" % ",".join("%s%s%s:%s" % (space, rng.choice(keys), space, json_doc(rng, depth + 1))
                                 for _ in range(rng.randrange(7)))
    return space + text + space


def damage(rng, text):
    """A few characters removed, added, doubled or swapped."""
    for _ in range(rng.choice((1, 1, 1, 2, 3))):
        i = rng.randrange(len(text) + 1)
        j = min(len(text), i + rng.choice((0, 1, 1, 2, 5)))
        new = rng.choice(("", "", '"', "\\", "\\u", "\\ud83d", "\\x", "{", "}", "[", "]", ",", ":", "-", "+", ".", "e",
                          "0", "1", " ", "\n", "\x0b", "é", "😀", "tru", "nul", "NaN", "\ufeff", text[i:j] * 2, PRIVATE))
        text = text[:i] + new + text[j:]
    return text


JSON_PICKED = [
    "", " ", "\n", "-", "+1", "01", "-01", "1.", ".5", "1.e5", "1e", "1e+", "1E5", "1e5.5", "1e999", "-1e999", "1e-999",
    "0x10", "1_000", "١", "--1", "- 1", "tru", "True", "nullx", "null null", "nan", "Infinit", "-Infinit", "-NaN", "[",
    "]", "{",
    "}", "[1", "[1,", "[1,]", "[1 ,\n ]", "[,1]", "[1,,2]", "[1 2]", "[]]", '{"a"', '{"a":', '{"a":1', '{"a":1,',
    '{"a":1,}',
    '{"a":1 , }', "{a:1}", "{'a':1}", '{"a" 1}', '{"a"::1}', "{1:2}", "{,}", '{"a":1 "b":2}', '{"a":1,"b":2,"a":3}',
    '"', '"a', "'a'",
    '"\\', '"\\"', '"\\a"', '"\\u"', '"\\u12"', '"\\u123', '"\\u1234', '"\\u12G4"', '"\\u+123"', '"\\u00é9"',
    '"\\U0041"',
    '"\\ud83d\\ude00"', '"\\ud83d\\ude00', '"\\ude00\\ud83d"', '"\\ud83d\\ud83d\\ude00"', '"\\ud83d\\u0041"',
    '"\\ud83d\\u00"',
    '"\\ud83dx\\ude00"', '"\\ud83d\\n"', '"\\udbff\\udfff"', '"\\ud800\\udc00"', '"\\uD83D\\uDE00"', '"\n"', '"\t"',
    '"\x7f"', '"\0"',
    '"\\u0000"', "\ufeff1", " \ufeff1", "1\ufeff", "\xa01", "1\x0c", "/**/1", "1 // x",
    '{"\\ue000":1,"\\ud800":2,"\\udfff":3,"😀":4,"a":5}',
    '{"é":1,\n"é":2}\n\nx', "é", '"é" é', "1" * 4300, "-" + "1" * 4300, "1" * 4301, "-" + "9" * 5000,
    "[1,\n" + "1" * 4301 + "]",
    "0." + "1" * 5000, "1" * 400 + ".5", "1" * 5000 + ".5", "[" * 1000 + "]" * 1000, "[" * 1000,
    '{"a":' * 900 + "1" + "}" * 900,
    "[" + "1," * 3000 + "1]", '"%s"' % PRIVATE, "5e-324", "2.4703282292062327e-324", "2.4703282292062328e-324",
    "9007199254740993.0",
    "1.7976931348623157e308", "1.7976931348623159e308", "2.2250738585072011e-308", "0.0001", "0.00001",
    "9999999999999998.0", "1e16",
    "123456789012345678.0", "1e22", "1e23", "5e-5", "0.1e1", "100e-2",
]


def python_json(request):
    text, flags, indent, comma, colon = request[1:]
    if PRIVATE in text and not text.startswith("\ufeff"):
        return "! a private character from U+10D800 to U+10DFFF"
    indent = indent if "i" in flags else None
    if "c" not in flags:
        comma = ", " if indent is None else ","
    try:
        out = json.dumps(json.loads(text), ensure_ascii="a" in flags, sort_keys="s" in flags, indent=indent,
                         separators=(comma, colon))
        out.encode()
    except UnicodeEncodeError:
        return "surrogate"
    except ValueError as error:
        # 3.14.4 calls a whole \uXXXX at the very end invalid. With a space after it, it says
        # what 3.14.11 says without one.
        if str(error).startswith("Invalid \\u") and error.pos == len(text) - 5 and re.search(r"\\u[0-9a-fA-F]{4}\Z", text):
            return python_json([request[0], text + " ", *request[2:]])
        return "! %s" % error
    return "= " + out


def json_requests(rng):
    def style(text):
        flags = "".join(flag for flag in "asic" if rng.random() < .5)
        return ["json", text, flags, rng.choice(("", " ", "  ", "    ", "\t", "--")),
                rng.choice((",", ", ", " ,", ";")),
                rng.choice((": ", ":", " : "))]
    for text in JSON_PICKED:
        yield ["json", text, "a", "", "", ": "]
        yield style(text)
    for _ in range(5000):
        yield style(json_doc(rng))
    for _ in range(9000):
        yield style(damage(rng, json_doc(rng, rng.randrange(4))))
    for _ in range(1000):
        numbers = ",".join(repr(some_float(rng)) for _ in range(20))
        yield style("[%s]" % numbers.replace("nan", "NaN").replace("inf", "Infinity"))


# --- casefold and lower

WORDS = ["Σ", "ΟΔΟΣ", "ΑΣ", "Straße", "İstanbul", "I", "ı", "ǅ", "ŉ", "ﬃ", "ΐ", "Ꭰꭰ", "Ა", "K", "Å", "ſ", "ʰ", "a",
         "A", "Z", "1", "ͅ",
         "\u0301", "\u00ad", "\u200d", "'", "’", ".", ":", "·", "-", " ", "中", "😀", "𐐀", "ẞ", "ß", "É", "e\u0301",
         "\0", "\n"]


def python_case(request):
    kind, text = request
    if kind != "characters":
        return getattr(text, kind)()
    out, sigma = [], []
    for c in map(chr, range(int(text), int(text) + 4096)):
        if "\ud800" <= c <= "\udfff":
            continue
        if c.casefold() != c or c.lower() != c:
            out.append("%s%s/%s " % (c, c.casefold(), c.lower()))
        beside = [c + "Σ", "A" + c + "Σ", "AΣ" + c, "AΣ" + c + "A"]
        sigma.append("%d," % sum(8 >> i for i, s in enumerate(beside) if "ς" in s.lower()))
    return "".join(out + sigma)


def case_requests(rng):
    for start in range(0, 0x110000, 4096):
        yield ["characters", str(start)]
    for _ in range(5000):
        text = "".join(rng.choice(WORDS) if rng.random() < .8 else chr(rng.randrange(0x250)) for _ in range(rng.randrange(12)))
        yield ["casefold", text]
        yield ["lower", text]


# --- decimal and float text

DECIMAL_PICKED = [
    "", " ", "0", "-0", "+0", "00", "0.0", "-0.00", ".", ".5", "5.", "-.5", "+1", "--1", "1 0", " 1 ", "\xa01\u3000",
    "1_0", "_1_", "1__0",
    "_", "1,5", "0x10", "1e", "1e+", "1e5", "1E-5", "1e_5", "e5", "1e5.0", "٣.٥e١", "１２", "²", "Ⅷ", "1\x00",
    "\x1c1\x85", "nan", "NaN", "-nan", "nan0",
    "nan00120", "nan1.0", "snan", "-sNaN5", "n_an", "nane", "inf", "-Inf", "+INFINITY", "infinit", "infinity1",
    "1e999999999999999999",
    "1e1000000000000000000", "10e999999999999999999", "0e999999999999999999", "0e1000000000000000000",
    "0.00e1000000000000000001",
    "1e-1999999999999999997", "1e-1999999999999999998", "0e-1999999999999999998", "1e99999999999999999999999",
    "1e-99999999999999999999999",
    "0.000001", "0.0000001", "0.0000010", "0E+3", "0E-6", "0E-7", "1.0E+3", "123E-10", "9" * 28, "9" * 29,
    "1" * 60 + "." + "1" * 60,
    "1e999999", "9.99e999999", "1e-999999", "1e-1000026", "1.5e-1000026", "1e-1000027", "5e-1000027", "4e-1000027",
    "1e2000000",
]
MODES = ["ROUND_" + name for name in "CEILING DOWN FLOOR HALF_DOWN HALF_EVEN HALF_UP UP".split()]  # as in main.blood
GOOD_SPEC = re.compile(r"((?:.?[<>=^])?)[-+ ]?(0?)\d*([,_]?)(?:\.\d+)?[eEfFgG%]?", re.S)


def some_decimal(rng, power=60):
    kind = rng.randrange(12)
    if kind == 0:
        return rng.choice(DECIMAL_PICKED[:-10] if power < 100 else DECIMAL_PICKED)
    digits = str(rng.randrange(10 ** rng.choice((1, 2, 3, 5, 9, 28, 30, 45))))
    if kind < 4:
        digits += rng.choice(("5", "50", "500", "49", "51", "0", "000", "9999"))
    at = rng.randrange(len(digits) + 1)
    text = rng.choice(("", "", "-", "-", "+")) + digits[:at] + rng.choice((".", ".", "")) + digits[at:]
    if rng.random() < .25:
        text += "%s%d" % (rng.choice("eE"), rng.randrange(-power, power))
    if rng.random() < .03:
        text = damage(rng, text)
    return text


def some_spec(rng):
    if rng.random() < .3:
        return rng.choice(("", ".2f", ",.2f", ".0f", ".1%", ".3g", "8.2f", "08.3f", ">10", "+.1f", ",", "g", "e",
            ".10e", "%", "f"))
    align = rng.choice(("", "", rng.choice("<>=^"), rng.choice("*0 é-") + rng.choice("<>=^")))
    return align + rng.choice(("", "", "+", "-", " ")) + rng.choice(("", "", "", "0")) + rng.choice(("", "", "1", "7",
        "12", "25")) + (
        rng.choice(("", "", ",", "_"))) + rng.choice(("", ".0", ".1", ".2", ".3", ".6", ".15", ".17", ".30")) + (
        rng.choice(("", "f", "e", "g", "F", "E", "G", "%", "x", "d")))


def python_format(value, spec):
    found = GOOD_SPEC.fullmatch(spec)
    if not found or found[2] and found[1] or found[3] and (found[2] or found[1] == "0="):
        return "bad spec"
    return format(value, spec)


def python_decimal(request):
    what, text = request[1:3]
    try:
        x = decimal.Decimal(text)
        if what == "text":
            return str(x)
        if what == "format":
            return python_format(x, request[3])
        y = decimal.Decimal(request[3]) if what in ("add", "sub", "mul", "div", "cmp") else x
        if not x.is_finite() or not y.is_finite():
            return "NaN and Infinity are not supported here"
        if what == "quantize":
            return str(x.quantize(decimal.Decimal((0, (1,), -int(request[3]))), rounding=MODES[int(request[4])]))
        return str({"add": lambda: x + y, "sub": lambda: x - y, "mul": lambda: x * y, "div": lambda: x / y,
                    "neg": lambda: -x, "abs": lambda: abs(x), "normalize": x.normalize,
                    "cmp": lambda: x.compare(y)}[what]())
    except decimal.DecimalException as error:
        return str(error)


def python_float(request):
    what, bits = request[1:3]
    x = struct.unpack("<d", struct.pack("<Q", int(bits)))[0]
    if what == "exact":
        return str(decimal.Decimal(x))
    if what == "round":
        return str(round(x, int(request[3])))
    return python_format(x, request[3])


def decimal_requests(rng):
    def quantize(text, places):
        return ["decimal", "quantize", text, str(places), str(rng.randrange(len(MODES)))]
    for a in DECIMAL_PICKED:
        yield ["decimal", "text", a]
        for what in ("neg", "abs", "normalize"):
            yield ["decimal", what, a]
        for b in ("0", "-0.00", "1", "-3", "1e999999", "1e-1000026", "1" * 30, a):
            for what in ("add", "sub", "mul", "div", "cmp"):
                yield ["decimal", what, a, b]
        for places in (-1000000, -999999, -2, 0, 2, 27, 28, 1000026, 1000027):
            yield quantize(a, places)
    huge = re.compile(r"e[-+]?\d{4}", re.I)  # "f" would write that many zeros: Python runs out of memory as well
    for a in DECIMAL_PICKED:
        if not huge.search(a):
            for spec in ("", ".2f", "e", ".2e", ".0e", "f", "%", ".3g", ".0g", "012.1f", ",", "0=9", "+^12.4"):
                yield ["decimal", "format", a, spec]
    for _ in range(4000):
        yield ["decimal", "text", some_decimal(rng)]
        yield quantize(some_decimal(rng), rng.randrange(-4, 10))
        text = some_decimal(rng)
        yield ["decimal", "format", "0" if huge.search(text) else text, some_spec(rng)]
    for _ in range(3000):
        digits = str(rng.randrange(10 ** rng.randrange(1, 12)))  # an exact half, or next to one
        yield quantize("%s%s.%s%s" % (rng.choice(("", "-")), rng.randrange(1000), digits,
            rng.choice(("5", "50", "51", "49"))), len(digits))
    for _ in range(8000):
        power = rng.choice((5, 40, 40, 1100000))
        a, b = some_decimal(rng, power), some_decimal(rng, power)
        yield ["decimal", rng.choice(("add", "sub", "mul", "div", "cmp")), a, b if rng.random() < .9 else a]
        yield ["decimal", rng.choice(("neg", "abs", "normalize")), a]


def float_requests(rng):
    def request(what, x, *more):
        return ["float", what, str(struct.unpack("<Q", struct.pack("<d", x))[0])] + list(more)
    picked = [0.0, -0.0, 0.5, 1.5, 2.5, -2.5, 0.125, 0.375, 1e15, 1e16, 1e17, 1e22, 1e23, 1e-4, 1e-5,
        9999999999999998.0, 5e-324, 2.675, 1.005,
              999.995, 0.045, 1e100, 1.7976931348623157e308, 2.2250738585072014e-308, float("inf"), float("-inf"),
              float("nan"), 9.5, 99.95, 0.1]
    for x in picked:
        yield request("exact", x)
        for spec in ("", ".0f", ".1f", ".2f", "f", "e", ".0e", ".1e", "g", ".1g", ".2g", ".1", ".0", ".3", "%", ".0%",
                ",", "09.1f", "+10", "0=9", "E", "G", "F"):
            yield request("format", x, spec)
        for places in range(4):
            yield request("round", x, str(places))
    for _ in range(4000):
        yield request("format", some_float(rng), some_spec(rng))
        yield request("format", rng.randrange(-10**5, 10**5) / 2 ** rng.randrange(1, 8), some_spec(rng))  # exact halves
        yield request("format", some_float(rng), "")
    for _ in range(2000):
        yield request("exact", some_float(rng))
        yield request("round", some_float(rng), str(rng.randrange(8)))
        yield request("round", rng.randrange(-10**6, 10**6) / 1000, "2")


# --- csv

CELLS = ["", "a", "b c", " x", "x ", "é", "中😀", '"', '""', 'a"b', '"q"', ",", "a,b", ";", "\t", "|", "'", "\n", "\r",
    "\r\n", "a\nb", "a\rb", "\0",
         "\\", "1", "-1.5", "\u2028", "\x85", "\x0b", "\x0c", "#", "None", "\ufeff"]
CSV_PICKED = ["", "\n", "\r", "\r\n", "\n\n", "\r\r\n", "\n\r", ",", ",\n", ",,", '"', '""', '"""', '""""', '"a',
    '"a\n', '"a"\n', '"a"b"c",d', '"a" ,b',
              ' "a",b', 'a"b,c', 'a""b', '"a""', '"a"\r', '"a"\rb', 'a\rb', 'a\r\nb', '"a\rb"', '"a\r\nb"\r\n',
              'a,b\r\r\nc', "a\n\r\nb", "x" * 131072,
              "ok\n" + "x" * 131073, '"%s"' % ("x" * 131072), '"%s"' % ("x" * 131073), "é" * 131072 + ",b",
              "é" * 131073]


def python_read(request):
    text, source, delimiter, plain = request[1:]
    newline = {"file": "", "text": None, "stdin": "\n"}[source]  # how Python splits sys.stdin on macOS and Linux
    lines = io.TextIOWrapper(io.BytesIO(text.encode()), encoding="utf-8", newline=newline)
    out = []
    try:
        for row in csv.reader(lines, delimiter=delimiter, quoting=csv.QUOTE_NONE if plain else csv.QUOTE_MINIMAL):
            out.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    except csv.Error as error:
        out.append("! %s" % error)
    return "".join(out)


def python_write(request):
    cells = [(float(x[1:]) if "." in x or "e" in x else int(x[1:])) if x[0] == "#" else x[1:] for x in request[4:]]
    out = io.StringIO(newline="")
    try:
        csv.writer(out, delimiter=request[1], quoting=int(request[2]), lineterminator=request[3]).writerow(cells)
    except csv.Error as error:
        return "! %s" % error
    return out.getvalue()


def csv_requests(rng):
    def setup():
        return [rng.choice(("file", "text", "stdin")), rng.choice(",,,;\t| é"), rng.choice(("", "", "", "plain"))]
    for text in CSV_PICKED:
        for source in ("file", "text", "stdin"):
            yield ["read", text, source, ",", ""]
            yield ["read", text, source, ",", "plain"]
    for _ in range(7000):  # characters that matter, in any order
        yield ["read",
            "".join(rng.choice(('"', '"', ",", ",", "\n", "\r", "\r\n", " ", "a", "b", ";", "\t", "|", "é", "\0"))
                                for _ in range(rng.randrange(1, 25)))] + setup()
    for _ in range(4000):  # whole tables as Python writes them
        out, choice = io.StringIO(newline=""), setup()
        writer = csv.writer(out, delimiter=choice[1], quoting=rng.choice((0, 1)),
            lineterminator=rng.choice(("\n", "\r\n", "\r")))
        for _ in range(rng.randrange(1, 5)):
            writer.writerow([rng.choice(CELLS) for _ in range(rng.randrange(6))])
        yield ["read", out.getvalue()] + choice
    for _ in range(8000):
        cells = ["=" + "".join(rng.choice(CELLS) for _ in range(rng.choice((0, 1, 1, 2, 3)))) if rng.random() < .8
                 else "#" + rng.choice(("0", "-12", "1.5", "-0.0", "1e+16", "%d" % rng.randrange(10**20)))
                 for _ in range(rng.choice((0, 1, 1, 2, 3, 6)))]
        yield ["write", rng.choice(",,,;\t| é-1"), str(rng.choice((0, 0, 1, 2, 3))),
            rng.choice(("\r\n", "\r\n", "\n", "\r", "", "x\n"))] + cells


# --- running

TESTS = {"json": (json_requests, python_json), "case": (case_requests, python_case),
         "decimal": (decimal_requests, python_decimal), "float": (float_requests, python_float),
         "csv": (csv_requests, lambda r: (python_read if r[0] == "read" else python_write)(r))}


def run(argv, seen, requests):
    """The answers of helpers_compare/main.blood. The worker keeps 4 MB of output per case, so each case gets some of the requests."""
    size = 1500
    lines = [{"cmd": [seen], "timeout": 60}]
    for i in range(0, len(requests), size):
        text = "".join(json.dumps(r) + "\n" for r in requests[i:i + size])
        lines.append({"id": str(i), "args": [], "stdin": base64.b64encode(text.encode()).decode(), "files": {}})
    result = subprocess.run(argv, input="".join(json.dumps(x) + "\n" for x in lines).encode(), stdout=subprocess.PIPE)
    answers = []
    for i, line in enumerate(result.stdout.splitlines()):
        case = json.loads(line)
        assert (case["code"], case["timeout"], case["truncated"]) == (0, False, False), (
            "batch %d" % i, case["code"], base64.b64decode(case["err"])[-2000:])
        answers += [json.loads(x) for x in base64.b64decode(case["out"]).splitlines()]
    assert len(answers) == len(requests), (len(answers), len(requests))
    return answers


def main():
    if sys.version_info[:2] != (3, 14):
        print("skipped: the helpers match Python 3.14, and this is %d.%d" % sys.version_info[:2])
        return
    try:
        toolchain._ready()
    except toolchain.ToolchainError as error:
        print("skipped: %s" % error)
        return
    names = sys.argv[1:] or list(TESTS)
    failed = False
    # Under the home folder, because Docker Desktop does not share every temporary folder.
    with tempfile.TemporaryDirectory(dir=toolchain._cache(), prefix="test, ") as folder:
        folder = os.path.realpath(folder)
        for path in glob.glob(os.path.join(HELPERS, "*.blood")) + glob.glob(os.path.join(ROOT, "tests",
                "helpers_compare", "*.blood")):
            shutil.copy(path, folder)
        assert toolchain.blood(["test"], folder) == 0
        assert toolchain.blood(["build", "-o", "compare.bin"], folder) == 0
        for name in names:
            make, original = TESTS[name]
            requests = list(make(random.Random(1)))
            start = time.monotonic()
            answers = run(*toolchain.worker_argv(os.path.join(folder, "compare.bin")), requests)
            wrong = [x for x in zip(requests, map(original, requests), answers) if x[1] != x[2]]
            print("%s: %d inputs, %d match, %d differ (%.0f s)" % (
                name, len(requests), len(requests) - len(wrong), len(wrong), time.monotonic() - start))
            for request, expected, got in wrong[:8]:
                print("  input  %.300r\n  Python %.300r\n  Blood  %.300r" % (request, expected, got))
            failed = failed or bool(wrong)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
