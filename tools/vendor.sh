#!/usr/bin/env bash
# Re-download the vendored frontend libraries into web/vendor/ (no Node.js needed).
# Bump a version below, run this script, then test the UI.
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
OUT="$ROOT/web/vendor"
PREACT=11.3.0
HTM=3.1.1

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fetch() {  # fetch <package> <version>
  mkdir -p "$tmp/$1"
  curl -fsSL "https://registry.npmjs.org/$1/-/$1-$2.tgz" | tar xz -C "$tmp/$1"
}

fetch preact "$PREACT"
fetch htm "$HTM"

mkdir -p "$OUT"
strip_map() { sed '/^\/\/# sourceMappingURL=/d' "$1" > "$2"; }
strip_map "$tmp/preact/package/dist/preact.mjs" "$OUT/preact.mjs"
strip_map "$tmp/preact/package/hooks/dist/hooks.mjs" "$OUT/preact-hooks.mjs"
strip_map "$tmp/htm/package/dist/htm.mjs" "$OUT/htm.mjs"
cp "$tmp/preact/package/LICENSE" "$OUT/LICENSE.preact"
cp "$tmp/htm/package/LICENSE" "$OUT/LICENSE.htm"

cat > "$OUT/VERSIONS" <<EOF
preact $PREACT (MIT)
htm $HTM (Apache-2.0)
EOF
echo "Vendored into $OUT:"
cat "$OUT/VERSIONS"
