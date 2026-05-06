#!/usr/bin/env bash
# Builds a pocket-tts.plugin file (zip with .plugin extension) from
# plugins/cowork/, ready to upload via Cowork's plugin install UI.
#
# Output: ~/Desktop/pocket-tts.plugin (override with OUT=/path/to/x.plugin)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$REPO_DIR/plugins/cowork"
OUT="${OUT:-$HOME/Desktop/pocket-tts.plugin}"

if [[ ! -d "$SRC" ]]; then
  echo "error: $SRC does not exist" >&2
  exit 1
fi

# zip needs the inner directory to be named after the plugin (pocket-tts), not "cowork".
# Stage it in a tempdir to get the right structure.
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp -R "$SRC" "$STAGE/pocket-tts"

rm -f "$OUT"
( cd "$STAGE" && zip -qr "$OUT" pocket-tts -x "*.DS_Store" )

echo "wrote $OUT"
echo "size: $(du -h "$OUT" | cut -f1)"
echo
echo "next: in Cowork, Settings → Plugins → Install from file → pick this .plugin"
