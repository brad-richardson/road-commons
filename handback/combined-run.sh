#!/bin/bash
# The combined tables of all kinds of one finished edition. Nothing here uploads, and nothing is written into the edition's folder.
#   handback/combined-run.sh <folder of the edition> <folder to write to>
#   for example, without waiting:  nohup handback/combined-run.sh /data/release/2026-12-25.0 /data/combined/2026-12-25.0 > combined.log 2>&1 &
# The log ends with "exit 0" if every row, km, key and value was compared and found the same; else no file has its final name (they end in .part).
# From the environment: RST_THREADS (6), RST_MEMORY (12GB), RST_TMP (what DuckDB puts aside; <folder to write to>.tmp).
# Editions of before have to lie beside this one if its index names tables of theirs. Needs free: the bytes of all tables in the output folder (22 GB), and some 5 GB in RST_TMP (4.6 GB were used with RST_MEMORY=4GB).
set -euo pipefail
trap 'echo "exit $?"' EXIT
[ $# = 2 ] || { echo "two folders, please: the edition, and where to write"; exit 2; }
[ -f "$1/index.csv" ] || { echo "$1 is no finished edition: no index.csv"; exit 2; }
ED="$(cd "$1" && pwd)"
mkdir -p "$2"
OUT="$(cd "$2" && pwd)"
cd "$(dirname "$0")/.."
export RST_THREADS="${RST_THREADS:-6}" RST_MEMORY="${RST_MEMORY:-12GB}" RST_TMP="${RST_TMP:-$OUT.tmp}"
state() { (cd "$ED" && find . -exec ls -ldn {} + | awk '{$2 = ""; print}' | sort | cksum); }   # names, sizes and times; not the number of links, which the build of the next edition raises
BEFORE="$(state)"
echo "$(date) $ED to $OUT, $RST_THREADS threads, $RST_MEMORY, at $(git rev-parse --short HEAD)"
df -h "$OUT" "$(dirname "$RST_TMP")"
uv run python -u -m rst.combined "$ED" "$OUT"
[ "$(state)" = "$BEFORE" ] || { echo "the folder of the edition is not as it was before; somebody wrote into it"; exit 1; }
rmdir "$RST_TMP" 2>/dev/null || true
find "$OUT" -type f -exec ls -l {} +
echo "$(date) done"
