#!/bin/bash
# Versions of the raw files in the private bucket road-raw (the owner: yes, 2026-12-25). Only adds: nothing in the bucket is deleted or written over. The program is rst/raw_versions.py; its head explains it.
#   raw_copy.sh copy [--dry-run]     records every source that changed as a new version and sends what the bucket lacks. --dry-run only says what it would do
#   raw_copy.sh check                every file of every version by size and MD5, and the folders here against their newest version (reads them all)
#   raw_copy.sh look [source]        how much is there; the versions of one source
#   raw_copy.sh restore <source> [version] <empty folder>    brings one version back, the newest if none is named
#   raw_copy.sh aside <source> [area ...]    before fetching anew: moves the old download away, if the bucket has it
#   raw_copy.sh edition <edition>    the raw version behind each table of an edition
#   raw_copy.sh list                 what the rules of DECISIONS.md, 4, would delete. It is only a list
# The storage key is a file that a person made; it is not shown or passed on here.
set -euo pipefail
here=$PWD; cd "$(dirname "$0")/../.."
K=$HOME/.config/road-commons-r2 WORK=${WORK:-/mnt/scratch/rst-work}
RELEASE=${RELEASE:-$WORK/release}   # the folder of the editions, with every *.uploaded.csv
export RST_DATA=${DATA:-$WORK/data} RST_TMP=${RST_TMP:-$WORK/tmp} RST_THREADS=${RST_THREADS:-4} RST_NO_REQUESTS=1 PYTHONUNBUFFERED=1
if [ -z "${RAW_REMOTE:-}" ]; then   # tests set another place, which needs no key
  export RAW_REMOTE=r:road-raw RCLONE_CONFIG=/dev/null RCLONE_CONFIG_R_TYPE=s3 RCLONE_CONFIG_R_PROVIDER=Cloudflare RCLONE_CONFIG_R_REGION=auto RCLONE_CONFIG_R_NO_CHECK_BUCKET=true RCLONE_CONFIG_R_ACL=private
  export RCLONE_CONFIG_R_NO_HEAD=true RCLONE_CONFIG_R_CHUNK_SIZE=32M
  export RCLONE_CONFIG_R_ENDPOINT="$(cat $K/endpoint)"
  export RCLONE_CONFIG_R_ACCESS_KEY_ID="$(sed -n "s/^aws_access_key_id = //p" $K/credentials)" RCLONE_CONFIG_R_SECRET_ACCESS_KEY="$(sed -n "s/^aws_secret_access_key = //p" $K/credentials)"
fi
export RCLONE_TRANSFERS=8 RCLONE_CHECKERS=16 RCLONE_BWLIMIT=${BWLIMIT:-25M} RCLONE_STATS=1m RCLONE_STATS_ONE_LINE=true RCLONE_LOG_LEVEL=NOTICE RCLONE_STATS_LOG_LEVEL=NOTICE
step=${1:-copy}; shift || true
case "$step" in
  edition) set -- "$RELEASE" "$@" ;;
  list)    set -- "$RELEASE" ;;
  restore) if [ $# -ge 2 ] && [[ "${!#}" != /* ]]; then set -- "${@:1:$#-1}" "$here/${!#}"; fi ;;   # the folder may be named from where the command was given
esac
exec uv run --frozen python -m rst.raw_versions "$step" "$@"
