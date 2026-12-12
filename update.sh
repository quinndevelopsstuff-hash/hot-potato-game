#!/usr/bin/env bash
# Hot Potato: pull the latest code and restart.
#
#   ./update.sh          (asks for your sudo password for the restart)
#
# If setup.sh itself changed (new service settings), run `sudo ./setup.sh`
# instead; it does everything this does and more.
set -euo pipefail

SERVICE=hotpotato
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

# Run git/pip as the normal user, even if this script was started with sudo,
# so files in the repo never end up owned by root.
if [[ $EUID -eq 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
  AS_USER=(sudo -u "$SUDO_USER")
  SUDO=()
else
  AS_USER=()
  SUDO=(sudo)
  [[ $EUID -eq 0 ]] && SUDO=()
fi

if [[ ! -x .venv/bin/pip ]]; then
  echo "No .venv yet. Run 'sudo ./setup.sh' first." >&2
  exit 1
fi

echo "==> git pull"
"${AS_USER[@]}" git pull --ff-only

echo "==> pip install -r requirements.txt"
"${AS_USER[@]}" .venv/bin/pip install --quiet -r requirements.txt

echo "==> restarting $SERVICE"
"${SUDO[@]}" systemctl restart "$SERVICE"
sleep 1
"${SUDO[@]}" systemctl --no-pager --lines=5 status "$SERVICE" || true
echo
echo "Done. Logs: journalctl -u $SERVICE -f"
