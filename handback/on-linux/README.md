# Runbook: converting and building on Buildhost

**An edition from sources that are converted already: [../../RUNBOOK.md](../../RUNBOOK.md), one command, `edition.sh`.** It runs the steps `tests`, `ready`, `build`, `check` and `compare` of `run.sh` and all of `site.sh`. This page has the rest: the first copy, conversions, tries.

Everything is written below `/mnt/scratch/rst-work`. The backup is only read, and the code refuses to write below `/mnt/share`. No publisher is asked, nothing is uploaded. Steps are in `run.sh`; each logs to `rst-work/log/<step>.log`, ends with `exit N`, and stops at the first fault.

## What goes to /mnt/scratch

| From the backup | How | Size on the exFAT disk (real size is smaller) |
|---|---|--:|
| `out/`, without `release*` | copied | 24.4 GB of tables |
| `out/release-3/` 2026-12, 2026-12-22, 2026-12-23 | copied | 24 GB |
| `raw/` of the sources to convert (10 folders) | copied | 2 GB |
| `raw/`, all others (120 GB in all) | links to the backup | 0 |
| `road-attributes/` | read in place (`RST_HELD`) | 0 |

Then the new edition (14.6 GB on the Mac) and what DuckDB puts aside, at most 50 GB: **about 115 GB of the 228**. `prepare` stops if less than 130 GB are free.

**Not in the backup: `borders/overture_borders.parquet`** (11 MB). Put it into `/mnt/scratch/rst-work/data/borders/` first. SHA-256 `35b9345b20b0bab0a53f0de1e7b802c137d60f4dc4c382020e7e0503e0141c9f`.

## Needed

- Python 3.14 and uv as they are; `git`, `unzip`, `iconv`, `rsync`. No tippecanoe, fonts or Chrome: map, pictures and website stay on the Mac.
- Network once: uv's packages, and DuckDB's extensions (`spatial`, `excel`, `encodings`, `sqlite`, `httpfs`) at the first test run.
- `run.sh` sets the environment: `RST_DATA`, `RST_TMP`, `TMPDIR`, `RST_HELD`, `RST_WORKERS=4`, `RST_THREADS=4`, `RST_MEMORY=8GB`, `RST_NO_REQUESTS=1`, and `nice -n 19` with `ionice -c3`. Threads and memory are for each of the four workers: 16 threads and about 35 GB when all four are at their limit. `RST_WORKERS=1` makes one table after another, as before 2026-12-25; the edition is the same. Eight workers with two threads (`RST_WORKERS=8 RST_THREADS=2 RST_MEMORY=4GB`) take the same 16 threads and should be quicker (on the Mac 4 x 2 took 0.7 of the time of 2 x 4); watch the memory the first time, as a process can hold more than DuckDB's limit.
- A hard limit, if systemd is there: put `systemd-run --user --scope -p MemoryMax=40G -p CPUQuota=1600%` before the command (10G and 400% with one worker).

## Order

A clean clone of main in `/mnt/scratch/rst-work/repo`; in it, inside tmux:

| | `handback/on-linux/run.sh` | Go on if |
|--:|---|---|
| 1 | `prepare` | it ends with `exit 0`; `start.csv` is the list of out/ before any work: keep it |
| 2 | `tests` | all pass. One is skipped where pandas is missing; a second may be, about the disk cache |
| 3 | `verify` | no `DAMAGED`, no `MISSING`. `MISSING` can also mean that a name is spelled otherwise on this disk (capitals, ä as two characters): look before fetching anything |
| 4 | `convert` | nine sources: the four `controls` and form-changes' five. No `LOOK AT` for the five: their tables in the backup were made with today's rules on 23 December at 10:11, so this repeats them. The `controls` may differ: the backup has them from before their last change. `take.txt` names the changed files |
| 5 | `trial`, which is `ready` and `build` | it ends with `exit 0`. First `ready` names everything that would stop the build, in one go, and mends what needs no judgment; then the build prints a line for each source. If it says that lists of rows were measured again, commit `rst/kept_rows/` |
| 6 | `check` | no `FAILED` |
| 7 | `compare` | read it: rows gone, new and changed by column against 2026-12-23, and how many tables have the fingerprint of the Mac's trial build. Sources whose rows, papers or credit changed on main since then differ rightly |

