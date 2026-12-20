#!/usr/bin/env bash
# One-line installer for craigm26/antigravity-plugins
# Remote: curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash
# Single: curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin rtlab
set -euo pipefail

PLUGIN="all"
PYTHON_BIN="$(command -v python3 || true)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --plugin) PLUGIN="${2:?missing plugin name}"; shift 2 ;;
    --python) PYTHON_BIN="${2:?missing python path}"; shift 2 ;;
    -h|--help)
      echo "Usage: install.sh [--plugin <name|all>] [--python </path/to/python3>]"
      echo "Available plugins: graft-robotics, robot-md, graftfork, rtlab, microduck"
      echo "Requirements: Python 3.10+ with 'mcp' (and 'numpy' for rtlab: pip install mcp numpy)"
      exit 0
      ;;
    *) PYTHON_BIN="$1"; shift ;;
  esac
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "Error: python3 not found on PATH. Pass --python /path/to/python3." >&2
  exit 1
fi

TMP_DIR=""
cleanup() { [[ -n "$TMP_DIR" ]] && rm -rf "$TMP_DIR" || true; }
trap cleanup EXIT

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [[ -n "$SCRIPT_DIR" && -d "$SCRIPT_DIR/plugins" ]]; then
  SRC_ROOT="$SCRIPT_DIR"
else
  TMP_DIR="$(mktemp -d)"
  echo "Downloading craigm26/antigravity-plugins..."
  git clone --depth 1 --quiet https://github.com/craigm26/antigravity-plugins.git "$TMP_DIR/repo"
  SRC_ROOT="$TMP_DIR/repo"
fi

TARGET="${HOME}/.gemini/config/plugins"
mkdir -p "$TARGET"

if [[ "$PLUGIN" == "all" ]]; then
  LIST=(graft-robotics robot-md graftfork rtlab microduck)
else
  LIST=("$PLUGIN")
fi

for name in "${LIST[@]}"; do
  if [[ ! -d "$SRC_ROOT/plugins/$name" ]]; then
    echo "Unknown plugin: $name (available: graft-robotics, robot-md, graftfork, rtlab, microduck)" >&2
    exit 1
  fi
  rm -rf "$TARGET/$name"
  cp -r "$SRC_ROOT/plugins/$name" "$TARGET/$name"
  rm -rf "$TARGET/$name/app_src/node_modules" "$TARGET/$name/server/__pycache__"
  find "$TARGET/$name" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
  if [[ -f "$TARGET/$name/mcp_config.json" ]]; then
    sed -i "s|\"command\": \"python3\"|\"command\": \"${PYTHON_BIN}\"|g" "$TARGET/$name/mcp_config.json"
  fi
  echo "Installed $name -> $TARGET/$name (python: $PYTHON_BIN)"
  if [[ "$name" == "rtlab" ]]; then
    if ! "$PYTHON_BIN" -c "import mcp, numpy" 2>/dev/null; then
      echo "Note: rtlab requires Python 3.10+ with 'mcp' and 'numpy' (pip install mcp numpy)."
    fi
  fi
done

echo ""
echo "Done! Antigravity discovers plugins in ~/.gemini/config/plugins/ automatically."
echo "Microduck Bring-Up is a skill: just ask \"bring up my Microduck\"."
echo "Open RT Lab Workbench, Graft Robotics Workbench, Robot-MD Console, or GraftFork Inspector from the side pane '+' menu or sidebar."
