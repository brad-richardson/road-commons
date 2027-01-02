# How the tables are built

This repo holds the site (`docs/`, `guides/`, `website/`) and the programs that make the data.
It is a short map for someone who wants to follow or rerun a conversion. The tables themselves are described in [COLUMNS.md](COLUMNS.md) and [SCHEMA.md](SCHEMA.md).

## The folders

| Folder | What it is |
|---|---|
| `sources/` | the catalogue: one record per data set, with publisher, license and where it was found |
| `pipelines/` | one file per source that is converted: where to download, which column means what |
| `rst/` | the programs: fetch, convert, validate, build an edition, check it |
| `areas/`, `defaults/`, `built_up/` | what is known by place: totals of roads, general limits, built-up areas |
| `coverage_map/`, `street_map/`, `map/` | the tiles behind the map on the site |
| `website/` | the source of the site; `website/release.py` copies the finished pages to `docs/` |
| `checks/` | the weekly look at every publisher's page |
| `tests/` | about 2,000 tests; `./test_all.sh` runs them all |

## One source, from the publisher to the table

```sh
export RST_DATA=/some/empty/folder
uv run python -m rst all ca_bc_abbotsford_road_centre_lines
```

This reads the license page, keeps a copy of it, downloads the files, converts them and checks the result.
The download lands in `$RST_DATA/raw/<source>`, the tables in `$RST_DATA/out/<source>`.
The program reads each host's `robots.txt` and waits between requests. Please keep that when you change it.

Some sources cannot be fetched this way: a person downloads the file, or the publisher wants an account. Their pipeline says so (`by_hand`).

## What runs by itself

| Workflow | When | What |
|---|---|---|
| `source-check.yml` | Mondays | asks every publisher's page whether something is newer, and whether the license page changed |
| `refresh.yml` | Mondays, after it | downloads again what is due and converts it (`rst/refresh.py`) |
| `tests.yml` | every change | all tests, and a search of the repo for private text |

An edition is still put together by hand, with `handback/on-linux/edition.sh`. Moving that to a workflow is under way.

## What is not here

Notes on single agencies and on letters to them stay private, because they name people. A few tests skip without them.
