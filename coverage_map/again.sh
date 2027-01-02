#!/bin/bash
# Steps 1 to 7 of README.md in one go, one step at a time: the map and the comparison for the sources that the page lists now. Half an hour, up to 17 GB of memory, 3 threads.
#   bash coverage_map/again.sh [step]  writes to $COVERAGE_MAP and website/osm_comparison.json, stops at the first fault; what each step said is in $COVERAGE_MAP/logs. step: goes on from there, by the names below
# Then website/map_files.py <name>, with the name in the last line, build.py, check.py, and the upload of the tiles before the site goes out.
# SKIP="osm-strokes osm-match" leaves these steps out: website/new_edition.sh has them from the server.
# To leave the shared folder as it is, set COVERAGE_MAP to a new one with tmp/outlines-overture.pmtiles copied into it and links to points, borders.parquet, overture_limits and overture_outlines: those are only read.
# Between two editions the rules, records and km of the next one are already here, and the map would follow them: some sources would be drawn otherwise than the page says. So for a correction of the live edition set RULES to a
# clone of this repo at the commit that brought the live map (git log -S<name of the tiles> -- website/map_files.json): the lines are then taken as they were there.
set -eu
cd "$(dirname "$0")/.."
RULES="${RULES:-.}"
export COVERAGE_MAP="${COVERAGE_MAP:?set COVERAGE_MAP to the folder of the map}" NUMBA_NUM_THREADS=3 OMP_NUM_THREADS=3
mkdir -p "$COVERAGE_MAP/logs"
from="${1:-}"
step() {
  if [ -n "$from" ] && [ "$from" != "$1" ]; then return; fi
  from=""
  case " ${SKIP:-} " in *" $1 "*) echo "left out: $1"; return ;; esac
  local log="$COVERAGE_MAP/logs/$1.txt"; shift
  echo "$(date +%T) $*"
  nice "$@" > "$log" 2>&1 || { tail -20 "$log"; echo "STOPPED, see $log"; exit 1; }
}
py() { local name=$1 with=$2; shift 2; step "$name" uv run --no-project --with "$with" python "$@"; }

step sources uv run -q python website/map_files.py --sources
py strokes duckdb,pyyaml,numpy,numba,shapely,pyarrow,certifi,protego "$RULES/coverage_map/strokes.py"
py match pyarrow,pyyaml,numpy,numba coverage_map/match.py world
py pyramid duckdb,pyyaml,numpy,pandas,shapely,pyarrow,pmtiles coverage_map/pyramid.py world
step assemble uv run -q python coverage_map/assemble.py
py squares duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles coverage_map/outlines.py squares
py osm-strokes duckdb,pyyaml,numpy,numba,shapely,pyarrow,certifi,protego "$RULES/coverage_map/osm_figures.py" strokes
py osm-match duckdb,pyyaml,numpy,numba,shapely,pyarrow,pmtiles coverage_map/osm_figures.py match
py comparison duckdb,pyyaml,numpy,pandas,shapely,pyarrow,pmtiles website/osm_comparison.py
echo "$(date +%T) done: $(cd "$COVERAGE_MAP/page" && ls -t coverage-*.pmtiles | head -1)"
