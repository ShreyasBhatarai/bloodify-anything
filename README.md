<p align="center">
  <img src="assets/banner.svg" alt="Bloodify Anything: your agent ports the app to Blood, Bloodify finds where the port is wrong" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ShreyasBhatarai/bloodify-anything/actions/workflows/ci.yml"><img src="https://github.com/ShreyasBhatarai/bloodify-anything/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/anomalyco/blood/releases/tag/v0.0.25"><img src="https://img.shields.io/badge/Blood-0.0.25-d61f36" alt="Blood 0.0.25"></a>
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776ab" alt="Python 3.9 or later">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-444" alt="MIT license"></a>
</p>

**Bloodify Anything** is a plugin that helps an AI coding agent convert a whole command-line app, in any language,
to [Blood](https://github.com/anomalyco/blood). It then checks the new program against the original.

**Your agent writes the Blood. Bloodify does not convert code by itself.** It gives the agent two things:

- **A skill:** the steps of a port, a guide to Blood, and a list of behaviours that change silently between languages.
- **A command, `bloodify`:** it runs the original and the port on the same inputs, makes up new inputs, and shows
  where the two differ.

[Quick start](#quick-start) · [Example](#example) · [How it works](#how-it-works) · [Commands](#commands) · [Limits](#limits) · [Problems](#problems)

## What it catches

This is real output. The [stock app](examples/stock) had an early Blood port with a bug nobody had noticed. Two
ordinary cases were recorded, with no hint about the bug:

```text
$ bloodify check --port port/out

### c4: stdout line 1: the original has '-' where the port has nothing
Seen 12 time(s).

args:   ['json', 'mixed.csv']
file:   'mixed.csv' = ',Rice,5,-0\n'
original: exit 0
  stdout: '[{"name": "Rice", "price": "-0.00", "qty": 5, "sku": ""}]\n'
port: exit 0
  stdout: '[{"name": "Rice", "price": "0.00", "qty": 5, "sku": ""}]\n'
```

Bloodify made up that input, cut it down to one line, and saved it as a case that every later check repeats.

## Quick start

### 1. Check that you have these

- Python 3.9 or later.
- [Claude Code](https://claude.com/claude-code).
- A computer that runs Blood directly (macOS 15 or later on Apple Silicon, or Linux), **or** Docker. On an Intel
  Mac you need Docker.
- The app you want to convert, already working on this computer.

### 2. Install the plugin

```sh
claude plugin marketplace add ShreyasBhatarai/bloodify-anything
claude plugin install bloodify-anything@bloodify-anything
```

### 3. Convert your app

Open Claude Code in the app's folder and type:

> Convert this project to Blood.

The agent does the rest. The first time, it downloads Blood and may build a Docker image of about 900 MB, which
can take 15 minutes on a slow connection.

### 4. Read the result

You get the new program's source in `port/`, and a report in `.bloodify/REPORT.md` that says what matched, what
failed and what was not covered. Your original code is not changed.

<details>
<summary>Try it for one session without installing</summary>

```sh
git clone https://github.com/ShreyasBhatarai/bloodify-anything
claude --plugin-dir ./bloodify-anything
```

</details>

<details>
<summary>Use another agent, such as Codex or Cursor</summary>

Clone the repository and point the agent at `skills/bloodify/SKILL.md`. Keep the folder whole, because the skill
uses `bin/bloodify`. This has not been tested yet; reports are welcome.

</details>

## Example

[`examples/stock`](examples/stock) holds a 73-line Python app and its Blood port. An AI agent wrote the port using
only this plugin. A separate test that the agent never saw then compared them:

| Test | Result |
|---|---|
| Fixed cases | 16 of 16 match |
| Random inputs | 826 of 826 match |

That is one small app. A larger one is `jp`, the command line of jmespath.py: about 1,300 lines of Python. One agent
converted it with Bloodify and another with a different tool,
[QromaDigital/blood-anything](https://github.com/QromaDigital/blood-anything). Neither saw the tests:

| Port made with | Fixed cases | Random inputs |
|---|---|---|
| Bloodify Anything | 710 of 710 match | 3,899 of 3,899 match |
| blood-anything | 710 of 710 match | 3,899 of 3,899 match |

It was a tie, on one app, with tests that we wrote. [`benchmarks/jp`](benchmarks/jp) has both ports, the tests, speeds and
the limits of this comparison. Two apps show that the method can work, not that every app will go as well.

## How it works

```mermaid
flowchart LR
    A[Your app] --> B[Record<br/>what it really does]
    B --> C[Agent writes<br/>one part in Blood]
    C --> D[Check<br/>recorded + new inputs]
    D -- difference found --> E[Smallest input<br/>that shows it]
    E --> C
    D -- none found --> F[Report]
```

1. The agent reads the app and lists its commands, options, inputs and errors.
2. `bloodify setup` makes Blood usable, directly or in Docker.
3. `bloodify record` runs the original on real cases and stores its answers.
4. The agent writes the port one part at a time and keeps notes, so a later session can continue.
5. `bloodify check` repeats the recorded cases on the port, then varies them to look for differences. Some of the new
   values are strings and numbers from your app's own source.
6. `bloodify report` lists what matched, what failed, what was unstable and what was not covered. If nothing
   failed, it also gives the time per run of both programs, and their size.

[docs/design.md](docs/design.md) explains the inside.

## Commands

The agent runs these for you. You can also run them yourself from a clone, as `bin/bloodify`.

| Command | What it does |
|---|---|
| `bloodify setup` | Makes Blood usable on this computer |
| `bloodify blood -- ARGS` | Runs the Blood compiler in the current folder |
| `bloodify record` | Adds cases and stores the original's answers |
| `bloodify check --port PATH` | Compares the port with the original |
| `bloodify report` | Writes and prints the report |

### The same command, written in Blood

`bloodify` itself has been ported to Blood, with Bloodify checking the result. The source is in [`port/`](port). It does
not need Python. From version 0.2.0 on, each release has ready-made programs for Linux (Ubuntu 22.04, Debian 12 or newer)
and macOS. This script downloads the right one, checks its SHA-256 and puts it into `~/.local/bin`:

```sh
curl -fsSL https://raw.githubusercontent.com/ShreyasBhatarai/bloodify-anything/main/scripts/install.sh | sh
```

The plugin still uses the Python version. Each change is tested by running both on the same inputs, on Linux and macOS.
[`port/README.md`](port/README.md) lists where they differ.

## Limits

> [!WARNING]
> Bloodify runs your app many times, directly on your computer, with inputs it makes up, some with words from the
> app's own source. Use it only on code you trust. Do not use it on an app that deletes data, sends messages or
> takes payments unless you have a safe way to run it.

- **Command-line apps only.** Version 1 does not cover servers, GUIs or mobile apps.
- **Blood is pre-alpha.** It promises no backwards compatibility before 1.0, so a port may need changes later.
  Bloodify uses Blood 0.0.25.
- **Passing is evidence, not proof.** Inputs that nobody tried can still differ. A longer check can find more.
- **Some output cannot be checked.** If the original answers differently on each run, because of time or
  randomness, those cases are reported and never counted.
- **In Docker, the port is a Linux program.** It does not start on Ubuntu 22.04, whose system library is too old.
- **Tested on** Linux (x86-64 and ARM), Apple Silicon, and an Intel Mac with Docker.

## Problems

| What you see | What to do |
|---|---|
| Docker is not answering | Start Docker, then run `bloodify setup` again |
| `no such file` in a recorded case | Add the file with `--file`: each case runs in an empty folder |
| `python3 -m package` is refused | Give the path of a script instead, such as `python3 app.py` |
| A case is `unstable` | The original's answer changes between runs. Give it a fixed date or seed |
| `Downloading packages needs a newer container image` | Run `bloodify setup` again |
| `no Blood workspace or package found` | Run `bloodify blood` inside the folder that holds `package.blood` |

Something else? [Open an issue](https://github.com/ShreyasBhatarai/bloodify-anything/issues/new/choose).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The most useful thing to send is a real app that Bloodify handled badly.

## License

[MIT](LICENSE). Bloodify Anything is an independent project, not made or endorsed by the makers of Blood.
