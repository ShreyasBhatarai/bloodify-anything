# Example: stock

`stock.py` is a small stock ledger. `port/` is the same program in Blood, written by an AI agent that had only
Bloodify and the original.

Run the original:

```sh
python3 stock.py report mixed.csv
```

Build the port and compare the two, from this folder:

```sh
export PATH="$PWD/../../bin:$PATH"
bloodify setup
(cd port && bloodify blood -- build -o out)
bloodify record --original "python3 stock.py" --inputs cases.jsonl
bloodify check --port port/out
```

Known gaps: Python tracebacks become one `error:` line with the same exit code, and arguments that are not valid
UTF-8 were not tested.
