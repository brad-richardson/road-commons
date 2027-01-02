#!/bin/bash
# The work on Buildhost, one step at a time:   handback/on-linux/run.sh prepare|tests|verify|convert|ready|build|check|compare      trial: ready and build
# An edition in one go, with these steps and those of site.sh: edition.sh
# The page that explains it: README.md beside this file. Reads $BACKUP, writes only below $WORK, asks no publisher, uploads nothing. Each step logs to $WORK/log/<step>.log and stops at the first fault.
set -euo pipefail
cd "$(dirname "$0")/../.."
BACKUP=${BACKUP:-/mnt/share/road-data-build-backup-2026-12-23}
WORK=${WORK:-/mnt/scratch/rst-work}
ED=${ED:-2026-12-24-linux}
BEFORE=${BEFORE:-2026-12-23}
LIST=${LIST:-handback/on-linux/list.csv}
EARLIER=${EARLIER:-rst/release_third_batch.csv}   # what a person said to each source so far, for the plan
SOURCES=${SOURCES:-"jp_jartic_controls nl_ndw_controls no_nvdb_controls us_fra_controls au_vic_historical_aadt au_vic_speed_zones ca_qc_mtmd_aadt mx_sict_capacity_sections nl_zh_verkeersintensiteit"}
RAW=${RAW:-"jp_jartic_traffic_regulations nl_ndw_limit_signs no_nvdb_controls us_fra_controls au_vic_historical_aadt au_vic_speed_zones ca_qc_mtmd_aadt mx_sict_capacity_sections mx_sict_datos_viales nl_zh_verkeersintensiteit"}
OUT=${OUT:-release}   # the folder below $WORK that takes the edition. Any other than release/ is for a try: it gets links to the editions in release/, and neither they nor release/latest/ are touched
export RST_WORKERS=${RST_WORKERS:-4}   # processes side by side in ready, build and check, each with the threads and memory below
export RST_DATA=${DATA:-$WORK/data} RST_TMP=$WORK/tmp RST_HELD=$BACKUP/road-attributes RST_THREADS=${RST_THREADS:-4} RST_MEMORY=${RST_MEMORY:-8GB} RST_NO_REQUESTS=1 TMPDIR=$WORK/tmp PYTHONUNBUFFERED=1
NICE="nice -n 19"; if command -v ionice > /dev/null; then NICE="$NICE ionice -c3"; fi
PY="$NICE uv run --frozen python"
step=${1:?which step?}
mkdir -p "$WORK/log" "$RST_TMP"
exec > >(tee -a "$WORK/log/$step.log") 2>&1
trap 'code=$?; echo "$(date) $step: exit $code"' EXIT
echo "$(date) $step, at $(git rev-parse --short HEAD), $(uname -sm)"
free_gb() { df -Pk "$WORK" | awk 'NR == 2 {print int($4 / 1e6)}'; }
place() {   # what ready and build both want: the code committed, a folder that is free for the edition, and prev, the index of the edition before
  local other lists e
  # lists that `ready` itself measured again may stand there uncommitted, nothing else
  other=$(git status --porcelain -- . ':!rst/kept_rows'); lists=$(git status --porcelain -- rst/kept_rows)
  if [ -n "$lists" ] && ! git diff -- rst/kept_rows | cmp -s - "$WORK/mended.patch"; then other="$other$lists"; fi
  [ -z "$other" ] || { echo "not committed:"; git status --short; exit 1; }
  if [ "$OUT" != release ] && [ -L "$WORK/$OUT/$ED" ]; then rm "$WORK/$OUT/$ED"; fi   # a link that a try of another edition made
  [ ! -e "$WORK/$OUT/$ED" ] || { echo "$WORK/$OUT/$ED is there already; look at it first"; exit 1; }
  if [ "$OUT" != release ]; then
    mkdir -p "$WORK/$OUT"
    for e in "$WORK"/release/20*/; do e=$(basename "$e"); if [ "$e" != "$ED" ] && [ ! -e "$WORK/$OUT/$e" ]; then ln -s "$WORK/release/$e" "$WORK/$OUT/$e"; fi; done
  fi
  if [ "$BEFORE" = none ]; then prev=none; else prev=$WORK/$OUT/$BEFORE/index.csv; fi
}

