---
name: bloodify
description: Convert a whole command-line app from any language to 100% Blood, and check the port against the original on recorded and varied inputs. Use when the user asks to convert, port, rewrite, migrate or translate a project, script or tool to Blood (blood-lang, .blood), to continue such a port, or to check whether a Blood port matches its original.
---

# Bloodify: port a command-line app to Blood

You write the Blood. The `bloodify` command sets up the compiler, records what the original really does,
and compares your port with it. The goal is a program with the same output, errors, exit codes and files,
with no code left in the old language.

If the shell does not find `bloodify`, run it by its full path: `bin/bloodify`, two folders above the one
holding this file.

Run every `bloodify` command from the root of the project being converted, except `bloodify blood`, which
works on the package in the current folder.

## Stop and ask first

Work through the whole port without asking for sign-off at each step. Ask the user only when:

- **The app is not a command-line app.** Servers, GUIs and mobile apps are outside version 1. Say so, and
  offer to port a command-line part if there is one.
- **Running it does something real.** Recording and checking run the original many times, with inputs you did
  not choose. If it deletes or overwrites data outside its own folder, sends messages, takes payments, or
  calls a live service or database, do not record until the user agrees to a safe setup, such as a dry-run
  option or a test account.
- **A dependency has no Blood equivalent** and is too large to write as part of the port. Name it, say what
  uses it, and give the choices.
- **The original looks wrong.** Copy its behaviour, bug included, and tell the user in the report. Ask only
  if copying it would do harm.

## Workflow

If `.bloodify/PROGRESS.md` exists, read it and continue from there.

### 1. Understand the app

Read all of its source, its tests and its README. List every command, option, input (arguments, stdin, files,
environment variables), output, error message and exit code. List the dependencies and what is used from each.
Run it a few times.

### 2. Set up

Run `bloodify setup`. If it fails, show the user its message; it says what to do.

### 3. Record real cases

Record before you write any Blood, so the original decides what is right.

```sh
bloodify record --original "python3 app.py" --case 'summary data.txt' --file data.txt
bloodify record --case 'summary -' --stdin data.txt
bloodify record --inputs cases.jsonl
```

`--original` is needed once, and cannot change after the first case. It must name a script or program by its
path: `python3 -m package` does not work, because each case runs in an empty temporary folder that holds only
the files given with `--file` (repeat it for more). Read the answer that `record` prints: an unexpected "no such
file" means a missing `--file`. A line of `cases.jsonl` is
`{"args":["summary","a.txt"],"stdin":"","files":{"a.txt":"text"}}`; use this form for many cases.

Cover every line of the list from step 1:

- each command and option, alone and together, and the app's own test data
- every error path: no arguments, unknown option, missing file, malformed input, one bad line among good ones
- stdin, if it is read, and empty input
- unusual values: zero, negative, very large, many decimals, exact halves, blank fields, extra spaces, quotes,
  non-English text, emoji, Windows line endings, no newline at the end, duplicates and ties in sorting
- each trap from [references/traps.md](references/traps.md) that the app can reach. Do not leave these to the
  varied inputs: a rare one, such as letter case in a sort, can take far longer than a normal check to turn up

An `unstable` case gave two different answers from the original, usually from time, randomness or map order.
Give it a fixed value if the app allows it. It proves nothing as it is.

### 4. Plan

Split the app into units, such as parsing, calculation, output and `main`, with the ones others depend on first.
Write `.bloodify/PROGRESS.md`:

```markdown
# Port of <app>
Original: <command>. Port: port/, built to port/out.
## Units
- [x] parse options (port/options.blood)
- [ ] read input (port/input.blood)
## Decisions
- <choice, and why>
## Traps that apply
## Known gaps
## Next step
```

Update it after every unit. A later session has only this file and the code to go on.

### 5. Write one unit at a time

Read [references/blood.md](references/blood.md) before the first line of Blood. Put the package in `port/`,
unless the user wants it elsewhere. For each unit: write it, add a few tests, then in `port/`:

```sh
bloodify blood -- check
bloodify blood -- test
```

Fix the errors before starting the next unit. Port what the code does, not what its names or comments say.
Do not call the original, or any other language, from the port.

**Copy instead of rewriting.** `helpers/`, next to this file, has tested Blood for the parts of Python that ports
most often get wrong. When the original uses one of these, copy the files into the port as they are, with
their `_tests.blood`. They need no other setup: call `pyjson.loads(text)?` from any file.

| The original uses | Copy |
|---|---|
| `json.loads`, `json.dumps` | `pyjson.blood` |
| `str.casefold`, `str.lower` | `pycase.blood` and `pycase_tables.blood` |
| `Decimal`, or `f"{x:,.2f}"`, `str(x)` and `round(x, 2)` for a float | `pydecimal.blood` |
| `csv.reader`, `csv.writer` | `pycsv.blood` |

They match Python 3.14. The comment at the top of each file says how to call it, what differs in older Pythons and
what it leaves out: read it first, and record cases for whatever the app uses. For `f"{x:.2f}"` alone,
`std.text.fmt_f64_fixed_ties_even(x, 2)` is enough.

### 6. Check

Build and compare as soon as one command works from end to end, then after each unit:

```sh
(cd port && bloodify blood -- build -o out)
bloodify check --port port/out
```

`check` replays all recorded cases, however long that takes, then varies them for 30 seconds, or for
`--seconds N`. Keep huge inputs few: each one slows every check.
Some varied inputs use strings and numbers from the files named in `--original`. Words found there are not tried as
arguments, so record every command and every word an argument can be yourself.
It saves each new mismatch as a small recorded case. For each mismatch:

1. Find the cause in the original's code.
2. Fix the port, for the whole class of input and not only that one value.
3. Add a Blood test for it, build, and check again before fixing the next. Two bugs that change the output in
   the same way are shown as one until the first is fixed.

Never edit or delete a recorded case, and never special-case an input, to make a check pass. The recorded
answer is what the original did. If a mismatch should stay, leave it failing and list it as a
known gap. A language traceback is not a mismatch: `check` compares the rest and leaves out its text.

When all cases pass, finish with a longer check and a new seed:
`bloodify check --port port/out --seconds 300 --seed 2`.
Record more cases for any command or option that has few.

### 7. Report

Run `bloodify report`. It exits 1 if the last check failed, or if the port or the cases changed since: then
check again first. Then tell the user, in this order:

- whether the port matches, with the numbers from the report
- every known gap, failing case and unstable case, and what no case covers
- bugs of the original that you copied
- where the port is, and how to build and run it
- speed and size, in the report's own words. If it says the times cannot be compared, claim nothing about speed

Passing is evidence, not proof: say "matched on N cases", never "identical" or "fully verified". If part of
the app is not ported, say so first. Do not delete the original or change how it is installed unless asked.
