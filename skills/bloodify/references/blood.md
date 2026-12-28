# Writing Blood for a port

Blood is young and changes between versions, so code remembered from elsewhere is often wrong. The code here
compiles on Blood 0.0.25. For anything else, ask the installed compiler:

| Question | Command |
|---|---|
| Topics, or one topic | `bloodify blood -- guide list`, `bloodify blood -- guide language` |
| Everyday library on one page | `bloodify blood -- guide std` |
| Exact signatures in a module | `bloodify blood -- map --sig 'std.text.*'` (run it inside the package) |
| What one function does | `bloodify blood -- show --docs std.text.split` |

Useful topics: `language`, `std`, `ownership`, `effects`, `testing`, `traps`, `packages`.

## Layout and commands

A package is a folder with `package.blood` and `.blood` files. No imports and no file registration: every
file starts with a `namespace`, and everything is reached by its full path.

```blood-manifest
Package {
    name: "tally"
    entry: "tally.main"
}
```

```
port/
  package.blood
  main.blood          namespace tally        args, files, exit codes
  words.blood         namespace tally.words  one unit of the original
  words_tests.blood   namespace tally.words  its tests
```

Write `package.blood` first: `map` and the commands below need it. Run them inside the package folder:

```sh
bloodify blood -- check             # types and ownership; read the first error first
bloodify blood -- test              # test blocks
bloodify blood -- build -o out      # the program: ./out
```

Keep output building in functions that take and return values, and touch files and stdin only near `main`.
It makes the port testable and keeps the `needs` clauses short.

## A complete command-line app

Counts words: `tally [--top N] FILE|-`. It shows args, stdin, files, stderr and exit codes.

```blood
namespace tally

pub struct Row { word: str, count: u64 }
pub struct Reply { code: u8, out: str = "", err: str = "" }

/// Words by count, largest first. Equal counts keep the order they first appeared in.
pub fn tally(text: str) -> Vec<Row> {
    let seen: Map<str, u64> = Map.new()
    for line in text.lines() {
        for word in line.split_whitespace() {
            let n = seen.lookup(word) ?? 0
            seen.insert(word.clone(), n + 1)
        }
    }
    let rows: Vec<Row> = []
    for word in seen.keys_view() {
        rows.push(Row { word: word.clone(), count: seen.lookup(word) ?? 0 })
    }
    rows.sort_by({ (a: Row, b: Row) -> Ordering => b.count.cmp(a.count) })
    rows
}

fn read_input(path: str) -> str needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed } {
    if path != "-" { return std.sys.Fs.read_text(path)? }
    std.sys.Stdio.read_all_bytes(std.u64.MAX)?.to_str()?
}

fn usage() -> Reply { Reply { code: 2, err: "usage: tally [--top N] FILE|-" } }

fn run(args: Vec<str>) -> Reply needs { std.sys.Fs, std.sys.Stdio } {
    let top = std.u64.MAX
    let path = ""
    let i: u64 = 0
    while i < args.len() {
        if args[i] == "--top" {
            i += 1
            if i == args.len() { return usage() }
            top = try { std.num.parse_u64(args[i])? } catch {
                std.Malformed { .. } => return usage(),
                std.Overflow { .. } => return usage(),
            }
        } else if path.is_empty() {
            path = args[i].clone()
        } else {
            return usage()
        }
        i += 1
    }
    if path.is_empty() { return usage() }
    let text = try { read_input(path)? } catch {
        std.sys.IoError { kind, .. } => {
            let why = if kind is .NotFound { "no such file" } else { "cannot read" }
            return Reply { code: 1, err: "tally: $why: $path" }
        }
        std.Malformed { .. } => return Reply { code: 1, err: "tally: not UTF-8: $path" },
    }
    let out = ""
    let left = top
    for row in tally(text) {
        if left == 0 { break }
        left -= 1
        out.push("${row.count} ${row.word}\n")
    }
    Reply { code: 0, out }
}

pub fn main() -> u8 {
    provide { std.sys.Host } {
        let r = run(std.os.args())
        try { std.sys.Stdio.write_out(r.out)? } catch { std.sys.IoError { .. } => return 1 }
        if !r.err.is_empty() { std.sys.Stdio.eprintln(r.err) }
        r.code
    }
}

test "largest first, ties in order of appearance" {
    let rows = tally("b a\na c")
    assert rows[0].word == "a" && rows[0].count == 2
    assert rows[1].word == "b" && rows[2].word == "c"
}
```

