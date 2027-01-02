#!/bin/bash
# What the website and its map need from the data of an edition, made on Buildhost, one step at a time:   handback/on-linux/site.sh <step>
#
#   prepare      the programs, the free space, the files that were copied here, and a copy of the code with the rules of the edition          1 minute
#   snapshot     what the page says of each source: rows, km, kinds, years, publish-check                              out/snapshot.json, losses.txt
#   ledger       km of surface, lanes and width where the edition's table of them lacks a new source                        out/attributes.csv
#   strokes      the lines of all sources on the page, sorted by place                                          out/strokes.json, public_*.json
#   match        the same held against Overture's roads; deletes the sorted lines afterwards                            out/tiles14/world/
#   osm-strokes  our lines with a limit                                                                                out/osm_figures/sources.json
#   osm-match    the same held against OpenStreetMap's limits; deletes these lines afterwards                      out/osm_figures/{tiles14,pairs}/
#   edition      compares the folder of the edition with its index, copies all of it but the tables                out/edition/, out/our_files.json
#   pack         one file to copy to the Mac, and its SHA-256                                                              site-results.tar.gz
#   all          all of them, in this order. After a stop: the step that stopped again, then those after it
#
# Programs: uv, git, tar, as for run.sh; nice, ionice and taskset are used if they are there. Nothing else: tippecanoe, fonts and Chrome are not needed, because the tiles, the comparison and the pages are made on the Mac.
# Copy first: the folder overture_limits/world of the map (Mac: $COVERAGE_MAP/overture_limits/world, 78 MB) to $SITE/map/overture_limits/world. The points of Overture's roads are read from $POINTS.
# Reads $WORK/data, $WORK/release/$ED and $POINTS. Writes only below $SITE; uv may add packages to its own store. Asks no publisher, uploads nothing. Each step logs to $SITE/log/<step>.log and stops at the first fault,
# also when less than $FLOOR GB are free on the disk. 6 cores at most, by 4 threads in DuckDB or 3 processes; DuckDB takes 6 GB at most, strokes about 8 GB in all.
set -euo pipefail
cd "$(dirname "$0")/../.."
WORK=${WORK:-/mnt/scratch/rst-work}
BACKUP=${BACKUP:-/mnt/share/road-data-build-backup-2026-12-23}
SITE=${SITE:-$WORK/site}
POINTS=${POINTS:-$WORK/coverage/points/world}
ED=${ED:-2026-12-24}
RULES=${RULES:-0490076}   # the commit that the edition was built from: its records, pipelines, rules and km count here, and not those that came later for the next one
FLOOR=${FLOOR:-45}
step=${1:?which step? See the head of this file}
OUT=$SITE/out CODE=$SITE/code
mkdir -p "$SITE/log" "$SITE/tmp" "$OUT" "$SITE/map/tmp"
export RST_DATA=${RST_DATA:-$WORK/data} RST_TMP=$SITE/tmp TMPDIR=$SITE/tmp RST_HELD=$BACKUP/road-attributes COVERAGE_MAP=$SITE/map RST_MAP=$SITE/map RST_QUIET=$SITE/QUIET
export RST_THREADS=4 RST_MEMORY=6GB RST_NO_REQUESTS=1 NUMBA_NUM_THREADS=3 OMP_NUM_THREADS=3 PYTHONUNBUFFERED=1
LOW="nice -n 19"
if command -v ionice > /dev/null; then LOW="$LOW ionice -c3"; fi
if command -v taskset > /dev/null; then LOW="$LOW taskset -c 0-5"; fi
PY="uv run --frozen --with numba --with shapely --with pyarrow python"   # with DuckDB and numpy as in uv.lock, so that DuckDB finds its extensions here
free_gb() { df -Pk "$SITE" | awk 'NR == 2 {print int($4 / 1e6)}'; }

if [ "$step" = all ]; then
  for s in prepare snapshot ledger strokes match osm-strokes osm-match edition pack; do bash handback/on-linux/site.sh $s; done
  exit
fi
case $step in prepare|snapshot|ledger|strokes|match|osm-strokes|osm-match|edition|pack) ;; *) echo "no such step: $step"; exit 1 ;; esac
exec > >(tee -a "$SITE/log/$step.log") 2>&1
begin=$(date +%s)
trap 'code=$?; echo "$(date) $step: exit $code after $((($(date +%s) - begin) / 60)) min, $(free_gb) GB free"' EXIT
echo "$(date) $step, at $(git rev-parse --short HEAD), $(uname -sm)"

