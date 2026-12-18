#!/usr/bin/env bash
# Oatmeal server installer for macOS. Usage: install.sh [--dry-run] [uninstall]
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$HOME/.oatmeal/venv"
DATA="${OATMEAL_HOME:-$HOME/Oatmeal}"
LABEL="com.oatmeal.server"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/oatmeal.log"
PORT="${OATMEAL_PORT:-8765}"
OLLAMA_URL="${OATMEAL_OLLAMA_URL:-http://127.0.0.1:11434}"
DRY=0
ACTION=install

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    uninstall) ACTION=uninstall ;;
    *) echo "usage: $0 [--dry-run] [uninstall]" >&2; exit 2 ;;
  esac
done

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
run() { if [ "$DRY" = 1 ]; then printf '  would run: %s\n' "$*"; else "$@"; fi; }
write() { # write <path> (content on stdin)
  if [ "$DRY" = 1 ]; then printf '  would write %s:\n' "$1"; sed 's/^/    | /'; else mkdir -p "$(dirname "$1")"; cat >"$1"; fi
}

if [ "$ACTION" = uninstall ]; then
  say "Removing LaunchAgent and venv (recordings in $DATA are kept)"
  run launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  run rm -f "$PLIST"
  run rm -rf "$VENV"
  exit 0
fi

# --- hardware ---
if [ "$(uname -m)" = arm64 ]; then EXTRA=mlx,menubar; else EXTRA=cpu,menubar; fi
say "Hardware: $(uname -m), $(( $(sysctl -n hw.memsize) / 1073741824 )) GB RAM -> extras [$EXTRA]"

# --- uv ---
if ! command -v uv >/dev/null 2>&1; then
  for p in "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv; do
    [ -x "$p" ] && PATH="$(dirname "$p"):$PATH" && break
  done
fi
if command -v uv >/dev/null 2>&1; then
  say "uv: $(command -v uv)"
else
  say "Installing uv"
  if [ "$DRY" = 1 ]; then run sh -c "curl -LsSf https://astral.sh/uv/install.sh | sh"
  else curl -LsSf https://astral.sh/uv/install.sh | sh; fi
  PATH="$HOME/.local/bin:$PATH"
fi

# --- venv + package ---
if [ -x "$VENV/bin/python" ]; then say "venv exists: $VENV"; else say "Creating venv $VENV"; run uv venv --python 3.12 "$VENV"; fi
say "Installing oatmeal-server[$EXTRA]"
run uv pip install --python "$VENV/bin/python" --reinstall-package oatmeal-server "${SRC}[${EXTRA}]"

# --- Ollama ---
if command -v ollama >/dev/null 2>&1 || [ -d /Applications/Ollama.app ]; then
  say "Ollama: installed"
elif command -v brew >/dev/null 2>&1; then
  say "Installing Ollama (brew)"
  run brew install ollama
  run brew services start ollama
else
  say "Installing Ollama.app"
  if [ "$DRY" = 1 ]; then run sh -c "curl -fsSL https://ollama.com/download/Ollama-darwin.zip | ditto -x -k - /Applications && open -a Ollama"
  else
    tmp="$(mktemp -d)"
    curl -fsSL -o "$tmp/Ollama.zip" https://ollama.com/download/Ollama-darwin.zip
    ditto -x -k "$tmp/Ollama.zip" /Applications
    rm -rf "$tmp"
    open -a Ollama
  fi
fi
if [ "$DRY" = 0 ]; then
  for _ in $(seq 1 30); do curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1 && break; sleep 1; done
fi

# --- detection (backend + LLM) ---
if [ -x "$VENV/bin/oatmeal-server" ]; then
  DETECT="$("$VENV/bin/oatmeal-server" detect)"
else  # dry run before the venv exists: detection is stdlib-only
  PY="$(command -v python3 || true)"
  if [ -n "$PY" ] && "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    DETECT="$(PYTHONPATH="$SRC" "$PY" -m oatmeal_server detect)"
  else
    DETECT="$(uv run --no-project --python 3.12 env PYTHONPATH="$SRC" python -m oatmeal_server detect)"
  fi
fi
field() { printf '%s' "$DETECT" | python3 -c "import json,sys; v=json.load(sys.stdin)['$1']; print(str(v).lower() if isinstance(v,bool) else v)"; }
BACKEND="$(field backend)"; LLM="$(field llm)"; PULLED="$(field llm_pulled)"
say "Detected: backend=$BACKEND whisper=$(field whisper_model) llm=$LLM (pulled: $PULLED)"

if [ "$PULLED" != true ]; then
  say "Pulling $LLM"
  run ollama pull "$LLM"
fi

say "Whisper model"
run "$VENV/bin/oatmeal-server" prefetch

# --- config (keeps an existing token) ---
TOKEN=""
if [ -f "$DATA/config.toml" ]; then TOKEN="$(sed -n 's/^token *= *"\(.*\)"/\1/p' "$DATA/config.toml" | head -1)"; fi
{
  echo "# Written by install.sh; OATMEAL_* env vars override."
  echo "backend = \"$BACKEND\""
  echo "llm = \"$LLM\""
  echo "port = $PORT"
  echo "ollama_url = \"$OLLAMA_URL\""
  [ -n "$TOKEN" ] && echo "token = \"$TOKEN\""
  [ -n "${OATMEAL_WHISPERCPP_MODEL:-}" ] && echo "whispercpp_model = \"$OATMEAL_WHISPERCPP_MODEL\""
  true
} | write "$DATA/config.toml"

# --- LaunchAgent ---
write "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>$VENV/bin/oatmeal-server</string><string>serve</string></array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>OATMEAL_HOME</key><string>$DATA</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Interactive</string>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
say "Starting $LABEL"
run launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
if [ "$DRY" = 0 ]; then  # bootout returns before the old process has finished shutting down
  for _ in $(seq 1 30); do launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || break; sleep 1; done
fi
run launchctl bootstrap "gui/$(id -u)" "$PLIST"

# --- Tailscale URL ---
TS=""
for c in tailscale /Applications/Tailscale.app/Contents/MacOS/Tailscale; do
  command -v "$c" >/dev/null 2>&1 && TS="$c" && break
done
if [ -n "$TS" ]; then
  NAME="$("$TS" status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  IP="$("$TS" ip -4 2>/dev/null | head -1 || true)"
  say "Server URL for the apps:"
  [ -n "$NAME" ] && echo "  http://$NAME:$PORT"
  [ -n "$IP" ] && echo "  http://$IP:$PORT"
else
  say "Tailscale not found. Server URL: http://$(scutil --get LocalHostName 2>/dev/null || hostname).local:$PORT"
fi
say "Notes: $DATA   Log: $LOG"