- `std.os.args()` does not include the program name: the first argument is `[0]`.
- `let xs = [1i64]` makes an array of fixed size, which has no `push`. For a list that grows, write
  `let xs: Vec<i64> = [1]`.
- The value `main` returns is the exit code. `write_out` adds no newline; `eprintln` does.
- `provide { std.sys.Host }` supplies files, stdin, environment and clock. Do it once, in `main`.
- Collecting all output and writing it at the end is simplest. If the original prints some lines and then
  fails, keep those lines in `out` too.

## Strings and slices

For bytes, `s.byte(i)` reads one and `std.bytes.of_str(s)` gives them all. `std.sys.Stdio.read_all_bytes`
returns a `std.bytes.Bytes` and `std.sys.Fs.read` a `Vec<u8>`; `.view_of()` turns either into the same slice.

`str` is UTF-8 bytes. `.len()`, `s[a..b]` and `.find()` count bytes. A slice that cuts a character in half
traps, so slice only at positions that came from `find` or from characters you know are ASCII.

```blood
/// The text on each side of the first `sep`.
fn split_once(s: str, sep: str) -> Option<(str, str)> {
    let at = try { s.find(sep)? } catch { NotFound { .. } => return .None }
    .Some((s[0..at].clone(), s[at + sep.len()..s.len()].clone()))
}

fn char_count(s: str) -> u64 {
    let n: u64 = 0
    for _c: u32 in s.chars() { n += 1 }
    n
}

fn pad_right(s: str, width: u64) -> str {
    let out = s.clone()
    let n = char_count(s)
    while n < width { out.push(" "); n += 1 }
    out
}

test "strings" {
    let .Some((key, value)) = split_once("name=Zoë=x", "=") else { assert false; return }
    assert key == "name" && value == "Zoë=x"
    assert "Zoë".len() == 4 && char_count("Zoë") == 3
    assert pad_right("Zoë", 5) == "Zoë  "
    let n: u64 = 2
    assert "$key has ${n + 1}" == "name has 3"
    assert std.text.join(["a", "b"], ", ") == "a, b"
    let built = ""
    for c: u32 in "a-b".chars() { built.push_scalar(if c == 45 { 95 } else { c }) }
    assert built == "a_b"
}
```

`+` does not join strings: use `"$a$b"` or `out.push(text)`. A literal dollar sign is `$$`.
`s[a..b]` borrows; add `.clone()` to store or return it.

## Numbers

A literal needs a type from its context: `let n: u64 = 0` or `0u64`. There is no `as`; convert with
`x.to_u64()`, `x.to_i64()`, `x.to_f64()`. These casts do not check the range, so check it first.
`+ - *` trap on overflow (exit code 101), including `u64` going below zero.

```blood
fn parse_port(s: str) -> Option<u64> {
    let n = try { std.num.parse_u64(s)? } catch {
        std.Malformed { .. } => return .None,
        std.Overflow { .. } => return .None,
    }
    if n >= 1 && n <= 65535 { .Some(n) } else { .None }
}

fn mean(xs: Vec<i64>) -> f64 {
    let sum: i64 = 0
    for x in xs { sum += x }
    sum.to_f64() / xs.len().to_f64()
}

test "numbers" {
    assert parse_port("80") is .Some(80)
    assert parse_port("0") is .None
    assert parse_port("99999999999999999999") is .None
    assert std.text.fmt_f64_fixed(mean([1, 2, 2]), 3) == "1.667"
    let a: i64 = -7
    assert a / 2 == -3 && a % 2 == -1
    assert a.div_floor(2) == -4
}
```

## Big integers

Use `std.bigint.BigInt` wherever the original's integers have no limit (Python, Ruby) and the input can be
large. Operators do not work on it; call the methods.