For another list: `LIST` is the CSV of what goes, `EARLIER` the CSV of what a person said to each source so far, against which the plan is made. The defaults are `list.csv` and the third list; the fourth edition uses `rst/release_fourth_batch.csv` for both (handback/edition-build.md).

**What `trial` mends itself, and what it leaves** (`rst/mend.py`): a list in `rst/kept_rows/` that is older than its tables is measured again and replaced if at most 1% of its rows and km change (2 rows and 5 km pass always); evidence that a person saved by hand is filed if the config has its `sha256` and it fits. More than that, and every license, rule and decision, waits for a person and is named under `STOPS THE BUILD`.

**A try that leaves `release/` and `latest/` alone**, and whether it gives the same edition: `OUT=faster` puts it into `/mnt/scratch/rst-work/faster`, with links to the older editions.

```
OUT=faster ED=2026-12-25 BEFORE=… LIST=… EARLIER=… handback/on-linux/run.sh trial      # BEFORE, LIST and EARLIER as for the edition itself
OUT=faster ED=2026-12-25 handback/on-linux/run.sh check
uv run --frozen python handback/on-linux/same_edition.py /mnt/scratch/rst-work/release/2026-12-25 /mnt/scratch/rst-work/faster/2026-12-25
```

After a stop: look at the log, run the same step again. `trial` wants the unfinished `release/<edition>` moved away first. For one source: `SOURCES=nl_zh_verkeersintensiteit handback/on-linux/run.sh convert`.

**Convert only what has new rules or new files.** A table converted again on this processor counts as `changed` in the next edition, even if only the last digits of `length_m` moved (seen with Benin: all 3,980 rows). The five need no new conversion for the edition; to leave them as they are, run step 4 with `SOURCES="jp_jartic_controls nl_ndw_controls no_nvdb_controls us_fra_controls"`.

**On hold:** INEGI's Mexico and MLIT's Japan are not copied into `data/`. Nor is Benin, until a rule says which of its two sources an edition takes. **Not done here:** `sample` of the four `controls`, which asks publishers; their `sample_check.json` is older than their tables.

## For the website

`site.sh` makes from the edition's data what the site and its map need: `prepare`, `snapshot`, `ledger`, `strokes`, `match`, `osm-strokes`, `osm-match`, `edition`, `pack`, or `all`. Its head says what each step writes, what has to be copied first, and what it reads. It writes only below `/mnt/scratch/rst-work/site`, and its copy of the code has the records and rules of the commit that the edition was built from (`RULES`), not those of the next one. `site-results.tar.gz` goes to the Mac, where the tiles, the comparison with OpenStreetMap and the pages are made (website/README.md, "A new edition").
Tried on 2026-12-24 with twelve small sources on the Mac and on Linux (Debian 13, arm64, 4 cores, 12 GB): the same squares, snapshot and km on both.

## How it comes back

**From the merge of this branch on, Buildhost counts** (`rst/writer.yaml`): on the Mac every writing step stops at the Closed SSD. Agents on branches from before the merge are not held by this.

1. Buildhost: `python -m rst.handover list $RST_DATA there.csv --parts out`.
2. Mac, on the disk that we trust, with the backup's `out/` on it: the same into `here.csv`.
3. `python -m rst.handover compare start.csv here.csv there.csv --take take.txt`. It stops and names the files if the Mac changed something too.
4. `rsync --files-from=take.txt`, then 2 and 3 again until it says "all files are the same on both sides".
5. Change `rst/writer.yaml`, commit, and stop working on Buildhost.

An edition comes back as a folder with its `files.csv`; the upload tool compares every SHA-256 before it sends. Upload from one computer only, with all `*.uploaded.csv` beside it.

## Tried, and not tried

- On Linux x86-64 (Debian 13 in a container on the Mac, emulated, Python 3.14): all tests; steps 1 and 3 to 7 with Benin as the only source.
- Benin converted there has the values of the Mac's table within 1e-9, but another SHA-256. A table that was only copied gets the same fingerprint there: tried with three tables.
- Not tried: Buildhost itself, its file systems, the 183 sources, and the nine conversions.
