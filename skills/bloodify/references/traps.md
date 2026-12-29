# Behaviour that changes without an error

Each item here compiles, looks right and prints something different. Read the parts that match the
original's language before planning, and record a case for every one the app can reach.

The Blood results below were seen on versions 0.0.19 and 0.0.25. If yours differs, a five-line program
settles it.

## Printing decimals and floats

| Value | Blood `"$x"` | Python `str` | JavaScript | Go `Println` | Ruby `to_s` |
|---|---|---|---|---|---|
| 1.0 | `1.0` | `1.0` | `1` | `1` | `1.0` |
| 1e16 | `1e16` | `1e+16` | `10000000000000000` | `1e+16` | `1.0e+16` |
| 1e-7 | `1e-7` | `1e-07` | `1e-7` | `1e-07` | `1.0e-07` |
| -0.0 | `-0.0` | `-0.0` | `0` | `-0` | `-0.0` |
| not a number | `NaN` | `nan` | `NaN` | `NaN` | `NaN` |

- **Fixed places.** `std.text.fmt_f64_fixed(x, 2)` rounds exact halves away from zero, like JavaScript's
  `toFixed`. Python's `f"{x:.2f}"`, C, Go and Ruby's `"%.2f"` round exact halves to even: use
  `fmt_f64_fixed_ties_even`. Java's `printf` rounds exact halves up, like `toFixed`. 0.125 gives `0.13` one way and `0.12` the other.
- **Negative zero.** `-0.001` to two places prints `-0.00` in all of these. Decimal types have their own
  rules for the sign of zero, so record cases with zero and with negative numbers.
- **Decimal types** (`decimal.Decimal`, `BigDecimal`, big.js) keep trailing zeros, have a precision limit
  and choose a rounding mode. Do not port them to `f64`. Use `BigInt` plus a scale, and match the mode.
- **Python's rules, ready to copy.** `helpers/pydecimal.blood`, next to this folder, has `Decimal` with all of the
  above, `f"{x:,.2f}"` and similar formats, and `str()` and `round(x, 2)` of a float.
- **Adding floats.** Since 3.12, Python's `sum()` of floats corrects rounding errors as it goes: `sum([0.1] * 10)` is `1.0`,
  but adding one by one, in Blood, older Pythons or a Python loop, gives `0.9999999999999999`.
- **Rounding to a whole number.** Python's `round(2.5)` is 2 (even); Ruby's is 3; JavaScript's
  `Math.round(-2.5)` is -2 (towards positive infinity). Blood's `std.f64.round` goes away from zero and
  `std.f64.round_ties_even` goes to even.

## Reading numbers

`std.num.parse_u64`, `parse_i64` and `parse_f64` refuse spaces, `_` and an empty string. They accept a
leading `+` and leading zeros. `parse_f64` also accepts `nan`, `inf`, `.5`, `1.` and `1e3`.

- Python's `int()` and `float()` trim whitespace and accept `1_000` and digits of other scripts.
  `int()` takes `_` only between digits, but `Decimal()` takes it anywhere, even `_1` and `1__0`. `int()`
  raises an error for text of more than 4,300 digits.
- JavaScript: `Number("")` is 0, `parseInt("12abc")` is 12. Ruby: `"12abc".to_i` is 12, `"abc".to_i` is 0.

## Integers

- **Size.** Blood traps on overflow. Python and Ruby never overflow: use `BigInt` if input can be large. Go,
  Java and C# wrap: use the `wrapping_` functions (`a.wrapping_add(b)`) where the original relies on it.
  JavaScript numbers are doubles: they lose exactness above 2^53, and `|`, `<<` and `>>` cut to 32 bits.
- **Casts.** `x.to_u8()` keeps the low bits, `-1` becomes a huge `u64`, and a float too large for `i64`
  becomes the largest one. None of them trap.
- **Division and modulo.** Blood rounds towards zero, as C, Go, Java and JavaScript do. Python and Ruby
  round down: -7 // 2 is -4 and -7 % 2 is 1.

```blood
/// Python's and Ruby's `//` and `%`.
fn floor_div_mod(a: i64, b: i64) -> (i64, i64) {
    let q = a.div_floor(b)
    (q, a - q * b)
}

