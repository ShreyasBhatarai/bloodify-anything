#!/bin/sh
# Builds ./out for any Linux x86_64 CPU, linked statically so that it needs nothing from the system.
# Needs `blood` 0.0.25, `cc` and glibc's static library (libc6-dev on Debian).
set -e
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Blood has no flag for a static glibc link, so its C compiler gets `-static` whenever it links.
cat > "$work/cc" <<'CC'
#!/bin/sh
case " $* " in *" -c "*) exec cc "$@" ;; *) exec cc -static "$@" ;; esac
CC
chmod +x "$work/cc"
BLOOD_CC="$work/cc" BLOOD_CPU=generic blood build --release -o "$work/jp"

cp "$work/jp" out
