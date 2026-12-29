#!/bin/bash
# Stands in for clang: keeps the link command and every input file in $CAP, then pretends to succeed.
mkdir -p "$CAP"; printf '%s\n' "$0" "$@" >> "$CAP/args.txt"; echo ---- >> "$CAP/args.txt"
n=0
take() { case "$1" in @*) cp "${1#@}" "$CAP/rsp-$n.txt"; while read -r l; do l="${l%\"}"; l="${l#\"}"; take "$l"; done < "${1#@}";; esac
  [ -f "$1" ] && { n=$((n+1)); cp "$1" "$CAP/$(printf %03d $n)-$(basename "$1")"; }; }
prev=; out=; for a in "$@"; do [ "$prev" = -o ] && { out="$a"; prev=$a; continue; }; take "$a"; prev="$a"; done
[ -n "$out" ] && printf 'x' > "$out" && chmod +x "$out"
exit 0
