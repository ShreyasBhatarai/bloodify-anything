#!/bin/sh
# Builds the Blood version of Bloodify into port/out/. Usage: sh port/build.sh [test]
#
#   out/bloodify-linux-x86_64   also needed beside the Mac program: it is the worker inside Docker
#   out/bloodify-macos-x86_64   on an Intel Mac, linked by Apple's clang with mac/oldmac.c; see there why
#   out/drive-...               with "test": the test driver for check/, and `blood test` is run first
#
# Needs a finished `bloodify setup` (of either version), and on an Intel Mac the Xcode Command Line Tools.
set -e
here=$(cd "$(dirname "$0")" && pwd)
cache=${BLOODIFY_CACHE:-$HOME/.cache/bloodify}
state=$cache/setup-0.0.25.json
[ -f "$state" ] || { echo "Blood is not set up. Run: bloodify setup" >&2; exit 1; }
value() { sed -n "s/.*\"$1\": \"\([^\"]*\)\".*/\1/p" "$state"; }

# In the cache folder, because Docker Desktop does not share every temporary folder.
work=$(mktemp -d "$cache/build-XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT TERM
cp "$here"/*.blood "$work/"
cp "$here/mac/clang.sh" "$work/clang.sh"
mkdir -p "$here/out"

# A command in the container, or on this computer if Blood runs here directly. The copy of the sources is its folder.
blood() {
    if [ "$(value mode)" = native ]; then (cd "$work" && PATH="$(value blood):$PATH" sh -c "$1"); return; fi
    loader=$(value loader) user=$(value user)  # the user is only set where the files would belong to root
    docker run --rm -i --init --network none --memory 3g --platform "linux/$(value arch)" -e HOME=/tmp \
        -e PATH=/opt/blood:/usr/local/bin:/usr/bin:/bin --mount "type=bind,source=$(value blood),target=/opt/blood,readonly" \
        ${user:+--user "$user"} ${loader:+--mount "type=bind,source=$loader,target=$(value loader_target),readonly"} \
        --mount "type=bind,source=$work,target=/w" -w /w "$(value image)" sh -c "$1; code=\$?; chmod -R a+rwX /w; exit \$code"
}

build() { # NAME ENTRY
    if [ "$(value mode)" = native ]; then
        system=$(uname -s | sed 's/Darwin/macos/;s/Linux/linux/') machine=$(uname -m | sed 's/aarch64/arm64/')
    else
        system=linux machine=$(value arch | sed 's/amd64/x86_64/')
    fi
    blood "BLOOD_NO_RELR=1 blood build $2 -o program"  # else it needs glibc 2.36: Ubuntu 22.04 is older
    chmod 755 "$work/program"
    mv "$work/program" "$here/out/$1-$system-$machine"
    [ "$(uname -s) $(uname -m)" = "Darwin x86_64" ] || return 0
    # Blood compiles for the Intel Mac in the container, but there is no linker for it. So a stand-in for clang
    # keeps the object files, and Apple's clang links them here. Blood then fails, since it cannot sign the program.
    rm -rf "$work/objects"
    blood "mkdir /tmp/bin; for n in clang clang-19 cc; do cp clang.sh /tmp/bin/\$n; chmod +x /tmp/bin/\$n; done
        CAP=/w/objects PATH=/tmp/bin:\$PATH blood build $2 --target macos-x64 -o /tmp/program > log 2>&1
        ls objects/*.o > /dev/null 2>&1 || { cat log; exit 1; }"
    clang -mmacosx-version-min=12.0 -Wl,-dead_strip -Wl,-x -Wl,-w -o "$here/out/$1-macos-x86_64" "$work"/objects/*.o "$here/mac/oldmac.c"
}

blood "blood check"
if [ "$1" = test ]; then
    blood "blood test"
    build drive bloodify.drive.main
fi
build bloodify bloodify.main.main
ls -l "$here/out"
