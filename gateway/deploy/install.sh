#!/bin/sh
set -eu

SOURCE_DIR=${1:-$(pwd)}
ROOT=/opt/tempera-gateway
RELEASE="$ROOT/releases/$(date -u +%Y%m%d%H%M%S)"
ARTIFACT=

for candidate in "$SOURCE_DIR"/dist/tempera_gateway-*.whl; do
  if [ -f "$candidate" ]; then
    if [ -n "$ARTIFACT" ]; then
      echo "more than one gateway wheel found under $SOURCE_DIR/dist" >&2
      exit 1
    fi
    ARTIFACT=$candidate
  fi
done
if [ -z "$ARTIFACT" ]; then
  echo "No built gateway wheel found under $SOURCE_DIR/dist" >&2
  exit 1
fi

install -d -o root -g root -m 0755 "$ROOT/releases"
install -d -o root -g root -m 0755 "$RELEASE"
python3 -m venv "$RELEASE/.venv"
"$RELEASE/.venv/bin/pip" install --no-cache-dir "$ARTIFACT"

if [ -L "$ROOT/current" ]; then
  ln -sfn "$(readlink -f "$ROOT/current")" "$ROOT/previous"
fi
ln -sfn "$RELEASE" "$ROOT/current"

echo "Installed $RELEASE. Existing gateway controller will use it for new observer sessions."


