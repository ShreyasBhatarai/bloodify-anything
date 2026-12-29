# Changelog

## Unreleased

- `bloodify mcp`: the commands as tools for agents that use the Model Context Protocol. Only in the Blood version. Not
  tested with Codex or Cursor yet.
- Fixed: stopping while Docker was still creating a container left that container behind (Blood version).
- Fixed: the Blood version refused a value with a space after `=`, as in `"--original=python3 app.py"`.

## 0.2.0 (2026-12-29)

- `bloodify` itself written in Blood, in `port/`, with ready-made programs for Linux and macOS and an install script.
  The plugin still uses the Python version.
- Benchmark: a 1,300-line app converted with Bloodify Anything and with blood-anything, with all tests and both ports.
- `check` also tries strings and numbers from the original's source, and the numbers next to those.
- The report gives the time per run and the size of the original and the port.
- In Docker, `bloodify blood -- pkg add`, `fetch`, `lock` and `update` can download packages. This needs a new
  image: run `bloodify setup` once. All other commands, the original and the port run as before.
- Ready-made Blood for JSON, letter case, decimals, float formats and CSV as Python 3.14 has them.
- Fixed: `check` crashed when only one side created an empty file, and when every recorded input was empty.
- Fixed: `check --seconds inf` or `nan` never ended. Both are refused now.
- Corrected the list of traps on case folding and CSV, and added one on `sum()` of floats.

## 0.1.0 (2026-12-29)

First version of Bloodify Anything, for command-line apps.

- Skill for AI agents: porting workflow, Blood guide and list of porting traps.
- `bloodify` command: `setup`, `blood`, `record`, `check` and `report`.
- Blood 0.0.25, run directly or in Docker.
- Example: a Python stock app and its Blood port.
