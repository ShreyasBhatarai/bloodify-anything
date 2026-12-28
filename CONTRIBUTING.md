# Contributing

## Report a port that went wrong

Open an issue with the original's language, the smallest input that shows the problem, what the original gives and
what the port gives. Remove private data first: `.bloodify/` holds the inputs of your app.

## Change the code

You need Python 3.9 or later. There is nothing to install.

```sh
python3 tests/test_core.py        # about a minute, no Blood needed
python3 tests/test_toolchain.py   # its real-compiler test needs `bin/bloodify setup` first
claude plugin validate . --strict
```

Rules that keep the project small and honest:

- Python standard library only, and every file under 500 lines.
- A fix comes with a test that fails without it.
- Run a claim about Blood or another language before adding it to `skills/bloodify/references/`.
- Never let a report claim more than was compared.
- One change per commit, with a message such as `fix: keep crash cases when a project moves`.
