#!/usr/bin/env bash
# Installs the collection services on the Pi. Safe to run again.
# Sets the receiver location, allows serial port access, keeps logs and starts the services.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this with sudo: sudo bash $0" >&2
  exit 1
fi
user=${SUDO_USER:?run this with sudo from your normal account, not as root}
pi_dir=$(cd "$(dirname "$0")/.." && pwd)

loc=$(python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(d["lat"], d["lon"])' \
  "$pi_dir/location.json") || { echo "Need $pi_dir/location.json (see README)" >&2; exit 1; }
readsb-set-location $loc

apt-get install -y python3-serial sqlite3
usermod -aG dialout "$user"

# Keeps system logs on disk, capped at 100 MB.
mkdir -p /var/log/journal /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=100M\n' \
  > /etc/systemd/journald.conf.d/50-aircraft-noise.conf
systemd-tmpfiles --create --prefix /var/log/journal
systemctl restart systemd-journald
journalctl --flush   # start writing to disk now

for unit in adsb-logger bridge-link; do
  sed -e "s|@USER@|$user|g" -e "s|@PI_DIR@|$pi_dir|g" \
    "$pi_dir/setup/$unit.service" > "/etc/systemd/system/$unit.service"
done
systemctl daemon-reload
systemctl enable adsb-logger bridge-link
systemctl restart adsb-logger bridge-link
systemctl --no-pager --lines=3 status adsb-logger bridge-link || true
echo
echo "Logs: journalctl -u adsb-logger -u bridge-link -f"