need() {   # stops before the work if it would not fit
  if [ "$(free_gb)" -lt $((FLOOR + $1)) ]; then echo "$(free_gb) GB free at $SITE; this step wants $1 above the $FLOOR that have to stay"; exit 1; fi
}
end() { kill -TERM -- "-$1" 2> /dev/null || kill -TERM "$1" 2> /dev/null || true; }   # the program and all that it started
run() {   # a program in the copy of the code, watched: it is ended when the disk gets too full
  local code=0
  echo "== $*"
  set -m
  (cd "$CODE" && exec $LOW "$@") &
  local pid=$!
  set +m
  trap 'end '$pid'; exit 130' INT TERM
  while kill -0 $pid 2> /dev/null; do
    if [ "$(free_gb)" -lt "$FLOOR" ]; then echo "less than $FLOOR GB free: ended"; end $pid; wait $pid || true; exit 1; fi
    sleep "${EVERY:-5}"
  done
  wait $pid || code=$?
  trap - INT TERM
  if [ $code != 0 ]; then echo "it ended with $code"; exit $code; fi
}

case $step in
prepare)
  for p in uv git tar; do command -v $p > /dev/null || { echo "missing: $p"; exit 1; }; done
  need 11
  for f in "$RST_DATA/out" "$RST_DATA/raw" "$WORK/release/$ED/index.csv" "$WORK/release/$ED.checks.csv" "$WORK/release/latest/latest.json" "$POINTS" "$SITE/map/overture_limits/world"; do [ -e "$f" ] || { echo "missing: $f"; exit 1; }; done
  [ -z "$(git status --porcelain)" ] || { echo "not committed, so it would not be in the copy:"; git status --short; exit 1; }
  if [ -e "$CODE" ]; then mv "$CODE" "$CODE-before-$(date +%s)"; fi
  git clone -q --shared . "$CODE"
  git -C "$CODE" restore --source="$RULES" --staged --worktree -- sources pipelines rst/release_known.yaml rst/kept_rows rst/osm_checks.csv areas/coverage.csv areas/attributes.csv
  mkdir -p "$SITE/map/points"
  ln -sfn "$POINTS" "$SITE/map/points/world"
  run $PY - "$SITE/map" <<'P'
import os, pathlib, sys
import duckdb, pyarrow.parquet as pq
duckdb.connect().execute("load spatial")
home = pathlib.Path(sys.argv[1]); a, b = ({p.name: pq.ParquetFile(p).metadata for p in (home / k / "world").glob("[0-9]*.parquet")} for k in ("points", "overture_limits"))
rows = lambda m: [m.row_group(i).num_rows for i in range(m.num_row_groups)]
if not a or a.keys() != b.keys() or (other := [n for n in a if rows(a[n]) != rows(b[n])]): sys.exit(f"the points and the limits of OpenStreetMap are not of the same roads: {len(a)} and {len(b)} files" + (f", {other[:3]}" if a and a.keys() == b.keys() else ""))
print(f"{len(a)} files, {sum(m.num_rows for m in a.values()):,} points; {os.cpu_count()} cores; DuckDB {duckdb.__version__} with spatial")
P
  ;;
snapshot)
  need 4
  run $PY website/snapshot.py --out "$OUT"
  run $PY - "$OUT/snapshot.json" "$(git rev-parse "$RULES")" <<'P'
import json, pathlib, shutil, sys
import website.figures as F
p = pathlib.Path(sys.argv[1]); doc = json.loads(p.read_text(encoding="utf-8")) | {"commit": sys.argv[2]}  # the records are those of this commit
p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
ok = F.included(doc)[0]
if not ok: sys.exit("no source is on the page")
if not pathlib.Path("website/snapshot-before.json").exists(): shutil.copyfile("website/snapshot.json", "website/snapshot-before.json")
shutil.copyfile(p, "website/snapshot.json")   # of the copy, for the next steps
before = F.included(json.loads(pathlib.Path("website/snapshot-before.json").read_text(encoding="utf-8")))[0]
print(f"{len(ok)} data sets on the page, {len(before)} before. New: {', '.join(sorted(ok.keys() - before.keys()))}. Gone: {', '.join(sorted(before.keys() - ok.keys())) or 'none'}")
P
  cat "$OUT/losses.txt" ;;
ledger)
  [ -f "$OUT/snapshot.json" ] || { echo "first: snapshot"; exit 1; }
  need 4
  rm -rf "$SITE/listed"; mkdir -p "$SITE/listed/out"
  git -C "$CODE" checkout -q -- areas/attributes.csv   # as staged: that of the edition
  run $PY - "$SITE/listed" "$RST_DATA" <<'P'
"""A folder with only the sources that the page lists, so that a road counts for one of these; and the places where one of them has values and no row in the edition's table."""
import json, pathlib, sys
here, data = map(pathlib.Path, sys.argv[1:])
sys.path[:0] = [str(pathlib.Path("areas").resolve()), str(pathlib.Path("website").resolve())]
import attribute_measure as A   # first: it hides areas/coverage.py from numba
import figures as F
for s in sorted(F.included(F.snapshot())[0]): (here / "out" / s).symlink_to((data / "out" / s).resolve())
A.lines.DATA = here / "out"
con, had, lands = A.duckdb.connect(config={"geometry_minimum_shredding_size": -1}), {(r["source"], A.unit(r["area"])) for r in A.coverage.rows("attributes.csv")}, {}
con.execute("load spatial")
known = {s for s, _ in had}
for s, (tables, _) in A.sources().items():
    if s in known: continue   # it was measured where it has values
    for t in tables:
        for land in {A.unit(a) for a in A.places(s, t)}:
            if A.select(con, s, t, [f for f in A.lines.files(s, t) if A.unit(pathlib.Path(f).stem) == land]): lands.setdefault(land, []).append(s)
