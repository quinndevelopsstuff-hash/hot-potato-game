#!/usr/bin/env bash
# Hot Potato: one-shot setup for a Raspberry Pi (Raspberry Pi OS, 64-bit).
#
#   sudo ./setup.sh
#
# Safe to run again after every `git pull`. It:
#   1. installs python3-venv if missing
#   2. creates .venv in this folder and installs requirements.txt
#   3. writes + enables + restarts the systemd service "hotpotato"
#   4. exposes the game publicly with Tailscale Funnel on port 10000
#      (only ADDS that one funnel; your other serve/funnel config is untouched)
#   5. prints the public URL
set -euo pipefail

# ---- settings you might change ----------------------------------------------
PORT=5077            # local port the game listens on (127.0.0.1 only)
FUNNEL_PORT=10000    # public HTTPS port. Funnel only allows 443, 8443 or 10000.
SERVICE=hotpotato
# -----------------------------------------------------------------------------

if [[ $EUID -ne 0 ]]; then
  echo "Please run with sudo:  sudo ./setup.sh" >&2
  exit 1
fi

# The service runs as the normal user who called sudo, never as root.
RUN_USER="${SUDO_USER:-}"
if [[ -z "$RUN_USER" || "$RUN_USER" == "root" ]]; then
  echo "Run this with sudo from your normal user account (not as root directly)," >&2
  echo "so the game can run as that user." >&2
  exit 1
fi

# Absolute path of the folder this script lives in (= the repo).
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"
echo "==> Repo: $REPO_DIR   (service user: $RUN_USER)"

# ---- 1. python3-venv ---------------------------------------------------------
if ! dpkg -s python3-venv >/dev/null 2>&1; then
  echo "==> Installing python3-venv"
  apt-get update
  apt-get install -y python3-venv
else
  echo "==> python3-venv already installed"
fi

# ---- 2. virtualenv + packages (as the normal user) --------------------------
if [[ ! -x "$REPO_DIR/.venv/bin/python" ]]; then
  echo "==> Creating .venv"
  sudo -u "$RUN_USER" python3 -m venv "$REPO_DIR/.venv"
fi
# In case an earlier run created files as root, give them back to the user.
chown -R "$RUN_USER": "$REPO_DIR/.venv"
echo "==> Installing Python packages"
sudo -u "$RUN_USER" "$REPO_DIR/.venv/bin/pip" install --quiet --upgrade pip
sudo -u "$RUN_USER" "$REPO_DIR/.venv/bin/pip" install --quiet -r "$REPO_DIR/requirements.txt"

# ---- 3. systemd service -------------------------------------------------------
echo "==> Writing /etc/systemd/system/$SERVICE.service"
cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Hot Potato party game
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$REPO_DIR
Environment=HOTPOTATO_PORT=$PORT
Environment=PYTHONUNBUFFERED=1
ExecStart=$REPO_DIR/.venv/bin/python $REPO_DIR/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null 2>&1
systemctl restart "$SERVICE"
sleep 1
if systemctl is-active --quiet "$SERVICE"; then
  echo "==> Service $SERVICE is running"
else
  echo "!! Service $SERVICE failed to start. Check: journalctl -u $SERVICE -n 50" >&2
fi

# ---- 4. Tailscale Funnel -------------------------------------------------------
# This only adds/updates the handler for port $FUNNEL_PORT. It does NOT reset
# anything, so your existing 443 / 8443 serve + funnel setup stays as it is.
URL=""
if command -v tailscale >/dev/null 2>&1; then
  echo "==> Exposing with Tailscale Funnel on :$FUNNEL_PORT"
  if ! tailscale funnel --bg --https="$FUNNEL_PORT" "http://127.0.0.1:$PORT"; then
    echo "!! 'tailscale funnel' failed. Is Funnel enabled for this machine in your" >&2
    echo "   tailnet policy? The game still runs locally on 127.0.0.1:$PORT." >&2
  fi

  # Ask tailscale for this machine's DNS name, e.g. "fivepi.tail1234.ts.net."
  DNS_NAME="$(tailscale status --json 2>/dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  if [[ -n "$DNS_NAME" ]]; then
    URL="https://$DNS_NAME:$FUNNEL_PORT"
  fi
else
  echo "!! tailscale is not installed; skipping Funnel." >&2
fi

# ---- 5. done --------------------------------------------------------------------
echo
echo "================================================================"
if [[ -n "$URL" ]]; then
  echo "  Hot Potato is live at:  $URL"
else
  echo "  Hot Potato runs locally at http://127.0.0.1:$PORT"
  echo "  (couldn't work out the public Tailscale URL)"
fi
echo
echo "  Watch logs:     journalctl -u $SERVICE -f"
echo "  Update later:   ./update.sh"
echo "================================================================"
