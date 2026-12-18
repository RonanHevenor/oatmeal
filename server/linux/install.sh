#!/usr/bin/env bash
# Oatmeal server installer for Linux (systemd --user). Usage: install.sh [--dry-run] [uninstall]
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$HOME/.oatmeal/venv"
DATA="${OATMEAL_HOME:-$HOME/Oatmeal}"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/oatmeal.service"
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
write() {
  if [ "$DRY" = 1 ]; then printf '  would write %s:\n' "$1"; sed 's/^/    | /'; else mkdir -p "$(dirname "$1")"; cat >"$1"; fi
}

if [ "$ACTION" = uninstall ]; then
  say "Removing service and venv (recordings in $DATA are kept)"
  run systemctl --user disable --now oatmeal.service 2>/dev/null || true
  run rm -f "$UNIT"
  run systemctl --user daemon-reload
  run rm -rf "$VENV"
  exit 0
fi

# --- hardware ---
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then EXTRA=cuda; else EXTRA=cpu; fi
RAM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null || echo "?")
say "Hardware: $(uname -m), ${RAM_GB} GB RAM -> backend extra [$EXTRA]"

# --- uv ---
[ -x "$HOME/.local/bin/uv" ] && PATH="$HOME/.local/bin:$PATH"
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
if command -v ollama >/dev/null 2>&1; then
  say "Ollama: installed"
else
  say "Installing Ollama (official script; asks for sudo)"
  if [ "$DRY" = 1 ]; then run sh -c "curl -fsSL https://ollama.com/install.sh | sh"
  else curl -fsSL https://ollama.com/install.sh | sh; fi
fi
if [ "$DRY" = 0 ]; then
  for _ in $(seq 1 30); do curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1 && break; sleep 1; done
fi

# --- detection ---
if [ -x "$VENV/bin/oatmeal-server" ]; then
  DETECT="$("$VENV/bin/oatmeal-server" detect)"
else
  PY="$(command -v python3 || true)"
  if [ -n "$PY" ] && "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    DETECT="$(PYTHONPATH="$SRC" "$PY" -m oatmeal_server detect)"
  else
    DETECT="$(uv run --no-project --python 3.12 env PYTHONPATH="$SRC" python -m oatmeal_server detect)"
  fi
fi
field() {
  local py; py="$(command -v python3 || echo "$VENV/bin/python")"
  printf '%s' "$DETECT" | "$py" -c "import json,sys; v=json.load(sys.stdin)['$1']; print(str(v).lower() if isinstance(v,bool) else v)"
}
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

# --- systemd user unit ---
write "$UNIT" <<EOF
[Unit]
Description=Oatmeal meeting notes server
After=network-online.target

[Service]
Environment=OATMEAL_HOME=$DATA
ExecStart=$VENV/bin/oatmeal-server serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
say "Starting oatmeal.service"
run systemctl --user daemon-reload
run systemctl --user enable oatmeal.service
run systemctl --user restart oatmeal.service

if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null || echo no)" != yes ]; then
  say "To keep the server running while logged out: sudo loginctl enable-linger $USER"
fi

# --- Tailscale URL ---
if command -v tailscale >/dev/null 2>&1; then
  NAME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  IP="$(tailscale ip -4 2>/dev/null | head -1 || true)"
  say "Server URL for the apps:"
  [ -n "$NAME" ] && echo "  http://$NAME:$PORT"
  [ -n "$IP" ] && echo "  http://$IP:$PORT"
else
  say "Tailscale not found. Server URL: http://$(hostname):$PORT"
fi
say "Notes: $DATA   Log: journalctl --user -u oatmeal"
