#!/usr/bin/env bash
# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
# Explicit root-only host service installation; never called by Flask startup.
# Provision a restricted Unix socket bridge and a read-only private LAN HTTP
# status listener. No accounts, passwords, certificates, TLS or proxy are created.
set -Eeuo pipefail
umask 077
ROOT_DIR=/root/WorkoutTracker
LAN_ADDRESS=10.0.69.9
APP_URL=http://10.0.69.9:8000
STATUS_PORT=8001
while (( $# )); do
    [[ $# -ge 2 ]] || { echo 'Installer options require values.' >&2; exit 2; }
    case "$1" in
        --root) ROOT_DIR=$2 ;;
        --lan-address) LAN_ADDRESS=$2 ;;
        --app-url) APP_URL=$2 ;;
        --status-port) STATUS_PORT=$2 ;;
        *) echo 'Unknown installer argument' >&2; exit 2 ;;
    esac
    shift 2
done
[[ "$(id -u)" == 0 ]] || { echo 'One-time host installation requires root over SSH.' >&2; exit 1; }
for cmd in python3 docker systemctl git; do command -v "$cmd" >/dev/null; done
[[ "$ROOT_DIR" == /* && -d "$ROOT_DIR/app/.git" && ! -L "$ROOT_DIR/app" && ! -L "$ROOT_DIR/app/.git" && -f "$ROOT_DIR/.env" && ! -L "$ROOT_DIR/.env" && -d "$ROOT_DIR/data/storage/config" ]] || { echo 'Existing installation required; storage will not be initialized.' >&2; exit 1; }
# Only root's explicit installer runs this helper. Isolated mode keeps the
# caller's working directory and PYTHONPATH out of the privileged imports.
exec python3 -I "$(dirname -- "$0")/install_updater.py" "$ROOT_DIR" "$LAN_ADDRESS" "$APP_URL" "$STATUS_PORT"
