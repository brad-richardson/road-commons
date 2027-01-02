#!/bin/bash
# An edition on the server, from "all sources are converted" to "ready to send", in one command:
#
#   ED=2026-12-28.0 BEFORE=2026-12-25.0 LIST=rst/release_sixth_batch.csv EARLIER=rst/release_fifth_batch.csv handback/on-linux/edition.sh
#
#   pages        what is made out of the catalogue is current (check.py)                                          seconds
#   before       `ready` and all tests, side by side: everything that a person has to answer comes here
#   build        the edition. Its commit is kept, and the site takes its rules from it
#   check        the last word on the edition. compare: what changed against the one before
#   site-…       the steps of site.sh, one after the other; the last one, site-pack, says what to copy to the Mac
#   send         looks over what would go to the bucket. Sends nothing without --upload
#
# It stops at the first fault. The same command goes on from there: steps that are done have a mark in $WORK/steps/$ED. A new commit before the build repeats `pages` and `before`, as their answer was for other code.
#   --list         what is done          --from <step>   this step again, and those after it          --upload   sends the edition, with the storage key of this computer (rst/bucket.py says which files) and `aws`
# Set the same OUT, WORK, RST_WORKERS and so on as for run.sh, and SITE, POINTS as for site.sh. RUNBOOK.md has the whole way, with what to do after a stop.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${ED:?the name of the new edition}" "${BEFORE:?the edition before}" "${LIST:?the list of what goes into it}" "${EARLIER:?the list with what a person said so far}"
export ED BEFORE LIST EARLIER WORK=${WORK:-/mnt/scratch/rst-work} OUT=${OUT:-release}
SITE_STEPS="prepare snapshot ledger strokes match osm-strokes osm-match edition pack"
STEPS="pages before build check compare $(for s in $SITE_STEPS; do printf 'site-%s ' "$s"; done)send"
MARKS=$WORK/steps/$ED
. handback/on-linux/steps.sh
options "$@"
if [ -n "$UPLOAD" ] && [ "$OUT" != release ]; then echo "OUT=$OUT is a try; only release/ is sent"; exit 2; fi
if [ ! -f "$MARKS/build" ]; then
  for s in pages before; do if is_done $s && [ "$(of_commit $s)" != "$(git rev-parse HEAD)" ]; then echo "$s was done with another commit: again"; rm "$MARKS/$s"; fi; done
fi

run() { bash handback/on-linux/run.sh "$1"; }
pages() {
  [ -z "$(git status --porcelain)" ] || { echo "not committed:"; git status --short; exit 1; }
  local f; for f in "${POINTS:-$WORK/coverage/points/world}" "${SITE:-$WORK/site}/map/overture_limits/world"; do   # what the site's steps need from outside, an hour from now: site.sh says where it comes from
    [ -e "$f" ] || { echo "missing for the site: $f"; exit 1; }
  done
  uv run -q --frozen python check.py
}
before() {   # both to their end, so that one run names the faults of both
  local a b x=0 y=0
  set -m   # each a group of its own, so that a stop ends all that it started
  run tests > "$MARKS/tests.txt" 2>&1 & b=$!
  run ready & a=$!
  set +m
  trap 'kill -TERM -- -$a -$b 2> /dev/null || true; exit 130' INT TERM
  wait $a || x=$?; wait $b || y=$?
  trap - INT TERM
  echo "-- tests:"; if [ $y = 0 ]; then tail -4 "$MARKS/tests.txt"; else tail -60 "$MARKS/tests.txt"; echo "the tests failed; all they said is in $MARKS/tests.txt"; fi
  if [ $x != 0 ]; then echo "\`ready\` found something. Answers go into the files that it names; commit them"; fi
  [ $x = 0 ] && [ $y = 0 ] || exit 1
  if [ -n "$(git status --porcelain)" ]; then echo "\`ready\` measured lists again. Look at them and commit them: the site needs the commit that the edition was built from"; git status --short; exit 1; fi
}
build() { run build; }
site() { RULES=$(of_commit build) bash handback/on-linux/site.sh "$1"; }
send() {
  if [ -z "$UPLOAD" ]; then
    python3 rst/publish_r2.py "$WORK/$OUT" --edition "$ED" > "$MARKS/to-send.txt"; tail -3 "$MARKS/to-send.txt"
    echo; echo "NOT SENT. After a yes of the owner: the same command with --upload"; exit 0
  fi
  python3 rst/publish_r2.py "$WORK/$OUT" --edition "$ED" --upload
}

echo "edition $ED after $BEFORE, list $LIST, in $WORK/$OUT, at $(git rev-parse --short HEAD)"
step pages pages
step before before
step build build
step check run check
step compare run compare
for s in $SITE_STEPS; do step "site-$s" site "$s"; done
if [ -z "$UPLOAD" ]; then is_done send && { echo "sent before: $(cat "$MARKS/send")"; exit 0; }; send; fi   # no mark: nothing was sent
step send send
echo "sent and compared. Next, here: the combined tables (handback/combined-run.sh, then rst/publish_combined.py), and the raw files behind the edition (handback/on-linux/raw_copy.sh copy, then check). On the Mac: website/new_edition.sh. RUNBOOK.md has all three"