test "floor division" {
    assert floor_div_mod(-7, 2) == (-4, 1)
    assert floor_div_mod(7, -2) == (-4, -1)
    assert floor_div_mod(6, 3) == (2, 0)
}
```

- **Dividing by zero** traps for integers. In Python and Ruby it is an error the app may catch and report.
  For floats, Blood gives `inf` or `NaN`, as JavaScript does, where Python raises.

## Text

- **Length and position.** Blood counts UTF-8 bytes, Python and Ruby count code points, and JavaScript, Java
  and C# count UTF-16 units. `"é😀"` is 6, 2 and 3. Padding, truncating and column numbers all depend on it.
- **Slices.** Python and Ruby slices past the end give a shorter string; Blood traps. So does a slice inside
  a character. Negative positions have no meaning in Blood.
- **Case.** `std.text.lower` and `upper` map one character to one. Python, JavaScript and Ruby also expand:
  `"ß".upper()` is `SS`. Python and JavaScript lower a final `Σ` to `ς`; Blood always gives `σ`. Python's
  `casefold` goes further still (`ß` becomes `ss`). Blood's `std.text.fold_char` and `eq_fold` map one character to
  one, so they leave `ß` alone, and their Unicode version (18.0 in Blood 0.0.25) is newer than Python's. For
  `casefold` and `lower` as Python 3.14 has them, copy `helpers/pycase.blood` and `pycase_tables.blood`.
- **Trimming.** `.trim()` removes only space, `\t`, `\n`, `\f` and `\r`. Python's `strip()` and JavaScript's
  `trim()` also remove `\v` and Unicode spaces such as the no-break space; Python adds `\x1c` to `\x1f`. A
  byte-order mark stays when a file is read, and only JavaScript's `trim()` removes it.
  Files with stray no-break spaces are common, so port the original's own rule:

```blood
/// What Python counts as a space. JavaScript has no 0x1c to 0x1f or 0x85, but adds 0xfeff.
fn is_space(c: u32) -> bool {
    (c >= 9 && c <= 13) || (c >= 0x1c && c <= 0x20) || c == 0x85 || c == 0xa0 || c == 0x1680
        || (c >= 0x2000 && c <= 0x200a) || c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000
}

/// Python's `s.split()`.
pub fn words(s: str) -> Vec<str> {
    let out: Vec<str> = []
    let word = ""
    for c: u32 in s.chars() {
        if !is_space(c) {
            word.push_scalar(c)
        } else if !word.is_empty() {
            out.push(word.clone())
            word = ""
        }
    }
    if !word.is_empty() { out.push(word) }
    out
}

