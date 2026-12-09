#!/usr/bin/env bash
# Builds and flashes the bridge or a node firmware.
# Usage: ./flash.sh bridge|node [pi|<port>]
# Both nodes run the same firmware and are told apart by their MAC address.
set -euo pipefail
cd "$(dirname "$0")"

board=${1:-}
where=${2:-}
if [[ $board != bridge && $board != node ]]; then
  echo "Usage: $0 bridge|node [pi|<port>]" >&2
  exit 1
fi
command -v idf.py >/dev/null || . ~/esp/esp-idf/export.sh >/dev/null

# Makes the shared radio encryption keys the first time. Every board needs the same keys.
secrets=common/include/secrets.h
if [[ ! -f $secrets ]]; then
  python3 - "$secrets" <<'PY'
import secrets, sys
key = lambda: ", ".join(f"0x{b:02X}" for b in secrets.token_bytes(16))
open(sys.argv[1], "w").write(
    "// ESP-NOW encryption keys made by flash.sh. Keep out of git. Every board needs the same keys.\n"
    "#pragma once\n#include <stdint.h>\n"
    f"static const uint8_t ESPNOW_PMK[16] = {{{key()}}};\n"
    f"static const uint8_t ESPNOW_LMK[16] = {{{key()}}};\n")
PY
  echo "Made new encryption keys in $secrets: reflash all three boards with them."
fi

idf.py -C "$board" build

if [[ $where != pi ]]; then
  idf.py -C "$board" ${where:+-p "$where"} flash
  exit
fi

# Copies the build to the Pi and flashes it there, pausing the services that use the port.
host=sebpi@sebpi
files=(flash_args $(awk '/^0x/ {print $2}' "$board/build/flash_args"))
ssh "$host" 'rm -rf esp-flash && mkdir esp-flash'
(cd "$board/build" && tar cf - "${files[@]}") | ssh "$host" 'tar xf - -C esp-flash'
ssh "$host" '
  set -e
  [[ -x ~/esptool-venv/bin/esptool ]] || { python3 -m venv ~/esptool-venv && ~/esptool-venv/bin/pip install -q esptool; }
  port=$(ls /dev/ttyUSB* 2>/dev/null | head -1)
  [[ -n $port ]] || { echo "No ESP32 found on the Pi (some USB-C cables are charge-only)." >&2; exit 1; }
  pause=~/aircraft-noise-data/PAUSED
  was_paused=0; [[ -e $pause ]] && was_paused=1
  mkdir -p ~/aircraft-noise-data && touch $pause && sleep 3   # let the services release the port
  cd esp-flash
  ~/esptool-venv/bin/esptool --chip esp32 --port "$port" --baud 460800 write-flash @flash_args || rc=$?
  [[ $was_paused == 1 ]] || rm -f $pause
  exit ${rc:-0}
'
