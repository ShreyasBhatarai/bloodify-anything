#!/bin/sh
# Installs the newest release of Bloodify Anything, or the one given: sh install.sh [VERSION]
#
# It downloads one archive from GitHub, checks its SHA-256 and unpacks it into ~/.local/share/bloodify. The command is
# linked into ~/.local/bin. Nothing else is changed; delete these two to remove it.
# This is a shell script and not Blood, because before it has run there is no program that could run Blood.
set -eu

repo=https://github.com/ShreyasBhatarai/bloodify-anything
say() { printf '%s\n' "$*" >&2; }
fail() { say "install: $*"; exit 1; }
get() { curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 "$@"; }

main() {
    command -v curl > /dev/null || fail "curl is needed"
    case $(uname -s) in Darwin) system=macos ;; Linux) system=linux ;; *) fail "there is no build for $(uname -s)" ;; esac
    case $(uname -m) in x86_64 | amd64) machine=x86_64 ;; arm64 | aarch64) machine=arm64 ;; *) fail "there is no build for $(uname -m)" ;; esac
    # A shell running under Rosetta says x86_64 on Apple silicon.
    if [ "$system" = macos ] && [ "$(sysctl -n hw.optional.arm64 2> /dev/null || echo 0)" = 1 ]; then machine=arm64; fi

    version=${1:-}
    if [ -z "$version" ]; then
        latest=$(get -o /dev/null -w '%{url_effective}' "$repo/releases/latest") || fail "cannot reach $repo"
        case $latest in */tag/v*) version=${latest##*/tag/v} ;; *) fail "there is no release yet" ;; esac
    fi
    version=${version#v}
    case $version in *[!0-9A-Za-z.-]* | '') fail "'$version' is not a version" ;; esac

    name=bloodify-$version-$system-$machine
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    trap 'exit 130' INT TERM
    say "Downloading $name"
    get -o "$work/$name.tar.gz" "$repo/releases/download/v$version/$name.tar.gz" || fail "cannot download $name.tar.gz"
    get -o "$work/sums" "$repo/releases/download/v$version/bloodify-$version.sha256" || fail "cannot download the checksums"
    expected=$(awk -v f="$name.tar.gz" '$2 == f { print $1 }' "$work/sums")
    if command -v sha256sum > /dev/null; then sum=$(sha256sum "$work/$name.tar.gz"); else sum=$(shasum -a 256 "$work/$name.tar.gz"); fi
    [ -n "$expected" ] && [ "${sum%% *}" = "$expected" ] || fail "the checksum of $name.tar.gz is wrong; nothing was installed"

    share=$HOME/.local/share/bloodify
    bin=$HOME/.local/bin
    if [ -e "$bin/bloodify" ] && [ ! -L "$bin/bloodify" ]; then fail "$bin/bloodify is not from this script; move it away first"; fi
    mkdir -p "$share" "$bin"
    tar -xzf "$work/$name.tar.gz" -C "$work"
    rm -rf "${share:?}/$name"
    mv "$work/$name" "$share/$name"
    ln -sf "$share/$name/bloodify" "$bin/bloodify"

    say "Installed $bin/bloodify"
    case ":$PATH:" in *":$bin:"*) ;; *) say "Add it to your PATH: export PATH=\"\$HOME/.local/bin:\$PATH\"" ;; esac
    say "Next: bloodify setup"
}

# On the last line, so that a download that was cut off runs nothing.
main "$@"
