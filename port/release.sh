#!/bin/sh
# Packs the programs in port/out/ into one archive for each system: sh port/release.sh VERSION
#
# Each comes from build.sh on such a computer: bloodify-{linux,macos}-{x86_64,arm64}. The Intel Mac also makes the Linux
# one for x86_64. The archives for the Mac hold both Linux programs too, because compiled ports run in Docker there.
set -e
[ -n "$1" ] || { echo "usage: sh port/release.sh VERSION" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
for system in linux-x86_64 linux-arm64 macos-x86_64 macos-arm64; do
    [ -f "$here/out/bloodify-$system" ] || { echo "missing: $here/out/bloodify-$system" >&2; missing=1; }
done
[ -z "$missing" ] || exit 1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for system in linux-x86_64 linux-arm64 macos-x86_64 macos-arm64; do
    name=bloodify-$1-$system
    mkdir "$work/$name"
    cp "$here/out/bloodify-$system" "$work/$name/bloodify"
    case $system in macos-*) cp "$here"/out/bloodify-linux-* "$work/$name/";; esac
    chmod 755 "$work/$name"/*
    cp "$here/../LICENSE" "$work/$name/"
    tar -czf "$here/out/$name.tar.gz" -C "$work" "$name"
done
cd "$here/out"
if command -v sha256sum > /dev/null; then sha256sum "bloodify-$1"-*.tar.gz; else shasum -a 256 "bloodify-$1"-*.tar.gz; fi > "bloodify-$1.sha256"
cat "bloodify-$1.sha256"
