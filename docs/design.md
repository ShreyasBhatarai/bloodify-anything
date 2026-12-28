# How Bloodify Anything works inside

Bloodify Anything helps an AI agent convert an existing command-line app, in any language, to 100% Blood
(github.com/anomalyco/blood). The agent writes the Blood. Bloodify sets up Blood, records what the
original does, compares the port with it on recorded and varied inputs, and reports what was compared.
Version 1 covers command-line apps. No MCP, no web servers, no code generation.

Python 3.9+ standard library only. Every file under 500 lines.

## Layout
| Path | What it holds |
|---|---|
| `skills/bloodify/` | What the agent reads: the workflow, a Blood guide and a list of porting traps |
| `bloodify/cli.py`, `project.py` | Commands, and the state kept in `.bloodify/` |
| `bloodify/worker.py` | Runs one program on many cases; also used inside the container |
| `bloodify/vary.py` | Makes varied inputs and shrinks the failing ones |
| `bloodify/compare.py`, `report.py` | Finds differences, and writes them down |
| `bloodify/measure.py` | Speed and size of both programs |
| `bloodify/toolchain.py`, `loader.py`, `Dockerfile` | Installs and runs Blood, directly or in Docker |
| `tests/` | Plain Python tests, no framework |

## Commands (all exit 0 on success, 1 on a found mismatch or failed check, 2 on wrong use)
- `bloodify setup` : make Blood usable here (native, else Docker). Safe to repeat. Prints what it did.
- `bloodify blood -- ARGS...` : run the Blood compiler in the current folder, native or in Docker.
- `bloodify record --original "python3 stock.py" [--case 'report data.csv'] [--stdin FILE] [--file PATH]...`
  Adds one case and stores the original's answer. `--file` copies a file the case needs, keeping its
  path relative to the project. `--inputs FILE.jsonl` adds many: `{"args":[],"stdin":"","files":{"path":"text"}}`.
  `--original` is remembered after the first use. A case whose two runs of the original differ is
  stored as `unstable`, reported, and never counted as proof.
- `bloodify check --port PATH [--seconds 30] [--seed N]` : replay all recorded cases, then vary them for that many seconds.
  Shrinks each distinct mismatch to a small input and saves it as a recorded case, so it stays checked.
- `bloodify report` : write `.bloodify/REPORT.md` and print it: matching, failing, unstable, not covered.
  Exits 1 if the last check failed, or if the port or the cases changed since.

## State, in the project being converted
`.bloodify/config.json` `{"original": [argv], "port": path}`, `.bloodify/cases.jsonl`,
`.bloodify/last-check.json`, `.bloodify/REPORT.md`, `.bloodify/PROGRESS.md` (written by the agent).

## Worker: how both programs are run
`worker.py` is standalone (stdlib only, imports nothing from the package) because it also runs inside
the container. stdin: first line `{"cmd":[argv],"timeout":10,"jobs":2}`, then one case per line
`{"id":str,"args":[str],"stdin":b64,"files":{relpath:b64}}`. stdout: one line per case, in order, flushed:
`{"id","code":int,"out":b64,"err":b64,"files":{relpath:b64 of files created or changed; null if deleted},"timeout":bool,"truncated":bool}`.
`truncated` means the program was stopped because it printed too much. With `"time":true` in the first line each
answer also has `seconds`, from the start to the end of the program.
Each case runs in its own new temporary folder holding only `files`. Reject absolute and `..` paths.

`toolchain.py` exposes exactly:
- `setup() -> str` (what was done; raises `ToolchainError` with a message a user can act on)
- `blood(args: list[str], cwd: str) -> int` (runs the compiler with inherited stdio, returns its exit code)
- `worker_argv(port_path: str) -> tuple[list[str], str]` : the argv that starts `worker.py` somewhere the port can
  run (native: `[sys.executable, worker.py]`; Docker: `docker run --rm -i ... python3 /worker.py`), and
  the port's path as seen from there.
The original always runs on the host with `[sys.executable, worker.py]`.

## Where varied inputs come from
Each is a recorded case with one or a few changes. New values come from fixed lists of values that languages
treat differently, from the other cases, and from the source of the original: its short strings, and its numbers
with the two numbers next to them (149.9, 150.0 and 150.1 for 150.0). One regular expression finds these in
any language with common quotes; it is not a parser, so it misses some and picks up some useless ones. Only files named in the
original's command are read, 1 MB of each, and nothing from a compiled program. The same seed, cases and source
give the same inputs, unless a found mismatch was shrunk and saved in between.

Measured on 34 planted mistakes in 6 small Python programs, 500 inputs each, seeds 1 to 10: 203 of 340 searches
found the mistake, 97 without the values from the source. Most often missed: words that have to land in one exact
place, words that only an argument can hold (the safety rule below), and flags that no recorded case uses.

Coverage was tried and left out: note which steps between lines of a Python original each input takes, and vary
further from inputs that took a new one. It found 202 where the source values alone found 201 at 500 inputs, and 258
against 248 at 1,200. But it needs one more run of the original for each input (82 ms, where the original
takes 53 ms), and in the time of 500 inputs with it, about 1,200 can be tried without. It did help with a mistake
that needs two steps, so it may be worth another look for large programs, which were not measured.

## Speed and size
After a check without mismatches, both programs run recorded cases that exit with 0 (if there are none, the
others), one at a time and in turns, up to 20 times each. No new run starts after 10 seconds, and fewer than 5
runs give no result. The report shows the medians and calls one program quicker only if the middle halves of the
two sets of runs do not touch. In Docker it never does, because the original runs on the host and the port in a
container. The size is that of the port and of the original's files that its command names; what either needs to
run is not counted.

## Safety
Varied inputs change only stdin, file contents and arguments that are neither paths nor flags. Never invent absolute paths.
Strings from the source that look like a path, a file name or a flag are not used. The others go into stdin and
files only, never into arguments: there, one could be a command that nobody chose to run.
Containers run with `--network none` (but see below), a memory cap, and the project mounted; downloads are checked against pinned SHA-256.

`bloodify blood -- pkg add`, `fetch`, `lock` and `update` are the exception: Blood 0.0.25 downloads packages with
`git` over HTTPS, so for these four the container has a network. Its other mounts are the same as for any compiler
command. Packages are kept in `packages/` in Bloodify's cache folder. Only these four can write there; the other
compiler commands see it read-only, and the container that runs the port does not see it at all. In native mode
Blood uses the computer's own network, `git` and package cache.