```blood
fn factorial(n: u64) -> std.bigint.BigInt {
    let out = std.bigint.BigInt.one()
    for i in 1..=n { out = out.mul(std.bigint.BigInt.from_u64(i)) }
    out
}

fn half(text: str) -> Option<str> {
    let n = try { std.bigint.BigInt.parse(text)? } catch { std.Malformed { .. } => return .None }
    let two = std.bigint.BigInt.from_u64(2)
    let q = n.div(two) ?? std.bigint.BigInt.zero()
    .Some(q.to_str())
}

test "big integers" {
    assert factorial(25).to_str() == "15511210043330985984000000"
    assert half("-36893488147419103233") is .Some("-18446744073709551616")
    assert half("12x") is .None
}
```

Also `.add .sub .neg .abs .rem .pow(u32) .cmp .is_neg() .is_zero() .to_u64_checked()`. For exact decimals,
keep a `BigInt` of the smallest unit plus the number of decimal places; never go through `f64`.
`BigInt.parse` also accepts `0x5`, `0b11` and `0o7`: check that the text is digits before you call it.

## Collections

`Vec`, `Map`, `Set` and `Option` need no prefix.

```blood
struct Visit { page: str, ms: u64 }

fn slowest(visits: Vec<Visit>) -> Map<str, u64> {
    let worst: Map<str, u64> = Map.new()
    for v in visits {
        let old = worst.lookup(v.page) ?? 0
        if v.ms > old { worst.insert(v.page.clone(), v.ms) }
    }
    worst
}

test "collections" {
    let visits: Vec<Visit> = [Visit { page: "/b", ms: 5 }, Visit { page: "/a", ms: 7 }, Visit { page: "/b", ms: 9 }]
    let worst = slowest(visits)
    assert worst.len() == 2 && worst.lookup("/b") is .Some(9)
    assert worst.keys_view()[0] == "/b"
    for v in mut visits { v.ms += 1 }
    visits[0].ms = 100
    assert visits[0].ms == 100 && visits[1].ms == 8
    let fast = [v.page.clone() for v in visits if v.ms < 50]
    assert fast.len() == 2
    let seen: Set<str> = Set.new()
    assert seen.insert("x") && !seen.insert("x")
}
```

- `v[i]` traps when `i` is out of range. `v.get_view(i)` gives an `Option`.
- A `Map` keeps insertion order until `.remove(k)`, which moves the last entry into the gap. Use
  `.shift_remove(k)` where order matters.

## Errors

A function lists what it can fail with. `?` passes a failure up, `??` gives a default, `try`/`catch`
handles it. There are no exceptions to forget: the compiler refuses an unhandled failure.

```blood
pub enum ConfigError { Missing { key: str }, BadLine { n: u64 } }

fn setting(text: str, key: str) -> str fails { ConfigError } {
    let n: u64 = 0
    for line in text.lines() {
        n += 1
        if line.trim().is_empty() { continue }
        let parts = line.split("=")
        if parts.len() != 2 { fail ConfigError.BadLine { n } }
        if parts[0].trim() == key { return parts[1].trim() }
    }
    fail ConfigError.Missing { key: key.clone() }
}

fn describe(text: str, key: str) -> str {
    try { setting(text, key)? } catch {
        ConfigError.Missing { key } => "missing $key",
        ConfigError.BadLine { n } => "line $n is not key=value",
    }
}

test "errors" {
    assert describe("a = 1\nb = 2", "b") == "2"
    assert describe("a = 1", "z") == "missing z"
    assert describe("a = 1\noops", "z") == "line 2 is not key=value"
}
```

## JSON

`std.json.encode` of a struct writes compact JSON with keys in field order. If the original's layout
differs (spaces after `:` and `,`, sorted keys, `\u` escapes), build the text yourself and use
`std.json.encode(s)` for each string. For JSON as Python writes it, copy `helpers/pyjson.blood` (see SKILL.md).

