#!/bin/sh
# Houdini Agent command-line installer (Linux x86_64)
#   curl -fsSL https://houdini-agent.com/install.sh | sh
# Installs to ~/.local/share/HoudiniAgent-CLI and links ~/.local/bin/hagent.
# Options (env): HAGENT_INSTALL_DIR, HAGENT_BIN_DIR, HAGENT_DOWNLOAD_BASE
set -eu

BASE="${HAGENT_DOWNLOAD_BASE:-https://houdini-agent.com/download}"
PKG="HoudiniAgent-CLI-linux-x64.tar.gz"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DEST="${HAGENT_INSTALL_DIR:-$DATA/HoudiniAgent-CLI}"
BIN="${HAGENT_BIN_DIR:-$HOME/.local/bin}"

say() { printf '%s\n' "$*"; }
die() { printf 'hagent install: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Linux" ] || die "this script is for Linux; on Windows run: irm https://houdini-agent.com/install.ps1 | iex"
case "$(uname -m)" in x86_64|amd64) ;; *) die "only x86_64 is supported (found $(uname -m))";; esac
if command -v ldd >/dev/null 2>&1; then
  glibc="$(ldd --version 2>&1 | head -n1 | grep -oE '[0-9]+\.[0-9]+$' || true)"
  if [ -n "$glibc" ]; then
    major="${glibc%%.*}"; minor="${glibc#*.}"
    if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 28 ]; }; then
      die "glibc $glibc is too old (needs 2.28+, e.g. Rocky/RHEL 8+, Ubuntu 20.04+)"
    fi
  fi
fi
command -v tar >/dev/null 2>&1 || die "tar is required"

fetch() {  # fetch URL FILE
  if command -v curl >/dev/null 2>&1; then curl -fL --retry 3 --progress-bar -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then wget -q --show-progress -O "$2" "$1"
  else die "curl or wget is required"; fi
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM

say "Downloading $PKG ..."
fetch "$BASE/$PKG" "$TMP/$PKG"
fetch "$BASE/$PKG.sha256" "$TMP/$PKG.sha256" 2>/dev/null || true
if [ -s "$TMP/$PKG.sha256" ] && command -v sha256sum >/dev/null 2>&1; then
  want="$(cut -c1-64 "$TMP/$PKG.sha256")"
  got="$(sha256sum "$TMP/$PKG" | cut -c1-64)"
  [ "$want" = "$got" ] || die "checksum mismatch (expected $want, got $got)"
  say "Checksum OK."
fi

say "Installing to $DEST ..."
mkdir -p "$TMP/x"
tar -xzf "$TMP/$PKG" -C "$TMP/x"
[ -x "$TMP/x/HoudiniAgent-CLI/hagent" ] || die "unexpected package layout"
rm -rf "$DEST.old"
[ -d "$DEST" ] && mv "$DEST" "$DEST.old"
mkdir -p "$(dirname "$DEST")"
mv "$TMP/x/HoudiniAgent-CLI" "$DEST"
rm -rf "$DEST.old"

mkdir -p "$BIN"
ln -sf "$DEST/hagent" "$BIN/hagent"
say ""
say "Installed: $("$BIN/hagent" --version 2>/dev/null || echo hagent)"
case ":$PATH:" in
  *":$BIN:"*) say "Run: hagent" ;;
  *) say "Add $BIN to your PATH, e.g.:"
     say "  echo 'export PATH=\"$BIN:\$PATH\"' >> ~/.bashrc && . ~/.bashrc"
     say "Then run: hagent" ;;
esac
say "Uninstall: rm -rf \"$DEST\" \"$BIN/hagent\""
