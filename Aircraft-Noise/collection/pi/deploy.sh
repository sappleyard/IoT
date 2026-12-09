#!/usr/bin/env bash
# Copies the collection code to the Pi and restarts its services.
set -euo pipefail

host=sebpi@sebpi
rsync -az --delete --exclude __pycache__ --exclude .DS_Store \
  "$(dirname "$0")/" "$host:aircraft-noise/"
echo "Copied to $host:aircraft-noise"

# Stops the services so systemd restarts them with the new code.
ssh "$host" 'pkill -u "$USER" -f "python3 -m aircraft_noise\." && echo "Services restarting" || true'
