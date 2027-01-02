# For edition.sh here and website/new_edition.sh, which read this file: steps in order, a mark for each one that is done, and a stop at the first fault. Works with the bash of a Mac (3.2).
# The caller sets STEPS (their names, in order) and MARKS (a folder of this edition), and calls `options "$@"` first.
UPLOAD="" PUBLISH=""

options() {
  local from="" list="" on="" s
  while [ $# -gt 0 ]; do
    case $1 in
    --upload) UPLOAD=yes ;;
    --publish) case " $STEPS " in *" publish "*) PUBLISH=yes ;; *) echo "nothing is published here"; exit 2 ;; esac ;;
    --list) list=yes ;;
    --from) from=${2:?--from which step?}; shift ;;
    *) echo "unknown: $1. See the head of $0"; exit 2 ;;
    esac
    shift
  done
  if [ -n "$from" ]; then case " $STEPS " in *" $from "*) ;; *) echo "no such step: $from. There are: $STEPS"; exit 2 ;; esac; fi
  if [ -n "$list" ]; then for s in $STEPS; do if [ -f "$MARKS/$s" ]; then echo "done  $s: $(cat "$MARKS/$s")"; else echo "      $s"; fi; done; exit 0; fi
  mkdir -p "$MARKS"
  for s in $STEPS; do if [ "$s" = "$from" ]; then on=yes; fi; if [ -n "$on" ]; then rm -f "$MARKS/$s"; fi; done   # this step again, and all after it
}

is_done() { [ -f "$MARKS/$1" ]; }

step() {   # step <name> <command ...>: nothing if it is done; else runs it and marks it, or stops
  local name=$1 begin code; shift
  if is_done "$name"; then echo "done before: $name ($(cat "$MARKS/$name"))"; return; fi
  echo; echo "== $name, $(date '+%F %T')"; begin=$(date +%s)
  set +e; (set -e; "$@"); code=$?; set -e   # not `if "$@"`: that would switch `set -e` off inside
  if [ $code != 0 ]; then echo; echo "STOPPED at: $name, exit $code. Its reason stands above. Then the same command again: it goes on from here"; exit $code; fi
  echo "$(git rev-parse HEAD) $(date '+%F %T') after $(( ($(date +%s) - begin) / 60 )) min" > "$MARKS/$name.part"; mv "$MARKS/$name.part" "$MARKS/$name"
}

of_commit() { cut -d' ' -f1 "$MARKS/$1"; }   # the commit that a step was done with
