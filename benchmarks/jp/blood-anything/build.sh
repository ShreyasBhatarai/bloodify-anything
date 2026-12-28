#!/bin/sh
# Builds ./out for any Linux x86_64 CPU, linked statically so that it needs nothing from the system.
# Needs `blood` 0.0.25, clang and glibc's static library (libc6-dev on Debian).
set -e
export CC="${CC:-clang}"
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Blood has no flag for a static glibc link, so its C compiler gets `-static` whenever it links.
cat > "$work/cc" <<'CC'
#!/bin/sh
case " $* " in *" -c "*) exec "$CC" "$@" ;; *) exec "$CC" -static "$@" ;; esac
CC
chmod +x "$work/cc"
BLOOD_CC="$work/cc" BLOOD_CPU=generic blood build --release -o "$work/jp"

cp "$work/jp" out
