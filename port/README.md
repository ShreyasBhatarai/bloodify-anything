# Bloodify, written in Blood

The `bloodify` command as a Blood program. It follows the Python version in [`../bloodify`](../bloodify): the same
commands, output, exit codes and files, so both can be used on one project.

| Path | What it is |
|---|---|
| `*.blood` | The program and its tests. `main.blood` is the entry, `drive.blood` a driver for the comparisons |
| `build.sh` | Builds it into `out/`: `sh port/build.sh`, or `sh port/build.sh test` with tests and driver |
| `release.sh` | Packs one archive for each system |
| `check/` | Python scripts that run both versions on the same inputs and compare them |
| `mac/oldmac.c` | The only C, and only in the program for Intel Macs. Its first lines say why it is needed |

On a Mac that needs Docker, the Linux program must be beside the Mac program, because it runs the port inside the
container. The release archives have both.

## For agents without the plugin: MCP

`bloodify mcp` is a server for the [Model Context Protocol](https://modelcontextprotocol.io) on stdin and stdout. It
offers `setup`, `blood`, `record`, `check` and `report` as tools. Version 0.2.0 does not have it yet. It is not in `bloodify --help`, because the Python
version does not have it.

The two configurations below follow the documentation of
[Codex](https://learn.chatgpt.com/docs/extend/mcp) and [Cursor](https://cursor.com/docs/mcp).
**They were not tested with these programs**, only with `check/mcp.py` and the official Python SDK for MCP. Replace the
path with what `command -v bloodify` prints.

Codex, in `~/.codex/config.toml`:

```toml
[mcp_servers.bloodify]
command = "/path/to/bloodify"
args = ["mcp"]
tool_timeout_sec = 600
```

Cursor, in `.cursor/mcp.json` of the project or `~/.cursor/mcp.json`:

```json
{"mcpServers": {"bloodify": {"type": "stdio", "command": "/path/to/bloodify", "args": ["mcp"]}}}
```

- `record` and `check` run the original app on your computer. Let your agent ask before it uses them.
- Codex stops a call after 60 seconds unless `tool_timeout_sec` says otherwise. So `check` varies inputs for 10
  seconds here, not 30. If the recorded cases alone take too long, run `bloodify check` in a terminal. The same goes
  for the first `setup`, which downloads the compiler.
- A call that the client cancels is stopped, with everything it started. Calls run one after another.
- If `check` finds differences, that is a normal result with exit code 1. An error means that it could not compare.
- An answer holds up to 40,000 bytes of stdout and as many of stderr. Of longer output the middle is left out, and the answer says so.
- Protocol versions: 2026-07-28, 2025-11-25, 2025-06-18 and 2024-11-05.
- File names and arguments must be valid Unicode text.

## Known differences from the Python version

- `bloodify mcp` exists only here.
- A damaged `.bloodify/cases.jsonl` is refused with a clear message. The Python version stops with a traceback or
  another message.
- The text after "Cannot unpack" comes from `tar`.
- JSON nested more than 1,000 levels deep is refused.
- Letters and digits are judged as in Python 3.14 (Unicode 16), whatever Python is installed.
