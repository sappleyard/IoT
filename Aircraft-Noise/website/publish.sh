#!/usr/bin/env bash
# Rebuilds the public site and pushes it to GitHub Pages. Runs nightly.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
pages="$here/pages"     # local copy of the site repository
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/aircraft_pages -o IdentitiesOnly=yes"

git -C "$pages" pull --quiet --ff-only
# Copies the pages but keeps the generated data files.
rsync -a --delete --exclude .git --exclude data/passes.json --exclude data/outlook.json \
  "$here/site/" "$pages/"
nice -n 19 python3 "$here/export.py" "$pages/data/passes.json"
# If the forecast fails, keeps yesterday's and still publishes the passes.
nice -n 19 python3 "$here/forecast/forecast.py" "$pages/data/outlook.json" || echo "Forecast failed"

git -C "$pages" add -A
if git -C "$pages" diff --cached --quiet; then
    echo "Nothing new"
else
    git -C "$pages" commit --quiet -m "Passes to $(date -d yesterday +%F)"
    git -C "$pages" push --quiet
    echo "Published"
fi
