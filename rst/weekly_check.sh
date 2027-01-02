#!/bin/sh
# The weekly look at every released source (source_check.py), for the crontab of a user on the build computer. Writes status/ in this checkout and a log, and commits nothing.
# How it is installed: rst/README.md, "Every week".
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH" RST_DATA="${RST_DATA:-/mnt/scratch/rst-work/data}"
export RST_TMP="${RST_TMP:-$RST_DATA/tmp}"
if [ -z "$(ls "${RST_HOSTS:-$HOME/.cache/road-data-build/look}" 2>/dev/null)" ]; then
  echo "no notes of the hosts that turned us away on this computer; copy them from the Mac first (rst/README.md)" >&2
  exit 1
fi
mkdir -p status/log
exec 9> status/log/lock
flock -n 9 || { echo "another run is under way" >&2; exit 1; }
log="status/log/$(date +%F).txt"
nice -n 19 uv run -q python -m rst.source_check --threads 4 --minutes 50 > "$log" 2>&1 || { echo "stopped, see $PWD/$log" >&2; exit 1; }
