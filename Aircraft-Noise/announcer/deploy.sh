#!/usr/bin/env bash
# Copies the announcer to the Pi and restarts it.
set -euo pipefail

host=sebpi@sebpi
# Leaves the Pi's own Python environment in place.
rsync -az --delete --exclude __pycache__ --exclude .DS_Store --exclude .venv \
  "$(dirname "$0")/" "$host:aircraft-announcer/"
echo "Copied to $host:aircraft-announcer"

# Stops the service so systemd restarts it with the new code.
# "[p]ython" stops the pattern matching this command's own shell.
ssh "$host" 'pkill -u "$USER" -f "[p]ython -m aircraft_announcer" && echo "Announcer restarting" || true'
