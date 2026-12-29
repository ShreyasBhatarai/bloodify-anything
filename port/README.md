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

## Known differences from the Python version

- A damaged `.bloodify/cases.jsonl` is refused with a clear message. The Python version stops with a traceback or
  another message.
- The text after "Cannot unpack" comes from `tar`.
- JSON nested more than 1,000 levels deep is refused.
- Letters and digits are judged as in Python 3.14 (Unicode 16), whatever Python is installed.
