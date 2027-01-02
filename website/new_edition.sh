#!/bin/bash
# The site of a new edition, on the Mac: from the file that the server packed (handback/on-linux/edition.sh, its step site-pack) to "ready to publish", in one command:
#
#   ED=2026-12-28.0 RESULTS=~/Downloads/site-results.tar.gz SHA256=<as the server printed it> website/new_edition.sh
#
#   unpack       compares the SHA-256 and unpacks into $WORK/results
#   map          the tiles from the server's squares, in a folder of their own, $WORK/map; the shared folder of the map is only read
#   pages        edition.py: snapshot, comparison with OpenStreetMap, map, list of our files, pages, picture and check.py, in a copy; taken over only if nothing is wrong. EDITION_ARGS goes to it, such as "--accept <id>"
#   look         stops until the change is committed
#   tiles        asks for the files of the map at their address; if they are not there, says how the server sends them    only with --upload
#   tables       sends the edition from $RELEASE if it and the storage key are on this computer; else it is online    only with --upload
#   show         asks for every file at its address, then builds and checks the pages again
#   look-again   stops until that change is committed
#   try          release.py --dry-run
#   publish      release.py copies into the public repo. A person looks, commits and pushes there                 only with --publish
#   after        when it is online: downloads with other people's programs, all addresses, the whole map file
#
# It stops at the first fault, and the same command goes on from there. --list what is done, --from <step> this step again and those after it. The two flags are separate yeses.
# LIST in snapshot.py has to be the list of the new edition before the server's work on the site begins. RUNBOOK.md has the whole way.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${ED:?the name of the edition}"
SHARED=${COVERAGE_MAP:-/Volumes/external-disk/road-commons-coverage}
WORK=${WORK:-$SHARED/edition-$ED} PUBLIC=${PUBLIC:-$HOME/dev/road-commons}
STEPS="unpack map pages look tiles tables show look-again try publish after"
MARKS=$WORK/steps
. handback/on-linux/steps.sh
options "$@"
export COVERAGE_MAP=$WORK/map
WITH=duckdb,numpy,pandas,shapely,pyarrow,pmtiles
py() { uv run -q "$@"; }
tiles() { (cd "$COVERAGE_MAP/page" && ls -t coverage-*.pmtiles | head -1); }