```blood
@derive(std.Json) struct Point { x: i64, label: str }

fn spaced(p: Point) -> str {
    let label = std.json.encode(p.label)
    "{\"x\": ${p.x}, \"label\": $label}"
}

fn read_point(text: str) -> Option<Point> {
    try { .Some(std.json.decode<Point>(text)?) } catch { std.json.Bad { .. } => .None }
}

test "json" {
    let p = Point { x: -3, label: "a \"b\"\n" }
    assert std.json.encode(p) == r#"{"x":-3,"label":"a \"b\"\n"}"#
    assert spaced(p) == r#"{"x": -3, "label": "a \"b\"\n"}"#
    let .Some(q) = read_point(r#"{"label": "é", "x": 4}"#) else { assert false; return }
    assert q.x == 4 && q.label == "é"
    assert read_point("{") is .None
}
```

## Sorting

`.sort()` and `.sort_by(...)` keep the order of equal items. Strings compare by UTF-8 bytes, which is the
same order as by code point. For several keys, compare one at a time.

```blood
struct Song { title: str, year: u64 }

/// Newest first, then by title without regard to case.
fn before(a: Song, b: Song) -> Ordering {
    if a.year != b.year { return b.year.cmp(a.year) }
    std.text.lower(a.title).cmp(std.text.lower(b.title))
}

test "sorting" {
    let songs: Vec<Song> = [
        Song { title: "beta", year: 1999 },
        Song { title: "Alpha", year: 1999 },
        Song { title: "gamma", year: 2005 },
    ]
    songs.sort_by({ (a: Song, b: Song) -> Ordering => before(a, b) })
    assert std.text.join([s.title.clone() for s in songs], " ") == "gamma Alpha beta"
}
```

## Files and tests without a disk

`provide { std.sys.MemFs }` gives a test an empty file system in memory.

```blood
fn add_line(path: str, line: str) -> () needs { std.sys.Fs } fails { std.sys.IoError, std.Malformed } {
    let old = if std.sys.Fs.exists(path)? { std.sys.Fs.read_text(path)? } else { "" }
    std.sys.write_text(path, "$old$line\n")?
}

test "files" {
    provide { std.sys.MemFs } {
        add_line("log.txt", "one")?
        add_line("log.txt", "two")?
        assert std.sys.Fs.read_text("log.txt")? == "one\ntwo\n"
    }
}
```

`Fs.read(path)` gives raw bytes (`Vec<u8>`) for input that may not be UTF-8.

## Mistakes agents make

| Wrong | Right |
|---|---|
| `let mut x = 0;` | `let x: u64 = 0` (always mutable; no `;` at the end) |
| `Some(x)`, `Ok(x)`, `None` | `.Some(x)`, `.Ok(x)`, `.None` |
| `std::text::join`, `import`, `use` | `std.text.join`, always the full path |
| `x as u64` | `x.to_u64()` |
| `a + b` on strings | `"$a$b"` |
| `"$row.name"` (prints `row`, then `.name`) | `"${row.name}"` |
| `s.len`, `v.length` | `s.len()`, `v.len()` |
| `\|x\| x.ok` | `{ x => x.ok }` |
| `fn f() fails { E } -> T` | `fn f() -> T needs { S } fails { E }` |
| passing a value a function wants to keep | `f(move x)`, or `f(x.clone())` |
| changing a parameter in place | declare it `mut xs: Vec<u64>` and call `f(mut xs)` |
| `/* comment */` | `//` or `///` |
| `test "report"` next to `fn report` (`duplicate_definition`) | `test "report output"`: tests and functions share names |
| `args[1]` for the first argument | `args[0]` |
| `u64` for a value that can go below zero | `i64` or `BigInt` |
| a saved closure that uses local variables | pass it inline at the call, or write a named `fn` |

When an error is unclear, fix the first one and run `check` again: later ones are often caused by it.

## Packages

The standard library covers most command-line apps, and it is built in. Blood's own packages (`csv`,
`regex`, `decimal`, `toml`, `yaml` and more, listed by `bloodify blood -- guide packages`) are downloaded
by `bloodify blood -- pkg add NAME`, which adds it to `package.blood` and `package.lock`. In Docker only `pkg add`,
`fetch`, `lock` and `update` have a network. On another computer, run `pkg fetch` before `check`. Without a network,
copy a helper (see SKILL.md) or write the small part you need. A package also has its own rules for odd input,
which may not be the original's; check it on real cases like any other code.
