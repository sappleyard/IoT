#!/usr/bin/env bash
# Copies the website code to the Pi. The next nightly publish uses it.
set -euo pipefail

host=sebpi@sebpi
# Leaves the Pi's copy of the site and its log in place.
rsync -az --delete --exclude __pycache__ --exclude .DS_Store --exclude pages --exclude preview --exclude publish.log \
  "$(dirname "$0")/" "$host:aircraft-website/"
echo "Copied to $host:aircraft-website"