case $step in
prepare)
  for p in uv git unzip iconv rsync; do command -v $p > /dev/null || { echo "missing: $p"; exit 1; }; done
  [ "$(free_gb)" -ge "${NEED:-130}" ] || { echo "only $(free_gb) GB free at $WORK"; exit 1; }
  [ -f "$RST_DATA/borders/overture_borders.parquet" ] || { echo "put overture_borders.parquet into $RST_DATA/borders/ first: it is not in the backup"; exit 1; }
  mkdir -p "$RST_DATA/raw" "$RST_DATA/out" "$WORK/release"
  for s in "$BACKUP"/raw/*/; do s=$(basename "$s"); [ -e "$RST_DATA/raw/$s" ] || ln -s "$BACKUP/raw/$s" "$RST_DATA/raw/$s"; done
  for s in $RAW; do   # the ones that a conversion reads are copied, as it may complete a state.json
    if [ -L "$RST_DATA/raw/$s" ]; then rm "$RST_DATA/raw/$s"; fi
    $NICE rsync -a --exclude '._*' "$BACKUP/raw/$s/" "$RST_DATA/raw/$s/"
  done
  $NICE rsync -a --exclude '._*' --exclude '/release*' "$BACKUP/out/" "$RST_DATA/out/"
  for e in ${EDITIONS-2026-12 2026-12-22 2026-12-23}; do $NICE rsync -a --exclude '._*' "$BACKUP/out/release-3/$e" "$WORK/release/"; done
  if ls "$BACKUP"/out/release-3/*.uploaded.csv > /dev/null 2>&1; then cp "$BACKUP"/out/release-3/*.uploaded.csv "$WORK/release/"; fi   # what is in the bucket: the upload tool counts it
  $PY -m rst.handover list "$RST_DATA" "$WORK/start.csv" --parts out
  du -shL "$RST_DATA/out" "$WORK/release"; du -sh "$RST_DATA/raw"; echo "$(free_gb) GB free" ;;
tests)
  # without the settings above: the tests have folders and servers of their own. Two at a time with two threads each
  env -u RST_WORKERS -u RST_DATA -u RST_HELD -u RST_TMP -u RST_NO_REQUESTS JOBS=${JOBS:-2} RST_THREADS=2 RST_MEMORY=3GB NUMBA_NUM_THREADS=2 OMP_NUM_THREADS=2 $NICE ./test_all.sh ;;
verify)   # the backup itself, which is only read
  RST_DATA=$BACKUP $PY -m rst verify-raw --out "$WORK/verify-raw.csv" ;;
convert)
  for s in $SOURCES; do
    for what in convert validate describe; do echo "== $what $s"; $PY -m rst $what "$s"; done
    if [ -d "$BACKUP/out/$s" ]; then $PY handback/on-linux/alike.py "$BACKUP/out/$s" "$RST_DATA/out/$s" || echo "LOOK AT: $s"; fi
  done
  $PY -m rst.handover list "$RST_DATA" "$WORK/now.csv" --parts out
  $PY -m rst.handover compare "$WORK/start.csv" "$WORK/start.csv" "$WORK/now.csv" --take "$WORK/take.txt" ;;
trial)
  for s in ready build; do bash handback/on-linux/run.sh $s; done ;;
ready)
  place
  # names all that would stop the build and what the check would say of the tables, not only the first thing, and mends what needs no judgment (rst/mend.py)
  code=0; $PY -m rst.release ready "$WORK/$OUT" --edition "$ED" --only "$LIST" --earlier "$EARLIER" --previous "$prev" --plan "$WORK/plan.csv" || code=$?
  git diff -- rst/kept_rows > "$WORK/mended.patch"
  if [ -s "$WORK/mended.patch" ]; then echo "lists of rows were measured again; commit them, the edition is built with them:"; git diff --stat -- rst/kept_rows; fi
  exit $code ;;
build)
  place
  $PY -m rst.release build "$WORK/$OUT" --edition "$ED" --only "$LIST" --previous "$prev" ;;
check)
  $PY -m rst.release check "$WORK/$OUT" --edition "$ED" ;;
compare)
  mac=$BACKUP/tmp/edition-next/trial/release/2026-12-24-trial/index.csv   # the same list, built on the Mac on 2026-12-23
  $PY handback/on-linux/by_kind.py "$WORK/release/$BEFORE" "$WORK/release/$ED" "$WORK/compare.json" $([ -f "$mac" ] && echo "$mac") ;;
*) echo "no such step: $step"; exit 1 ;;
esac
