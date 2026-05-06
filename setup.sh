#!/usr/bin/env bash
# Idempotent installer for pocket-tts-mac.
#
# What it does:
#   1. Creates a uv-managed Python venv at $INSTALL_DIR/.venv (default: ~/.pocket-tts).
#   2. Installs pocket-tts into the venv.
#   3. Copies watcher.py + mcp_server.py into $INSTALL_DIR.
#   4. Generates a LaunchAgent plist with absolute paths and loads it.
#   5. Creates the queue directory at ~/Desktop/pocket-tts/.
#
# Re-running is safe — already-done steps print and skip.
#
# Override the install location with INSTALL_DIR=/some/path ./setup.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${INSTALL_DIR:-$HOME/.pocket-tts}"
QUEUE_DIR="$HOME/Desktop/pocket-tts"
LAUNCH_AGENT="$HOME/Library/LaunchAgents/com.pocket-tts.watcher.plist"
PYTHON_VERSION="${PYTHON_VERSION:-3.13}"

say() { printf "==> %s\n" "$*"; }

# ---------- preflight ----------

if [[ "$OSTYPE" != darwin* ]]; then
  echo "error: pocket-tts-mac is macOS-only (uses afplay + LaunchAgents)" >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "error: uv not found on PATH. Install with 'brew install uv' or" >&2
  echo "       'curl -LsSf https://astral.sh/uv/install.sh | sh'" >&2
  exit 1
fi

# ---------- install dirs ----------

mkdir -p "$INSTALL_DIR" "$INSTALL_DIR/voices" "$INSTALL_DIR/output" \
         "$INSTALL_DIR/queue-done" "$INSTALL_DIR/queue-errors" \
         "$QUEUE_DIR"

# ---------- venv + pocket-tts ----------

if [[ ! -x "$INSTALL_DIR/.venv/bin/pocket-tts" ]]; then
  say "creating venv (python $PYTHON_VERSION) at $INSTALL_DIR/.venv"
  uv venv "$INSTALL_DIR/.venv" --python "$PYTHON_VERSION" --quiet

  say "installing pocket-tts (~600 MB of wheels: torch, sentencepiece, etc.)"
  uv pip install --python "$INSTALL_DIR/.venv/bin/python" --quiet pocket-tts
else
  say "pocket-tts already installed at $INSTALL_DIR/.venv (skipping)"
fi

# Optional MCP support (only installed if the user wants the Claude Code variant)
if [[ "${WITH_MCP:-1}" == "1" ]] && ! "$INSTALL_DIR/.venv/bin/python" -c "import mcp" 2>/dev/null; then
  say "installing mcp[cli] (for the Claude Code MCP server variant)"
  uv pip install --python "$INSTALL_DIR/.venv/bin/python" --quiet "mcp[cli]"
fi

# ---------- copy code into install dir ----------

say "copying watcher.py and mcp_server.py to $INSTALL_DIR"
cp "$REPO_DIR/watcher.py" "$INSTALL_DIR/watcher.py"
cp "$REPO_DIR/mcp_server.py" "$INSTALL_DIR/mcp_server.py"
chmod +x "$INSTALL_DIR/watcher.py" "$INSTALL_DIR/mcp_server.py"

# ---------- generate LaunchAgent ----------

say "generating LaunchAgent at $LAUNCH_AGENT"
mkdir -p "$(dirname "$LAUNCH_AGENT")"
sed "s|{{INSTALL_DIR}}|$INSTALL_DIR|g" \
    "$REPO_DIR/LaunchAgents/com.pocket-tts.watcher.plist.template" \
    > "$LAUNCH_AGENT"

# ---------- load it ----------

say "loading the watcher LaunchAgent"
launchctl unload "$LAUNCH_AGENT" 2>/dev/null || true
launchctl load "$LAUNCH_AGENT"

sleep 2
if launchctl list | grep -q com.pocket-tts.watcher; then
  say "watcher is running"
else
  echo "warning: watcher LaunchAgent did not show up in launchctl list" >&2
  echo "         check $INSTALL_DIR/watcher.log for errors" >&2
fi

# ---------- done ----------

cat <<EOF

==> done.

queue dir:    $QUEUE_DIR
install dir:  $INSTALL_DIR
launch agent: $LAUNCH_AGENT
log:          $INSTALL_DIR/watcher.log

quick test:
  echo '{"text":"Hello world.","language":"english"}' > "$QUEUE_DIR/test.json"

The first call to a given language downloads ~600 MB - 1 GB of model weights
into ~/.cache/huggingface/. That's a one-time cost per language.

For Claude Cowork: zip the plugins/cowork/ directory as a .plugin file and
upload it via Cowork's plugin install UI. See README.md for details.

For Claude Code: see plugins/claude-code/README.md for the local marketplace
install path.
EOF