unpack() {
  : "${RESULTS:?the file from the server}" "${SHA256:?its SHA-256, as the server printed it}"
  local is; is=$(shasum -a 256 "$RESULTS" | cut -d' ' -f1)
  [ "$is" = "$SHA256" ] || { echo "$RESULTS has the SHA-256 $is, not $SHA256"; exit 1; }
  rm -rf "$WORK/results.part" "$WORK/results"; mkdir -p "$WORK/results.part"; tar -xzf "$RESULTS" -C "$WORK/results.part"; mv "$WORK/results.part" "$WORK/results"
  [ -f "$WORK/results/edition/$ED/index.csv" ] || { echo "this is not the edition $ED: $(ls "$WORK/results/edition")"; exit 1; }
  if [ -s "$WORK/results/losses.txt" ]; then echo "to look at, or \`pages\` stops:"; cat "$WORK/results/losses.txt"; fi
}
map() {
  local f
  rm -rf "$COVERAGE_MAP"; mkdir -p "$COVERAGE_MAP/tmp" "$COVERAGE_MAP/tiles14" "$COVERAGE_MAP/osm_figures"
  for f in points borders.parquet overture_limits overture_outlines; do [ -e "$SHARED/$f" ] || { echo "missing: $SHARED/$f"; exit 1; }; ln -s "$SHARED/$f" "$COVERAGE_MAP/$f"; done
  cp "$SHARED/tmp/outlines-overture.pmtiles" "$COVERAGE_MAP/tmp/"
  cp "$WORK"/results/strokes.json "$WORK"/results/public_*.json "$COVERAGE_MAP/"
  cp -R "$WORK/results/tiles14/world" "$COVERAGE_MAP/tiles14/world"
  cp -R "$WORK/results/osm_figures/tiles14" "$WORK/results/osm_figures/pairs" "$WORK/results/osm_figures/sources.json" "$COVERAGE_MAP/osm_figures/"
  SKIP="osm-strokes osm-match comparison" bash coverage_map/again.sh pyramid   # the comparison is made with the new snapshot, in the next step
}
pages() {
  # shellcheck disable=SC2086
  py --with "$WITH" python website/edition.py "$WORK/results/edition/$ED" --results "$WORK/results" --tiles "$(tiles)" ${EDITION_ARGS:-}
}
committed() {
  [ -z "$(git status --porcelain)" ] || { git status --short; echo "Look at the change (git diff --stat; website/serve.py shows the page) and commit it"; exit 1; }
}
setting() { python3 -c 'import json, sys; print(json.load(open("website/map_files.json", encoding="utf-8"))[sys.argv[1]])' "$1"; }
send_tiles() {
  if py python website/map_files.py --check; then echo "they are there already"; exit 0; fi
  # shellcheck disable=SC2086
  python3 rst/publish_map.py website/map_files.json "$COVERAGE_MAP/page" ${STREETS:-}
  echo "They are not online yet, and the storage key is on the server. Copy them there with website/map_files.json, into one folder, and run there:"
  echo "  python3 rst/publish_map.py <folder>/map_files.json <folder> --lists <release> --upload"
  exit 1
}
online() { py python -c 'import json, sys, urllib.request as u; from rst import hosting, public_names; print(public_names.ours(json.load(u.urlopen(u.Request(hosting.BASE + "/latest/latest.json?check=" + sys.argv[1], headers={"User-Agent": "road-commons-check/1"}), timeout=60)))["edition"])' "$(date +%s)"; }
send_tables() {
  local is; is=$(online); if [ "$is" = "$ED" ]; then echo "$ED is online"; exit 0; fi
  [ -n "${RELEASE:-}" ] || { echo "online is $is. Send $ED from the server (handback/on-linux/edition.sh --upload), or set RELEASE to the folder that has $ED, latest/ and every *.uploaded.csv"; exit 1; }
  python3 rst/publish_r2.py "$RELEASE" --edition "$ED" --upload
}
show() {
  py python website/our_files.py --show
  [ "$(python3 -c 'import json; print(json.load(open("website/our_files.json", encoding="utf-8"))["edition"])')" = "$ED" ] || { echo "the newest edition online is not $ED"; exit 1; }
  py python website/build.py; py python website/check.py
}
after() {
  [ -z "$(git -C "$PUBLIC" status --porcelain)" ] && [ "$(git -C "$PUBLIC" rev-parse HEAD)" = "$(git -C "$PUBLIC" rev-parse '@{upstream}')" ] || { echo "first look, commit and push in $PUBLIC; the site takes a few minutes then. After that the same command"; exit 1; }
  py python website/map_files.py --check
  py --with pandas --with pyarrow --with requests --with pyogrio python website/programs.py
  py python website/addresses.py
}
halt() { echo; echo "NOT DONE: $1"; exit 0; }

echo "the site of $ED, in $WORK, at $(git rev-parse --short HEAD)"
step unpack unpack
step map map
step pages pages
step look committed
if [ -z "$UPLOAD" ] && ! { is_done tiles && is_done tables; }; then halt "the upload of the tiles ($(setting name)), and of the edition if the server has not sent it. After a yes of the owner: the same command with --upload"; fi
step tiles send_tiles
step tables send_tables
step show show
step look-again committed
step try py python website/release.py --dry-run "$PUBLIC"
if [ -z "$PUBLISH" ] && ! is_done publish; then halt "the copy into $PUBLIC. After a yes of the owner: the same command with --publish"; fi
step publish py python website/release.py "$PUBLIC"
step after after
echo "$ED is online"