test "spaces" {
    let w = words("\u{a0}one \u{1c}two\u{3000}")
    assert w.len() == 2 && w[0] == "one" && w[1] == "two"
    assert words(" \n").len() == 0
}
```

- **Splitting.** `s.split(",")` keeps empty parts, and an empty string gives one empty part, as in Python and
  JavaScript. Ruby drops empty parts at the end. For Python's `split()` and
  Go's `strings.Fields`, `s.split_whitespace()` is close, but knows only the same five
  characters as `.trim()`.
- **Lines.** `.lines()` splits at `\n` and removes a `\r` before it. Python's `splitlines()` also splits at a
  lone `\r`, `\v`, `\f` and some Unicode separators. A Python file opened as text turns `\r\n` and `\r` into
  `\n`; `read_text` in Blood changes nothing. Python's `sys.stdin` differs from a file: on macOS and Linux it
  splits only at `\n` and leaves every `\r` in place.
- **Bytes that are not UTF-8.** `read_text` fails with `std.Malformed`. Python raises, but JavaScript and Go
  carry on, often with `U+FFFD`. A bad byte in an argument has already become `U+FFFD` in `std.os.args()`;
  `std.os.arg_bytes(0)` gives the first argument's bytes unchanged. `std.json.decode` also turns half of a surrogate
  pair, such as `"\udcff"`, into `U+FFFD`.

## Order

- **Maps.** Go's `map` order is random and Python's and Ruby's is insertion order. JavaScript puts keys that
  look like whole numbers first, in ascending order. Blood's `Map` keeps insertion order until `.remove`; use
  `.shift_remove` to keep it. Python's `set` order of strings changes on every run, so an original that
  prints one is unstable: a case cannot prove it.
- **Sorting.** Blood's `.sort()` and `.sort_by()` are stable, like Python's and JavaScript's. Go's
  `sort.Slice` and Ruby's `sort` are not: equal items may come out in an order you cannot predict.
- **Comparing strings.** Blood compares UTF-8 bytes, the same order as Python's code points. JavaScript
  compares UTF-16 units, which differs for emoji. `localeCompare` follows a language and needs its own rules.
  JavaScript's `sort()` with no function sorts numbers as text: 1, 10, 9.
- **Folder listings.** The order depends on the disk. If the original does not sort, its order is not fixed.

## JSON and CSV

For a Python original, copy `helpers/pyjson.blood` or `helpers/pycsv.blood`: they follow all of the Python rules here,
with the same error texts.

- **JSON spacing and keys.** Python's `json.dumps` puts a space after `:` and `,`. JavaScript and Ruby's
  `JSON.generate` do not. Go sorts map keys. Blood writes compact JSON in field order.
- **JSON escapes.** Blood leaves non-ASCII text, `\x7f` and `/` as they are, and writes other control
  characters as `\n`, `\t` or `\u0001`. Python by default writes `\x7f` and non-ASCII as `\u00e9`, and emoji as two
  such codes. Go writes `<`, `>` and `&` as `\u003c`, `\u003e` and `\u0026`.
- **JSON numbers.** Blood writes `1.0` and `null` for `NaN`. JavaScript writes `1` and `null`, Python `1.0`
  and `NaN`, and Go writes `1` and refuses `NaN`.

```blood
/// One string as Python's json.dumps writes it by default.
fn python_json(s: str) -> str {
    let out = std.bytes.Bytes.new()
    std.json.push_str_with(mut out, s, std.json.PutStrOptions { escape_del: true, escape_non_ascii: true })
    out.to_str() ?? ""
}

test "escapes" {
    assert python_json("é/😀\n\u{7f}\u{8}\u{c}") == r#""\u00e9/\ud83d\ude00\n\u007f\b\f""#
}
```

- **CSV reading.** Splitting at commas is not enough: quotes can hold commas, line breaks and doubled quotes,
  and libraries disagree about a quote in the middle of a field, blank lines and spaces after a comma.
  Python's `csv.reader` raises an error for a field over 131,072 characters. A lone `\r` outside quotes ends the row in a
  file opened with `newline=""` or with no `newline`, but is an error when it comes from `sys.stdin`.
- **CSV writing.** Python's `csv.writer` ends lines with `\r\n`, quotes only where needed, and writes a row
  with one empty field as `""`.

## Errors, exit codes and output

- **Exit codes.** An uncaught error is 1 in Python, Node and Ruby and 2 in Go. A wrong option is 2 with
  Python's `argparse`. `sys.exit("text")` prints the text to stderr and exits 1. A Blood trap is 101: if a
  check shows 101, the port has a bug that the original did not have.
- **Tracebacks.** A Python traceback cannot be copied and should not be. Print one clear
  line to stderr and exit with the same code. `check` leaves out stderr for these inputs, and the report
  counts them. List them as a known gap.
- **Library messages.** Text from `argparse`, `json` or the system ("No such file or directory") is part of
  the output. `argparse` changes its wording between versions, and wraps help to the terminal's width.
- **Input that is not UTF-8.** Python on Linux reads such bytes from stdin without an error when the locale is `C.UTF-8` or
  not set, as in most containers, and raises `UnicodeDecodeError` when it is `en_US.UTF-8`, as on a Mac. An original that
  was recorded on a Mac shows only the error. Decide which one the port must follow, and note it.
- **stdout and stderr.** Check which one each message uses, and whether some output appears before the error.
- **Output of programs that the port starts.** `std.sys.argv_command` drops the stdout of the program without a word.
  Set `cmd.stdout = .Capture` before `std.sys.Process.run_status(cmd)` to read it.
- **The last newline.** `print` and `console.log` add one. `write_out` does not.

## Time, randomness and the machine

Dates, time zones, locale, random values, process ids and temporary paths differ between runs. The
original has to be given a fixed value (an option or an environment variable) before a case can prove
anything. If it has none, list that output as not covered.