for land, s in sorted(lands.items()): print(land, *s)
(here / "places.txt").write_text(" ".join(sorted(lands)))
P
  places=$(cat "$SITE/listed/places.txt")
  if [ -n "$places" ]; then RST_OUT="$SITE/listed/out" run $PY areas/attribute_measure.py $places; else echo "no place is missing"; fi
  cp "$CODE/areas/attributes.csv" "$OUT/attributes.csv" ;;
strokes)
  [ -f "$OUT/snapshot.json" ] || { echo "first: snapshot"; exit 1; }
  need 10
  run $PY website/map_files.py --sources
  run $PY coverage_map/strokes.py
  cp "$SITE/map/strokes.json" "$SITE/map/public_ids.json" "$SITE/map/public_records.json" "$OUT/" ;;
match)
  [ -f "$SITE/map/strokes/xy.npy" ] || { echo "first: strokes"; exit 1; }
  need 1
  run $PY coverage_map/match.py world
  mkdir -p "$OUT/tiles14/world"; cp "$SITE"/map/tiles14/world/*.parquet "$OUT/tiles14/world/"
  rm -f "$SITE/map/strokes/xy.npy" "$SITE/map/strokes/bits.npy" "$SITE/map/strokes/key.npy" ;;
osm-strokes)
  [ -f "$SITE/map/public_records.json" ] || { echo "first: strokes"; exit 1; }
  need 3
  run $PY coverage_map/osm_figures.py strokes
  mkdir -p "$OUT/osm_figures"; cp "$SITE/map/osm_figures/sources.json" "$OUT/osm_figures/" ;;
osm-match)
  [ -f "$SITE/map/osm_figures/strokes/xy.npy" ] || { echo "first: osm-strokes"; exit 1; }
  need 1
  run $PY coverage_map/osm_figures.py match
  for k in tiles14 pairs; do mkdir -p "$OUT/osm_figures/$k"; cp "$SITE/map/osm_figures/$k"/*.parquet "$OUT/osm_figures/$k/"; done
  rm -f "$SITE/map/osm_figures/strokes/xy.npy" "$SITE/map/osm_figures/strokes/key.npy" "$SITE/map/osm_figures/strokes/tag.npy" "$SITE/map/osm_figures/strokes/source.npy" ;;
edition)
  need 1
  rm -rf "$OUT/edition"; mkdir -p "$OUT/edition"
  run $PY - "$WORK/release" "$ED" "$OUT/edition" <<'P'
import csv, json, pathlib, shutil, sys
release, name, to = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
if (is_ := json.loads((release / "latest/latest.json").read_text(encoding="utf-8"))["release"]) != name: sys.exit(f"release/latest belongs to {is_}")
with open(release / name / "index.csv", newline="", encoding="utf-8") as f: index = list(csv.DictReader(f))
if bad := [r["path"] for r in index if not (release / r["path"]).is_file() or (release / r["path"]).stat().st_size != int(r["bytes"])]: sys.exit(f"{len(bad)} tables of the index are missing or have another size: {bad[:5]}")
files = [p for folder in (release / name, release / "latest") for p in folder.rglob("*") if p.is_file() and p.suffix != ".parquet"] + [release / f"{name}.checks.csv"]
for p in files: (to / p.relative_to(release)).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, to / p.relative_to(release))
print(f"{len(index)} tables of {len({r['dataset'] for r in index})} sources, {sum(int(r['bytes']) for r in index) / 1e9:.2f} GB, all there; {len(files)} other files copied")
P
  # The page's list of our files: it stops where the edition has a source that the page does not list. That is for the Mac to look at, so it is no fault here
  (run $PY website/our_files.py --try "$WORK/release" && cp "$CODE/website/our_files.json" "$OUT/our_files.json") || echo "LOOK AT: our_files.py stopped; its reason stands above" ;;
pack)
  need 1
  for f in snapshot.json losses.txt attributes.csv strokes.json tiles14/world osm_figures/tiles14 osm_figures/pairs edition/latest/latest.json; do [ -e "$OUT/$f" ] || { echo "missing: out/$f"; exit 1; }; done
  rm -rf "$OUT/log"; cp -R "$SITE/log" "$OUT/log"
  COPYFILE_DISABLE=1 tar -czf "$SITE/site-results.tar.gz" -C "$OUT" .
  run $PY - "$SITE/site-results.tar.gz" <<'P'
import hashlib, os, sys
with open(sys.argv[1], "rb") as f: print(sys.argv[1], f"{os.path.getsize(sys.argv[1]):,} bytes, SHA-256", hashlib.file_digest(f, "sha256").hexdigest())
P
  ;;
esac
