#!/usr/bin/env python3
"""Small stock ledger CLI. Reads CSV (sku,name,qty,price) from a file or stdin."""
import csv
import json
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


class BadInput(Exception):
    pass


def load(stream):
    items = {}
    for n, row in enumerate(csv.reader(stream), 1):
        if not row:
            continue
        if len(row) != 4:
            raise BadInput(f"line {n}: expected 4 fields, got {len(row)}")
        sku, name, qty, price = (c.strip() for c in row)
        try:
            qty, price = int(qty), Decimal(price)
        except (ValueError, InvalidOperation):
            raise BadInput(f"line {n}: bad number")
        if not price.is_finite() or price < 0:
            raise BadInput(f"line {n}: bad price")
        if sku in items:
            items[sku]["qty"] += qty
            items[sku]["price"] = price
        else:
            items[sku] = {"sku": sku, "name": name, "qty": qty, "price": price}
    return list(items.values())


def money(d):
    return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def report(items):
    # In-stock items first, then by name.
    items = sorted(items, key=lambda i: (i["qty"] <= 0, i["name"].casefold(), i["sku"]))
    out = [f"{i['sku']:<8}{i['name']:<16}{i['qty']:>6}{money(i['price'] * i['qty']):>12}" for i in items]
    out.append(f"TOTAL {money(sum((i['price'] * i['qty'] for i in items if i['qty'] > 0), Decimal(0)))}")
    return "\n".join(out)


def as_json(items):
    rows = [{**i, "price": money(i["price"])} for i in items]
    return json.dumps(rows, ensure_ascii=False, sort_keys=True)


def main(argv):
    if len(argv) != 2 or argv[0] not in ("report", "json"):
        print("usage: stock.py report|json FILE|-", file=sys.stderr)
        return 2
    try:
        if argv[1] == "-":
            items = load(sys.stdin)
        else:
            with open(argv[1], encoding="utf-8", newline="") as f:
                items = load(f)
    except FileNotFoundError:
        print(f"error: no such file: {argv[1]}", file=sys.stderr)
        return 1
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(report(items) if argv[0] == "report" else as_json(items))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
