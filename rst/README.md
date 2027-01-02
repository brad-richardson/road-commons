# rst: one source in, common GeoParquet out

```sh
uv run python -m rst all us_fhwa_hpms_2025 --areas US-RI   # one state, start to finish
uv run python -m rst all us_fhwa_hpms_2025                 # everything
uv run pytest                                              # quick; ./test_all.sh also runs the tests that need more packages
```

Steps: `evidence` (reads the licence pages again and keeps copies; stops if one no longer says what it did, so that nothing new is
taken) → `fetch` (resumable: run it again after a failure) → `convert` → `validate` → `sample` → `describe` (the papers beside the tables). Apart from those:
`stamp` renews the metadata in converted files and proves that no row changed; `publish-check` says whether a source may be
published. It only looks: nothing here uploads. A config whose first comment says `PREPARED` was never run on the publisher's data and is always refused.

`python -m rst.release build <folder> --edition 2026-12` lays out everything that may be published, as it will stand at the address in `hosting.yaml`: a folder per source and state with the tables, license, credit and
`metadata.json`, an index, credits, one row per source (`SOURCES.csv`), the columns in plain words (`release_fields.md`) and a README for users (`release_readme.md`). Share-alike sources stay out (DECISIONS.md, 3); what stays
out is listed beside the folder with the reason. `python -m rst.release check <folder> --edition 2026-12` looks the whole over. It holds the lines against the borders that `python -m rst.borders` makes once from Overture's divisions (`$RST_DATA/borders/`, 11 MB, not published; `--borders` takes another file).
`--only <csv>` builds a part: a CSV with `source`, `take` and `reason`, where every source left out has a reason. `release_first_batch.csv` is the first edition, `release_second_batch.csv` the second and what was proposed after it.

**The list for the next edition** is not written by hand: `python -m rst.release plan <new.csv> --earlier rst/release_second_batch.csv` asks `publish-check` for every source with a pipeline and prints three groups: what goes; what stays out by the catalogue or its files, with
the reason; and what stays out only because a person left it out of the earlier list. The last stays so until its line in the earlier list says `yes`, or the reason is put into the record as `license.hold`. A new source with a licence of its own or without a version
waits for a person as well, and so does one from a page that another source was left out from. It takes a quarter of an hour, because it reads every table. A new source with road attributes is asked for like any other.

**What the release changes.** The tables are written anew from `out/`: the same rows in the same order, but in the form of `overture_form.py` (Overture's columns where they say the same, beside plain ones; `release_fields.md` has them all, `../OVERTURE-MAPPING.md` the reasons), and the metadata names Road Commons and has `info_page`, `download_page`, `last_pulled`,
`source_updated`, `update_frequency`, `terms_checked`, `format` and `origin_of_values`, the sentence in the record about who made the values. Our own words become American only here, by `provenance.american()`; the tables in `out/`, the catalogue and the code keep British spelling, and names, quotations and
addresses are never changed. `source_fields` in each `metadata.json` says which of the publisher's fields became the limit or the volume and by which rule; it comes from the config, or from `source_fields.yaml` where our own SQL names the column.
Since schema version 2.3 each table with lines or points also has `bbox`, the box around the line, and metadata of GeoParquet 1.1 that name it, so that DuckDB, GDAL and QGIS skip what is far away. `geoparquet.py` makes both, for these tables and the combined ones, and has the switch `FORM` between 1.1 and 2.0.
The tables in `out/` have neither: a box follows from its line, so nothing has to be converted again for it.
`release_known.yaml` holds what the build and the check have to know: findings that may stay, jumps that were looked into, rows for the other side of a divided road that count in no sum (Kentucky), and tables that go out in a part for each county (Norway).

**Names that are none.** `no_name.yaml` has the texts that stand where a road has no name or number, those that hold everywhere and those of one source; `no_name.py` leaves them out of `names` and `routes` in a release and keeps them in `extra`. `cut` takes away a part of a name (Arizona's padding), and `refs` mends a sign that road class and route id speak against (Tennessee). The tables in `out/` have them unchanged.
`python -m rst.no_name <folder of an edition>` lists what was taken away and which lines of the table fit nothing.

**Two facts on each license.** `share_alike` and `osm_import` in the index and in `SOURCES.csv` come from `license_use.yaml`, by license, and `osm_permissions.yaml`, for publishers that gave OpenStreetMap a permission. Both are made by hand from the pages they name. A license that is not on the list stops the build, and so does a source on the list of the edition whose license is share-alike: `publish-check` refuses it, `plan` leaves it out, and `check` fails on a table with one. `share_alike` is therefore `false` in every edition after 2026-12-25.0; it stays, like `group` (always `open`), for queries written before. The two editions up to then keep their folder `share-alike`, and `check`, `quality` and `--previous` can still read them. The facts are not in the papers beside a table, so a changed answer sends no table out again.

**What readers get to read.** `known_faults` and `coverage` in `metadata.json` are the catalogue's notes, or what `release_papers.yaml` has in their place: single sentences, or for HPMS a whole text with a part for each state. The build stops when the notes behind it changed,
until somebody has read them. The check refuses words of a working note ("could not be opened", "the pipeline", "not converted yet"), addresses at example.org, and a state without a name in `website/regions.csv`. It runs every query of the papers on the files and wants rows;
`BOXES` in `release.py` has the places that the queries take. README is for a newcomer and short; columns, flags and rules stand in FIELDS.md. The commit behind each table is in `<edition>.commits.csv` beside the folder and not in the files, as nobody else can open this repository.

**No warranty.** Our own notice, `NO_WARRANTY` in `release.py`, stands in the README, the notes, ATTRIBUTION.md, each LICENSE.txt and `metadata.json`, the metadata of each table and of `index.parquet`, and `latest.json`; the check fails where it is missing. It is a notice and no condition.
`release_disclaimers.yaml` has the page of each publisher that has words of its own on warranty or liability; it goes out as `publisher_on_warranty`. `python -m rst.disclaimers <list>` looks for such words in the saved terms and fails on a source that nobody has judged.

**Editions.** Once public, an edition never changes. Each holds every table in its own folder (DECISIONS.md, 4). The next one is built with `--previous 2026-12`: what is new or changed is written, and what is not is the file of the edition before, byte for byte, with its papers. The build makes a hard link to it, or a copy where
the disk has no links, so the edition before has to lie beside the new one, whole; the build stops at a table that is missing there. In the index `edition` is this edition for every row, and `last_changed_in` the one in which the table last changed; tables written since the edition after 2026-12-25.0 have that word in their metadata, older ones `edition`.
Up to 2026-12-25.0 (`bucket.LAST_PARTIAL`) an index pointed to older folders instead. `<edition>.commits.csv` has a line for every table: the commit of our program, the hash of the first raw file, and `raw_files_sha256`, one hash over the names and hashes of all raw files of the area; `raw_versions.py` finds the raw version by it.
A table is changed when its `fingerprint` in the index is: its rows, columns, license, credit, rules or known faults, not the order of the rows and not the day of the download.
A new form, such as the column `bbox`, sends the tables out again too. So that nobody takes that for new data, the build also works out the fingerprint that the rows would have had in the form before (`forms_of`): where it is the old one, `changes.csv` says `same_rows`, the notes name
the new column once, and the keys need not be taken over. Tables without lines or points have no `bbox`, keep their fingerprint and are taken over as they are.
**Keys.** A table that differs from the one before first takes over its `row_key` (`row_key.take_over`), so the build needs the tables of `--previous`: beside the new edition, or it reads them at their public address, one at a time. Only then its fingerprint
is made, so a table whose keys were carried on once stays unchanged later. `row_changes.parquet` lists the keys that came, went or were carried. `release check` compares both files itself (`<edition>.keys.csv` has every share) and stops when a table made from
the same files keeps under 99% of its keys, unless `keys` in `release_known.yaml` says why, or when a key stands somewhere else. Keys made on the Mac and on Buildhost are the same but for a few rows whose coordinates lie on the edge of the fifth decimal
(20 of 728 in `de_sl_svz_2021`, none in nine other tables); these are carried, so no key is lost by a conversion on the other computer. Such a table still goes out again, because its last digits differ.
What is gone leaves the index and stays in the old edition; `changes.csv` lists all of it.
Nothing leaves without a reason there: from `leave_out`, `superseded_by`, the list `withdrawn`, the sign `gone` under `edition_jumps`, or `left_out` in `release_papers.yaml`. Without one the check fails. These are public, so write them for readers; the `reason` in a batch list is a note among ourselves and never goes out.
`latest/` holds only the newest index, `SOURCES.csv` and `latest.json` with the name of the edition, and is the only thing that is overwritten.

**Leaving rows out.** `leave_out` in `release_known.yaml` keeps a whole table at home, or with `rows`, SQL on the converted table, only some rows of it. The README, `metadata.json` and the table's own metadata say which and why, with the number of rows
and km. A rule that fits no row stops the build. The website's figures and the map follow the same rule. The tables in `out/` stay as they are.

**Raw files (not public yet; the owner leans to yes, 2026-12-22).** `raw/<source>/` keeps every download as it came. If the originals are published beside the tables, for provenance, these stay private, each with a checksum, the day and the publisher's address
instead of the file: (1) sources that are not released themselves; (2) areas of which a release leaves rows out (`leave_out`), as the raw file still has them: today Puerto Rico in HPMS 2025; (3) files with columns that `source_fields.yaml` keeps back,
or that are bought or copied from somebody else; (4) files with personal data, such as names of owners or editors; (5) downloads behind a login whose terms allow the data but not the copy. Before the first upload each source is looked at for these five.

**Withdrawing a file.** An edition stays as it is, with one exception: a file that should never have been public. Its path in one edition goes on the list `withdrawn` in `release_known.yaml`, with the reason; the build finds the copies of the same bytes in all editions beside it, and `withdrawn.csv` names each; the day is that of the first edition that names it. The next build writes the table anew without what was wrong,
or leaves it out by `leave_out` or a hold; the index never points to the old file again, and `withdrawn.csv`, in the edition and in `latest/`, and the README tell people to delete their copies. The build stops at a path that no older index has.
Nothing here deletes anything. The owner does it, in this order: (1) send the new edition, so that `latest/` no longer leads to the file; (2) turn on the new links of the website; (3) delete every file that `withdrawn.csv` names from the bucket (`old_editions.py` lists them as GOES AT ONCE), and its folder's papers if
nothing else is in the folder, and a combined table that has its rows; (4) clear the copies in the network in front of the bucket for the same addresses, because the files were sent with leave to keep them for a year; (5) ask for the address and see 404. The old edition's `index.csv` still
names the file: it is not changed, because its other lines are right and people check it by its hash.

**The name of an edition** is the day it is built, `2026-12-28`; the first one is called `2026-12` and keeps that name. A second one on a day gets a letter, `2026-12-28b`. Names have to come one after the other in the
alphabet, because the newest edition of a source is found that way, and the build refuses one that does not. A month alone would not do: two editions can come in the same month.

**Publishing.** `python3 rst/publish_r2.py <folder> --edition 2027-01-04.0` lists what would go to the bucket and sends nothing; `--upload` puts it there; `--verify` compares what the public address gives. `rst/publish_combined.py` does the same for the combined tables, and `rst/publish_map.py <map_files.json> <folder>` for the tiles of the map, which are made on the Mac and copied to the server for it. All three send through `bucket.py`:
- It needs `aws` and the storage key, `credentials` and `endpoint` in `~/.config/road-commons-r2` (`--keys` for another folder). No login. The three scripts need nothing else from this repository, so they and the folder can be copied to another computer. It takes only files that passed the check (`<edition>.files.csv`), and tables only if every column was decoded in it.
- **Order:** tables and all papers, then `index.csv` and `index.parquet`, then `latest/`. After each of the three the bucket is listed, and size and checksum of every file are compared. Only then the next begins, so no index names a file that is missing or wrong.
- **A file that an older edition in the bucket has byte for byte** is copied inside the bucket and not sent. Which ones, the lists `<edition>.uploaded.csv` say: keep them beside the editions, and send from one computer only.
- **Never over a file of an edition that is out.** It stops before the first file if the bucket has one under this edition's name that the lists do not know, or if a list has another checksum for it.
- **When it is cut off,** by the network, a full disk or a person: the same command again. What is in the list and in the bucket is not sent twice; a file that came with other bytes is marked `wrong` in the list and sent again. Until the end readers see the edition before. What was sent and is no longer in the bucket was deleted by a person: then it stops, and never sends such a file again by itself.
- `FULL`, 600 GB, is the most that the bucket may hold after an upload. `LARGEST`, 500 MB, is the most for one table: the network in front keeps copies of files up to 512 MB. `release.py` packs a table above it once more, at a higher level, and the check stops at one that is still above. Combined tables may have 1 GB.

**What may go from the bucket.** `python3 rst/bucket.py > listing.csv` lists it, and `python3 rst/old_editions.py listing.csv --editions <folder> --site <docs of the public repo>` says what the rules of DECISIONS.md, 4, would delete, and why each edition stays or goes. It only prints. Nothing here deletes, and the first real run needs the owner's yes.

**Nothing counts before it was read back.** On 2026-12-23 a finished table of 1.79 GB on the exFAT disk had a foreign block of 1 MiB in it, though its run ended without an error. So `safely.py` writes everything in `rst/` and the
lines of `map/`: to `<name>.part`, flushed to the disk (`F_FULLFSYNC` on a Mac), dropped from the memory of the system, and read back. A table is then decoded in every column and its rows and a hash of all values are compared
with the query, a plain file by its SHA-256. Only then it gets its name. If it does not compare, the run stops with `Damaged`, the old file stays, and so does the `.part`: keep it, and do not trust that disk.
- `rst.release check` decodes every column of every table and writes the day into `<edition>.files.csv` (`decoded_in_full`); `publish_r2.py` refuses an edition without it. A list from before 2026-12-23 has none: run the check again.
- The SHA-256 in `state.json` is that of the bytes as they came in. `python -m rst verify-raw [source] [--out list.csv]` reads the raw files from the disk and compares them, and changes nothing. Exit code 1: something is damaged or missing.
- On an exFAT disk every step prints a warning. What DuckDB puts aside while it works is compared by nobody, so set `RST_TMP` to a folder on another disk there.
- In a new script: `safely.table(con, sql, path, options)` instead of `copy (...) to`, with `once=True` if the query reads from the network or does not give the same twice, and `safely.data(path, bytes)`. A test holds this for `rst/`, `map/` and `website/`.
  `coverage_map/`, `built_up/` and the scripts in `handback/` still write by themselves.

**Two computers.** The folders of the Mac stand in `places.py` and nowhere else; the environment goes before them (`RST_DATA`, `RST_TMP`, `RST_HELD`, `RST_MAP`, `COVERAGE_MAP` and the others listed there), and on another computer it has to name them.
`writer.yaml` names the one computer and folder where raw/ and out/ are made, and the folders that are closed. Every step that writes, and every table, download and paper on its own, stops at a closed folder, also through a link. In any other
folder work is free, and `rst` says that it is a trial. Only the Mac asks publishers: elsewhere `RST_NO_REQUESTS=1` stops each request before it is made, because the notes of `hosts.py` are on one computer. A download goes into a folder of its own
on the Mac, `raw/<source>` is copied to the place that counts, and `verify-raw <source>` there says whether it arrived.
To move the place: `python -m rst.handover list` on both sides, `compare` with the list from the day of the last move, copy what it writes into `--take`, list and compare again until all is the same, and only then change `writer.yaml`. It stops if both sides
changed a file, or the side that did not count. How the work runs on Buildhost: `handback/on-linux/README.md`.
Another processor gives other last digits of lengths and of changed coordinates, so a table converted there has another SHA-256; `handback/on-linux/alike.py` compares such tables. Tables that were only copied keep their fingerprints.

**Fingerprints of downloads.** `python -m rst.fingerprints` writes `fingerprints.csv`, the size, SHA-256, date and ETag of every raw file; `compare()` tells a later run what is unchanged, changed or gone. Internal, not released.

**Before a build** (the whole way to a new edition: [../RUNBOOK.md](../RUNBOOK.md)): `python -m rst.release ready <folder> --edition 2027-01 --previous 2026-12 --only next.csv --earlier next.csv` names in one go everything that would stop it, not only the first thing. What a machine can put right without judgment it does and says so (`mend.py`): lists of rows in `rst/kept_rows/` that
are older than their tables, if hardly anything in them changes, and evidence that a person saved by hand, if the config has its `sha256`. A license, a rule or a decision it never touches.
Then it says what `check` would say of the tables, with the check's own functions (`foresee.py`): each table is laid out as the build does it, but nothing is written, and held against the edition before. That finds code that was not committed, odd jumps, lost keys, what is gone, lanes that nothing shows to be right, sums that do not fit, and reasons that
nothing needs. For what may stay it prints lines for `release_known.yaml` with an empty `reason`; an empty one fails, here and in the check. The first run takes as long as laying out all tables; what did not change since is not looked at again (`ahead/` in the folder of the editions, which can be deleted). `--quick` leaves this part out.
It does not see what only the finished edition has: texts and papers, names of files, sizes, a damaged file, lines outside their country. The check stays the last word.

**Several at once.** `RST_WORKERS=4` lets `plan`, `ready`, `build` and `check` work with four processes (`side_by_side.py`), each with `RST_THREADS` and `RST_MEMORY` of its own; the default is 1. The result is the same for any number, byte for byte: a process hands back its rows, and they are put together in the order of the sources, not in
that of finishing. An error in one stops all and names the source.

**Older editions and copies.** `areas/overlaps.py` finds which tables lie on the same roads and how often they agree (`areas/overlaps.csv`). Where another source has the same roads, the older or poorer record says `superseded_by` in `sources/` (SCHEMA.md), and `editions.py` applies it: the release leaves the
table out, or releases only the rows that `keep` names, or the table without the attributes in `columns`, as a new file; where only the lines can tell which rows the other source lacks, `areas/kept_rows.py` lists them in `rst/kept_rows/`, and the release stops when a table has changed since; the tables in `out/` stay as they are. While the other source is not released itself, the rule rests. `publish-check` names each rule, and says
`SKIPPED IN THE PLAN BUT RELEASED` where a plan in `areas/` skips a source that would still go out; `release build` prints the same.

**HPMS has two years.** `hpms_years.csv` says by theme, state and road class which one gives the limit or the volume, and why. The release summary, the map (`map/lines.py`) and the query in the
release's README all follow it through `hpms_years.py`; the tables stay as they are. A new state in `us_fhwa_hpms_2024` or
`us_fhwa_hpms_2024_traffic` needs a line there, or a test fails.

### Values that look right and are not

Three checks look for values that pass every range test and still belong to no road or to another one. Each runs once by itself, and each has its list of exceptions with a reason in `release_known.yaml`. Rows that `leave_out` names are not looked at.

| Check | Looks for | Runs in | Exceptions |
|---|---|---|---|
| `edition_jumps.py` | a table that differs oddly from the edition before | `release check`, for every table that changed | `edition_jumps` |
| `sorted_columns.py` | a column sorted apart from its rows | `publish-check`, and so a release, for every table with routes | `sorted_columns` |
| `hpms_jump.py` | volumes that a state bought from a company | `publish-check`, and so a release, for HPMS only | `volume_jumps` |

**Jumps between editions.** Compared are rows, km, empty values, unit, the share of km by value, by year and by basis, the level of volumes, and values that changed on lines that did not; the build puts the index of the edition before beside the new one as `<edition>.previous.csv`.
An odd jump fails the check, so nothing can be sent until it was looked into. An exception holds for one edition only, and one that fits nothing fails too. Older tables are read from the folder or, if they are not there, from their public address.
What the limits were tried on, 2026-12-22: limits of HPMS 2024 against 2025 (Missouri: another limit on 86% of the km whose line did not change; Maine: 13% of the km have moved to other values, close to the limit of 10%), counts of Great Britain, Victoria, Slovakia and the
French toll roads in two years each (all quiet), Mexico (a quarter fewer rows, as the 2023 file repeats some), and Finland's limits of September against December (quiet). It does not see a fault on less than a tenth of the km, lines that lie in the wrong place, or a source
that was wrong from the start. `python -m rst.edition_jumps --tables <old> <new>` compares any two files.

**Columns sorted apart from their rows.** This one needs no older edition. Missouri's limits in HPMS 2025 rise from 15 to 70 mph by route number, so nearly every road has another road's limit. The check looks in every number of every table with routes for a column that goes one way along
them and changes hardly more often than it has values. `python -m rst.sorted_columns` looks through all converted tables.

**HPMS and bought volumes.** The federal file does not say when a state fills it with a company's estimates. The check compares each release with the year before, by class of road, and looks for what Puerto Rico's looked like: volumes on many times the km of small roads, each road
its own value, and all at once. After a new release of HPMS: `python -m rst.hpms_jump us_fhwa_hpms_<year> --write` keeps its numbers for the year after.

**Whose lines are these.** Puerto Rico's lines in HPMS 2025 were OpenStreetMap's, moved by 36 cm, and were public for a day. So every table with lines is held against OpenStreetMap's roads **before it is called ready**, after `convert` and `validate`, and again when its lines have changed:

```sh
uv run --with pyarrow,numpy,numba,shapely python coverage_map/osm_check.py <source> [--areas US-RI,US-DE]
```

It takes seconds, needs the coverage map's points (`$COVERAGE_MAP/points/world`, by default on `/Volumes/external-disk`), downloads nothing and changes no table. It writes one row per file into `rst/osm_checks.csv`; commit that file. `publish-check`, and so a release, refuses a file
with lines that has no row, or whose lines are not those of the row, or with the finding `yes` and no verdict. Tables of points need nothing. The same source converted on another computer can have other last digits (1e-14 degrees), which gives another hash of the lines. So
`osm_lines.csv` keeps sums of the coordinates beside it: if the number of lines and of points is the same and no sum moved by more than 5e-8 degrees, half a centimeter in all, the lines count as the same, and `publish-check` says so. The command writes these sums; `--sums` adds them for tables that still have the lines of their row. A `yes` only says that the lines lie on OpenStreetMap's roads to the centimetre. Who took them from whom, a person finds out:

| Sign | Then |
|---|---|
| lines written with 7 decimals once, on the road, in a table that is finer | they took them from OpenStreetMap, which writes 7 decimals (Puerto Rico, a few rows of DiaLog), or from another file with 7 decimals, such as Canada's National Road Network (Grande Prairie) |
| names such as `residential` or `tertiary_link` among the roads | they took them from OpenStreetMap |
| points finer than 7 decimals, on a round grid of the publisher's own projection (1 mm in Sweden, 1 cm in Norway) | OpenStreetMap took them from the publisher |
| the distance is smaller after rounding to 6 decimals | OpenStreetMap has them from the Census Bureau's TIGER, which writes 6 |
| the whole table is written with 7 decimals (Canada, Ontario) | the form says nothing; look for known imports and the tags of OpenStreetMap's roads |

Then the same command with `--verdict shared|unclear|from_osm --reason "..."`. `from_osm` keeps the file at home until `leave_out` names it or the rows are taken out of the table. A verdict stays through later runs until clearly more lines match. Lines from a third file with an open licence need that file's credit too.
It does not see lines that were redrawn or simplified, a copy of fewer than one line in a hundred unless it was written with 7 decimals, or service roads and tracks. The evidence for today's verdicts: `handback/osm-copies.md`.

**Both sides of a border.** `uv run --with shapely,pyarrow,numpy python -m rst.border_check` compares the volumes of two neighbors where a main road crosses their border: countries, and US states in HPMS. It writes `areas/border_check.csv`,
worst first. It fails nothing and sets no flag; the rules stand at the top of the file. What somebody found behind a ratio outside 0.5 to 2 stands in `areas/border_causes.csv` and comes back into the table with every run. Run it by hand after a new source or edition near a border.

**robots.txt.** Before the first request to a host, every step reads its `robots.txt` and keeps to it, `Crawl-delay` and redirects included:
to the rules for our own name (or `*`) and to those for every agent of Anthropic that the file names (ClaudeBot, Claude-User, anthropic-ai, ...). One that closes the address is enough. A closed address
stops the step. So does a redirect to a host that was not looked up before: its `robots.txt` is read and kept, and the next run goes on, after you had a look. No file (4xx) means no rules; an error (5xx, 429) or no answer means that scripts stay away. What the hosts said is kept in `raw/<source>/robots.json`,
and `publish-check` refuses data that came from a closed address until the config has an open one and the source was fetched again.
Data from a host whose `robots.txt` fails is refused too, until it answers or the owner decides. `python -m rst.robots [source ...]`
reads these files again and nothing else. There is no switch. For a case the owner of this project has decided, the config can say
`robots_exceptions: {<host>: {reason: ..., decided_on: 2026-12-22}}`.

**When a server has had enough.** `hosts.py` keeps one note per host, in `~/.cache/road-data-build/look` whatever `RST_DATA` and `RST_TMP` say, for every fetch, sample, licence page and `look.py` on this computer. One request at a time
goes to a host, whichever program and thread it comes from. The first 429 ends the program and closes the host to all of them for a day. If it names a `Retry-After` of at most 60 seconds, there is one wait and one more try, once a day per host. A 403 closes its host for a day too, whatever a program still has in its list, except on servers that many owners share, such as ArcGIS Online (`SHARED`); other servers of the same owner are closed by hand with `hosts.close(host, why)`. An address that answered 401 or 403 is not asked for
again. After an error (5xx), a timeout or a cut connection there are at most three tries, then the run stops; run the same command again later to go on. A `/vsicurl/` address in a sample is fetched in the same way, and the reading starts from the saved file.

**No library asks by itself.** GDAL, inside DuckDB, fetches what some files name: the schema of a GML file from a WFS, the coordinate system of a GeoJSON, the source of a VRT. `offline.py` shuts that off as soon as `rst` is loaded, so a script of its own that opens files with GDAL needs `import rst` first; `tests/test_offline.py` checks it.

**Looking something up.** Single pages (terms, contacts, a service's description) are read with `python -m rst.look <address>`, by people, scripts and subagents alike. Its first call for a host only prints
the `robots.txt`; after that every call waits for the host's `Crawl-delay`, at least a second, whichever program asked last, and an address that was refused once is not asked for again.
Never put a person's name, an email address or anything else about a person into an address or a search; the tool refuses email addresses.

`RST_THREADS` and `RST_MEMORY` set the threads and memory of DuckDB for a conversion (defaults 3 and `6GB`), `RST_TMP` the folder for
what does not fit in memory (default `$RST_DATA/tmp`, at most 50 GB): put it on a fast disk for sources with millions of lines.

**Is it still current?** `uv run python -m rst.fresh --plan` lists the hosts, `--host <host> --out <table.csv>` asks one: has the data changed since our download, and are the words the licence was read from still on their page? It obeys robots.txt through `look.py`, sends one request per source and page, stops with a host after a 401, 403 or 429, and changes nothing but its table. `WORDS GONE` means: read the page again before the next release. `cannot tell` is common, because many publishers give no date.

**Every week.** `python -m rst.source_check` does this for every released source by itself and writes `status/`: `sources.csv` (one row per source), `history.csv` (a line for each change) and `runs.csv` (a line per run). `--plan` counts the requests by host and asks nobody;
`--public <file>` writes the table that may be public (`public_table()`, for the site's build later). One failed week changes nothing, the second makes it `no answer`; license words that are gone come first in the log. It commits nothing: a person reads `status/log/<day>.txt` and commits `status/`.
**The weekly run is a public GitHub Action** in road-commons (`checks/`), once the owner has agreed to publish it. Its list comes from here, after each edition: the command at the top of `website/checklist.py`.

Everything is written under `$RST_DATA` (default `/Volumes/Closed SSD/road-data-build`):

| Path | What |
|---|---|
| `raw/<source>/<area>/pNNNNN.csv.gz`, `state.json` | pages exactly as served, and how far the fetch got |
| `raw/<source>/<area>/<file>`, `state.json` | for `method: file`: the files as served, with their size, date and SHA-256 |
| `raw/<source>/totals.json` | the publisher's own counts and lengths per area and road class, if it has them |
| `raw/<source>/licence/` | the licence pages, a new copy whenever the content changed; `evidence.json`, the last reading at which every page said what it has to, with addresses, days and SHA-256; `readings.jsonl`, a line for every reading, also of a page that changed or is gone. Lines and copies are only added |
| `raw/<source>/robots.json` | what the `robots.txt` of the source's hosts said, and when |
| `raw-versions/<source>/<UTC time>.json` | copies of the file lists in the bucket, one for each version of the raw files: every file with size, SHA-256, MD5 and its place in the bucket |
| `raw-aside/<source>/` | downloads that `raw_copy.sh aside` moved away; a person deletes them |
| `out/<source>/{speed_limits,speed_limit_areas,traffic,observed_speeds,road_attributes}/<area>.parquet` | the converted tables |
| `out/<source>/source.json`, `README.md`, `LICENSE.txt` | origin, credit, licence, coverage, caveats, and every file with its SHA-256 |
| `out/<source>/stamp_check.json` | rows and content hash per file, before and after the last `stamp` |
| `out/<source>/stats.json`, `stats_by_area.csv` | counts, km, flags, extents and top values, compared with the publisher and the catalogue |
| `out/<source>/rows.json` | per area the rows that were read, written and left out, with the rule that left them out; `validate` stops at rows that are gone without a rule. A source cut into areas has `whole` in its config: the rows of the publisher's file, so that an area nobody listed is seen |
| `out/<source>/sample_check.json` | 30 random rows per table compared with the live API, or with another copy of the same data |

`fetch` never replaces finished areas. **To refresh a source:** `handback/on-linux/raw_copy.sh aside <source> [area ...]`, then `fetch`, then `raw_copy.sh copy`. `aside` moves the old download to `raw-aside/`, and only if the bucket has every file of it as part of a version;
licence pages and `by_hand/` stay. Do not delete `raw/<source>`: they would go with it. `raw/<source>` holds one state; the versions are in the private bucket (`raw_versions.py`, [handback/raw-versions.md](../handback/raw-versions.md)). Files and layers added to a config after
its fetch was finished are fetched when it runs again, each with a date of its own; `convert` stops until they are, and if a table gets no rows.
A fetch stops if the publisher changes the data partway through.

## Metadata and licences

Each Parquet file carries its origin as key-value metadata: `source_id`, `title`, `publisher`, `landing_url`, `data_url`,
`retrieved_at`, `source_updated`, `source_modified`, `raw_sha256`, `licence` (SPDX id), `licence_name`, `licence_url`,
`dataset_terms_url`, `attribution` (the credit line to print), `licence_checked_on`, `changes` (the notice that the data was
edited), `rst_commit` and `schema_version`. `rst_commit` ends in `+uncommitted` when `rst/` or `pipelines/` differed from the
commit: commit, then run `stamp` and `describe` for a clean one. The licence facts come from the source's record in
`sources/`; `SCHEMA.md` lists the fields and `check.py` wants all of them for a source with a pipeline.

`publish-check` refuses a source whose licence has a `hold`, or was only read once (`first reading only`). It also refuses unless redistribution, commercial use and changes are all allowed, the licence page is
saved, and every file carries the current licence facts. A source whose licence is share-alike is refused with a
message of its own: such data is not republished (DECISIONS.md, 3).

## The tables

Speed limits and traffic are separate because their columns, basis and defaults differ and most sources have only one.
A section with both keeps the same `source_record_id` in each, so they can be joined again.

**The same raw files give the same table, row for row in the same order.** (Not always the same bytes: with several threads a row group can end a little earlier or later. An edition goes by the rows.) Rows are sorted by place, which lets a reader skip the row groups of other places, and rows of one place by route, start, record id and direction (`PLACE`
and `ORDER` in `convert.py`). DuckDB works in threads, so a config must not leave a pick to chance: `the_one(x)` where a group can have only one value (the conversion stops if it has two), else an aggregate with an
order. `picks.py` lists the forms, and `tests/test_same_again.py` refuses the others.

`observed_speeds` has the mean speed that was driven, never a limit: `mean_speed_original`, `mean_speed_unit`, `mean_speed`, `mean_speed_kmh` and `basis`. Which month and hours it is for
stands in the comment at the top of the source's config and in `extra` (Seoul).

`speed_limit_areas` has the columns of `speed_limits`, but each row is an outline and holds for every road inside it, such
as a Japanese zone 30. Its rows have no length and never count as road km.

`road_attributes` has the road itself, several values in one row, made by `attributes.py`: `lanes` (both directions together, on a one-way section its own; with the flag `lanes_directions_not_stated` it is not said which; on a divided road the inventory line of HPMS lies on one carriageway and still has the total of both), `lanes_forward` and `lanes_backward` (along and against the drawn line), `lanes_one_direction` (which one is not known), `surface`,
`iri_m_per_km` (roughness) with `iri_date`, `access_control` (`full`, `partial`, `none`), `lane_width_m` (one lane), `carriageway_width_m` (without shoulders), `paved_width_m` (all that is paved), `road_width_m` (from edge to edge with the shoulders, paved or not, which is the meaning of Overture's `width_rules`), `width_unspecified_m` (a width as published, where the publisher does not say what it includes; it counts as a width in the tables of coverage and never goes into `width_rules`), `road_reserve_width_m` (the land set aside for the road, such as the width in a Japanese road register; it is often more than the road itself, so it never goes into `width_rules` and does not count as a width in the tables of coverage), `median`, `median_width_m`, `shoulder`, `shoulder_width_right_m`, `shoulder_width_left_m`.
Shoulders are the right and left one along the section's direction; on a divided road the left one is toward the median. Each has the publisher's own value in `<name>_original` (without the `_m` or `_m_per_km`), numbers with a unit also `<name>_unit`. There is no `basis`: no source says how a value was made. Flags belong to one value and carry its name:
`<name>_out_of_range` and `<name>_unknown_code` (the value is null, the original stays), `<name>_not_believed` (also null: other evidence shows that the publisher's value is wrong), and `<name>_one_value` where one value has 99% or more of the km of a road class in an area, over at least 20 km. That is what a filled-in default looks like,
so those km are given apart; on motorways it can also be the plain truth (12 ft lanes, paved shoulders). `access_control` is not tested in that way, because one value on a class is mostly true there; in Montana and Colorado, where `partial` stands on whole classes, it has `<name>_suspected_default`. `<name>_suspected_default` marks values that the publisher's own rule fills in, or for which its figures show such a rule although it names none (the German states' two lanes, also on roads 3 m wide); the comment in the config says which, with the figures. A publisher that keeps lanes and surface in layers of their own gives rows with one value each; nothing is joined. Where a source has limits or volumes too, the attributes are a source of their own (`<source>_attributes`) with
the same `source_record_id`. For a source that is files, km are those of the drawn line, `expected: road_attributes:` has `rows` and, per attribute, `values` (SQL that counts them in the publisher's file), and the second column that the `sample` SQL returns is
all original values in one text, in the config's order: `lanes=2; surface=7`. `surface` is `asphalt`, `concrete`, `chipseal`, `paving_stones`, `sett` (cobbles), `metal`, `wood`, `compacted` (neither paved nor loose gravel), `gravel`, `dirt`, `other`, or no more than `paved` or `unpaved`.

`restrictions` has how high, wide, long or heavy a vehicle may be, and bans of trucks, one row per limit, made by `limits.py`; the design with its reasons is in `handback/restrictions.md`. **No list of limits is complete, and a number can be
wrong or out of date: do not route trucks by it alone. The signs on the road decide.** `rst publish-check` refuses the table (`HELD_TABLES` in `provenance.py`) until the owner says yes. Columns: `kind` (`height`, `width`, `length`, `weight`, `combination_weight`,
`axle_weight`, `axle_group_weight`, `payload`: what a truck may carry by its papers, never its weight, `ban`; where `vehicles` is `all`, a ban is a closed road or bridge), `limit_original` with `limit_unit` as published, `limit_value`, `limit_si` with `limit_si_unit` (metres or tonnes), `comparison`, `weight_meaning` (`actual`, `permitted`, `unknown`), `vehicles`, `vehicles_original`, `exceptions` and
`applies_when` (the publisher's own words: many Finnish weight signs hold only while the ground thaws), `basis` (`posted`, `ordered`, `registered`, `unknown`), `drawn_at` (`sign`, `structure`, `stretch`, `unknown`), `bearing_deg`, `valid_from`, `valid_to`. A sign is a point and often stands well before the
place. Flags: `value_missing`, `value_not_read` (a text that is not one plain number), `value_doubtful`, and those of a source, such as `advance_sign`.
Why a number is doubtful is in `doubtful_because`: `impossible` (no sign can say it, outside `POSSIBLE`: 35,900 m, 3,500 t, 0; **only then `limit_value` and `limit_si` are empty**, the publisher's text stays in `limit_original` and nothing is guessed), `sign_differs` and `sign_of_another_kind` (somebody saw the sign),
`above_usual` and `below_usual` (outside `PLAUSIBLE`; the number stays, as a null would look like no limit, and 180 t at a ferry is real). `seen_on_signs.csv` lists the rows that somebody compared with a picture of the sign, with date and link; `seen_on_sign` says `same`, `lower_number`, `higher_number` or `other_kind`,
beside `seen_on_sign_date` and `seen_on_sign_link`. The sign's own number is not written down. A row found right is not doubtful, and a verdict holds only while our number is the one that was checked. Every config says in `signs_compared` how many places of a random draw were compared and how many were equal; the README beside
the files repeats it. **Never compared: Japan's and Novgorod's limits, Tasmania's weights, and the clearances of Kentucky and Norway.**

`clearances` has heights and widths that somebody measured or worked out, never beside the signed ones: `clearance_original`, `_unit`, `_value`, `_si`, `method`, `measured_at`, `measured_date`, `structure`. **A measured or worked-out height is not a limit. Most lie above what the
sign says, so never use one in place of a signed height. The plate can be 0.1 to 0.4 m lower: in Tasmania it was at 6 of 9 places whose plates were read in pictures.** Of two places in Queensland one plate was 0.1 m lower. The flag `sign_is_lower` marks the places seen. The table is held back too.

`controls` has stop signs, yield signs and traffic signals, one row per control and approach, made by `controls.py`; the design with its reasons is in `handback/controls.md`. **A place without a row is not a place without a sign: no list of signs is complete. Never conclude from it that a road has priority or that nobody has to stop.**
It is held back too. Columns: `kind` (`stop`, `yield`, `signal`), `kind_original`, `stands_at` (`junction`, `pedestrian_crossing`, `cycle_crossing`, `rail_crossing`, `one_lane_section`, `unknown`), `basis` (a sign: `posted`; a register's word without the single sign: `registered`; an order of an authority, which may have no sign yet: `ordered`; a plan:
`planned`; worked out by the publisher from something else: `inferred`; `unknown`), `drawn_at` (`sign`, `stop_line`, `stop_line_or_junction`, `junction`, `crossing`, `stretch`, `unknown`), `approach` (how we know which traffic has to stop: `heading`, `road_direction`, `two_points`, `side_road`: it comes out of a road that meets the one in `route_id` here, `unknown`) with `bearing_deg` (the way that traffic drives, 0 is north) and `direction`, `all_way`, `signs` (how
many the row stands for, where it is a count), `vehicles`, `vehicles_original`, `exceptions`, `applies_when`, `seen_on`, `valid_from`, `valid_to`. Where `approach` is `unknown` (flag `approach_unknown`), do not take the nearest road: a sign stands beside the road, and at a junction the nearest one is often the other.

Columns in all:

| Column | Meaning |
|---|---|
| `source_id`, `source_record_id` | catalogue id, and the publisher's id for the row |
| `area`, `county` | ISO 3166-2 style area; publisher's county code (US: 5-digit FIPS; Sweden's limits and surface: the län by its outline, see their configs) |
| `road_name`, `road_ref` | as published; signed route such as `I-95` |
| `route_id`, `route_from`, `route_to` | the publisher's linear reference, in its own units |
| `direction` | the traffic the section carries, or the limit applies to, as coded: `both`, `one_way` (one direction, but which way along the line is not known; the publisher's word for it is in `extra`), `forward`, `backward` (along or against the line; in Victoria worked out from the publisher's compass word and the bearing of the line, `compass()` in `convert.py`), `unknown`. HPMS does not say whether an AADT is always the two-way total |
| `road_type` | `one_way`, `two_way`, `ramp`, `non_mainline`, `non_inventory_direction`, `unbuilt` |
| `functional_class`, `functional_class_original` | name, and the publisher's code |
| `length_source_m`, `length_m` | the publisher's length, and the geodesic length of the line |
| `year` | the year the publisher says the data describes: a reference date, "Stand", "as of". Empty where the publisher names none (the owner, 2026-12-24, [DECISIONS.md](../DECISIONS.md)). The day of our download never stands in for it, nor the day a record or a service was last changed |
| `basis` | `posted`, `statutory_default`, `counted`, `estimated` (the publisher derived it), or `unknown` when the source does not say |
| `flags` | list, empty when nothing looks wrong |
| `extra` | JSON object with the other useful attributes in the same file, such as zone type, road authority or advisory speed. Names are set per source, nulls are left out, and it is null when nothing is left. HPMS leaves it empty |
| `licence`, `retrieved_on` | SPDX id of the source's licence, and the day the file was downloaded, so rows keep them when tables are merged |
| `geometry` | EPSG:4326. Left out when the publisher gives no lines (`geometry: none` in the config, so far the Japanese census) |

A row about one place has a point as geometry and a `length_m` of 0: the limits at Queensland's count sites, and Mexico's counts.
Their km say nothing; use the number of rows.

Dates of single rows stay in `extra` under the publisher's meaning: `valid_from` (Netherlands) and `speed_effective_date` (Ontario) of a
limit, `created` and `revised` of a segment (NRN), `decided_on` and `revised_on` of a police decision (Japan). `measured_date` is the day of a traffic count.

Look at `aadt_unit` before comparing volumes: it is `vehicles/day`, but in six African countries `passenger car units/day`, where a
heavy vehicle counts as 2.

How sound are the volumes? The best evidence so far is where main roads cross a border and two offices give a volume for the same road: the larger is 1.15 times the smaller at 1,069 crossings between US states, and 1.16 times at 85
between countries (median, 2026-12-23, `areas/border_check.csv`). 91 of them differ by more than 2 times. Single values can still be wrong, and the test says nothing about small roads.

`speed_limits` adds `speed_limit_original` (text as published), `speed_limit_unit`, `speed_limit` (same unit),
`speed_limit_kmh`, and for sources that have such limits `applies_when`: the hours or condition the limit is for, in words
(`06:00-19:00`, `outside 06:00-19:00`, `when raining`, `school zone times; not given`). Null means no condition is
published. A source without the column has no such information. `traffic` adds `aadt_original`, `aadt_unit`, `aadt`, `measured_date`, `aadt_single_unit`,
`aadt_combination`, `k_factor_pct`, `directional_factor_pct`. A release adds `heavy_share_pct` and `count_year`, which publishers have under many names: `rst/common_columns.yaml` says for every source where they come from, or why they stay
empty, and which vehicles its publisher calls heavy, with the place where that stands. A new source with volumes needs an entry there; `python -m rst.common_columns <source>` shows what comes out.

A road can have several rows: one per direction, or one per time. All are kept. Take the rows without `applies_when` for
the limit at an ordinary moment, and look at `other_limit_on_line` before keeping one row per road.

A code such as 999, or a value outside `valid_range`, becomes null and is flagged. The row and the original text stay.

| Flag | Meaning |
|---|---|
| `code_no_legal_limit` | the publisher's code for "no legal maximum" (HPMS 999); Indiana uses it on most local roads, so read it as "no value" |
| `out_of_range` | the published value is outside what is possible, so ours is empty |
| `not_a_number` | the published value is not a number, so ours is empty |
| `value_missing` | the publisher gives no value |
| `code_unknown` | the publisher's code for "unknown" (Canada -1) |
| `code_statutory_limit` | the publisher only says that the statutory limit applies (one half of some Japanese variable limits); `basis` is `statutory_default` and the value is null |
| `other_vehicles_only` | the limit is for goods vehicles or others, not cars. `extra.vehicles` has the classes |
| `tunnels_only` | the limit is for the tunnels in the section, not for the rest of it (orders of China) |
| `inner_lanes_only` | the limit is for the lanes that `extra.part_of_the_section` names, not for the whole road (orders of China) |
| `vehicle_class_unclear` | the publisher names the vehicles that the limit is for only as "other" |
| `weekday_not_annual_average` | the volume is for a weekday (Japan: in autumn; Taiwan: Tuesday to Thursday), not the average day of the year |
| `one_month_not_annual_average` | the volume is the publisher's mean of one month, which it gives in place of a yearly one (May on Taiwan's freeways; in Vienna the newest month of 2025, in `extra.month`) |
| `code_not_applicable` | the publisher's code for "no limit applies here" (Netherlands NVT, mostly cycle paths and footpaths) |
| `code_undocumented` | a code that the publisher's documentation does not explain (Netherlands NOA) |
| `conditional_limit` | the limit holds only at the times or in the conditions in `applies_when` |
| `other_limit_on_line` | another row on the same line, for at least 20 m or 90% of a shorter row, has a different limit: the other direction, another time, or two zones that overlap. Rows under 5 m are not tested |
| `differs_from_general_limit` | the limit is none of the general limits in the law of that country or state, so somebody must have set it; this is inferred from the value, and `basis` stays as it is. Tested on Finland's state roads, where a register gives the truth: 0.01% of the flagged km have a general limit after all. Without the flag nothing is known: 20.7% of the km there with a general value (50 or 80) are set. Given for the Netherlands (not where the publisher filled the value by algorithm), Norway's public roads, Victoria, Finland's municipal roads, Ain, Aveyron and England's trunk roads |
| `sign_not_recorded` | the publisher calls the limit posted, but none of the signs that it saw on this stretch has the number (Victoria's AusRAP survey), so it may rest on something else |
| `regulation_only` | the publisher knows no posted limit for this stretch, and the value is the limit of the regulation for the road. Where it gives both, they differ on 37% of the rows, so the sign may say something else (Massachusetts) |
| `signed_limit_differs` | the publisher's list of signed stretches has another number on at least half of the row than the row itself; the value is the row's |
| `general_limit_likely` | the source names no order for this limit and the value is the general one in the law (Sweden: 50 in towns, 70 outside, 110 on motorways; Kentucky: 55 and 35 on state roads; Washington, D.C.: 20 on local streets), so it is probably the general limit; some of these are set. `basis` stays what the publisher says: `posted` in Kentucky, whose field is defined as the posted limit, else `unknown` |
| `may_be_general_limit` | the limit has the value that the state's law gives such a road where nobody set another one, and neither the source nor the state's own file says whether somebody did (HPMS 2022, by state, value and kind of road). HPMS 2025 and 2024 have such values too, but not this flag. Less sure than `general_limit_likely`, where other rows of the source do name an order. `basis` stays `unknown` |
| `posted_or_estimated` | the publisher's own definition says that the number is the posted limit or an estimate, for finding routes, and the file does not tell the two apart (Minnesota's road centerlines). Every row of such a source has it; `basis` is `unknown` |
| `unusual_step` | speed limit not a multiple of 5 mph (10 km/h), unless the source lists the value as normal |
| `suspected_class_default` | the limit looks as if it was filled in by kind of road, because one or two limits stand on nearly all roads of a class; the tests are listed below. It can be true all the same. Also on Georgia's repeated volumes of HPMS 2024 |
| `default_doubtful` | the limit is the general one that the law sets, on a road where it is often not the real one: New York City's 25 mph on expressways, tunnels, and bridges of other authorities, Kentucky's 55 mph on divided highways. The value is unchanged; it may be right |
| `source_error_likely` | the value stands so at the publisher but cannot be right, seen by comparing it with the rest of the same road or state, or with a neighbor's count where the road crosses the border; the source's known faults say how. The value is unchanged |
| `outdated_likely` | the limit is probably an old one: Utah's file has no Interstate at 80 mph, which HPMS 2025 gives for 1,975 km there. The value is unchanged |
| `later_order_not_read` | a later order changes this limit or may do so, and its text was not found (Egypt); `extra.later_order` names it. The value is unchanged |
| `order_ended` | the order that set the limit has ended by its own dates, and no later one was found (Novgorod, 2024-05-01 to 2026-05-01): not today's limit |
| `differs_from_hpms` | US local files: in this county at least 20 km could be compared with HPMS 2025 and less than 60% of it has the same limit. It does not say which side is wrong. Since 2026-12-23, where a file names the owner of a road (Sarpy, Hartford, Bloomington), only on the roads of the state: there the state sets the limit and the local file is probably old |
| `repeated_value` | one traffic value on at least 100 routes and 1% of the road class's km in the area (20% if it is below 100 or ends in 0 or 5), as when a class average is copied to uncounted roads. In Wallonia: the same value on three roads or more. On US bridges: at least 30 bridges and 1% of the class in the state (5% if it is below 100 or ends in 0 or 5). Not used for HPMS, see `given_to_group` |
| `given_to_group` | HPMS only: the volume was most likely given to a group of roads, not counted on this one, which is inferred from the values. The value stands on at least 10 roads of the class in the county and has 5 times the km of the values near it. `basis` stays `unknown`, because the file does not say how a volume was made; it does not count as an official volume |
| `estimate_from_count` | an estimated volume that rests on a count on this road: an older one brought forward to `year` or left as it was, or a short or partial one scaled up. The publisher says so for the row. The older count may be an estimate itself where the publisher only says "the year before" (Great Britain) |
| `estimate_without_count` | an estimated volume for a road that was not counted: from a traffic model, statistics, counts on other roads, or judgment. The publisher says so for the row |
| `estimate_unexplained` | an estimated volume, and the publisher does not say which of the two it is. Often it calls every row of the table an estimate (Iceland, Berlin), though many rest on a counter |
| `measured_date_missing` | the publisher gives no day for the count |
| `measured_date_implausible` | the day of the count is before 1980, or after the year that follows `year` |
| `measured_over_5_years_old` | the count is more than five years older than `year` |
| `heavy_share_filled_in_likely` | only in releases: `heavy_share_pct` is one round number that stands on so many rows of the source that it was probably filled in (5% in Loir-et-Cher, 10% in South Dakota, 2% in Indre-et-Loire) |
| `heavy_share_estimated` | only in releases: `heavy_share_pct` is an estimate: the publisher calls it one, or took it from another station, or the volume itself is `estimated` |
| `heavy_share_may_be_estimated` | only in releases: `heavy_share_pct` may be an estimate, because the publisher does not say how the volume was made. So in HPMS, where a state may take the number of trucks from a similar road |
| `trucks_exceed_total` | truck volumes add up to more than the total |
| `ferry` | a ferry line, not a road (Norway) |
| `path_likely` | probably a path for walking and cycling and not a road: the same database has no speed limit there, and has one for every road open to cars (Sweden's widths). Our finding, not the publisher's word; the row counts like the others |
| `length_mismatch` | line length differs from the published length by more than 20% and 50 m |
| `length_not_read` | the publisher's length is not one plain number, such as 2,058.00 km for a street, or cannot be right; `length_source_m` is null and the text is in `extra.length_as_printed` (Vietnam) |
| `straight_line` | the line is only the straight line between the two ends of the section, not the road's course (Great Britain's major roads, New Zealand's volumes) |
| `approximate_line` | the publisher gives only road number and km; the line is drawn through the road's kilometre posts, about 1 km apart (Latvia, Alberta); or only the two cross streets, and the line is cut from the agency's own street lines (Sacramento County). The line is ours, the value the publisher's |
| `bought_data_input` | the agency's own result, but data that it bought from a company helped to make it, as the agency itself says (Finland's volumes, with mobile phone data of Telia). The company's own figures are not in the file |
| `at_most_100` | the publisher only says "at most 100 vehicles" (Latvia); the value is null |
| `only_a_range` | the publisher gives a class and no number (Maine-et-Loire, "4 000 à 5 000 véh/j"); the value is null, the two ends are in `extra` as `aadt_from` and `aadt_to` |
| `several_limits` | the publisher gives two or three limits for one section and not where they change (England's trunk roads), or where or when each holds (Austria); the value is null, the text stays in `speed_limit_original` |
| `cut_at_zone_border` | the limit comes from a zone drawn as an area, which does not hold the whole road; the row is the part inside |
| `along_zone_border` | most of the row runs within 10 m of a zone with another limit, so the neighbour's limit may be the right one |
| `zone_of_a_structure` | the zone is for an overpass, underpass or intersection and lies over other zones on purpose; which road it means is not certain |
| `non_inventory_direction` | by the publisher's code this is the other side of a divided road. It can repeat the value of the first side, so it is in no total |
| `unbuilt` | by the publisher's code the road is not built yet |
| `total_on_both_sides` | the carriageways of a divided road each carry the total of both directions, so do not add them up (Virginia); on US bridges by what most of the state's pairs of bridges do, not looked at one by one; on one-way sections of Japan's census the volume has both directions, that of the road with its other half |
| `restricted` | by the publisher's code the road is not open to all traffic: closed or not yet open (Kentucky's `NOT OPEN`), private, or a path for walking and cycling (Napa County's trails) |
| `lane_count_total_of_both_sides` | road attributes: the publisher's number of lanes on this line of one direction is that of both sides of the road together; the side's own, if there is one, is in `lanes_one_direction` (Kentucky, HPMS 2025) |
| `unit_unclear` | the publisher does not state the unit of the number, or its papers name two. The value was converted from the only unit that makes sense of it, which stands beside it: feet or metres for the width of a road, feet for the height under a bridge in Kentucky, centimetres and kilograms on road signs in Finland. Volumes are given as vehicles where the metadata says both "passenger vehicle units" and "sum of all vehicles" (seven African countries), and in Chaiyaphum, Thailand, where only the name of the file says pcu; and in Mozambique (1994), where the column has no unit |
| `few_distinct_values` | the file, or its modeled part, has at most 12 different volumes, which look like class averages (African main roads, Massachusetts' local roads) |
| `affected_by_construction` | the publisher says that roadworks changed the volume (Durham, Ontario) |
| `carried_over_from_last_year` | not counted again; the publisher repeats the volume of the year before (Durham, Ontario). For Thailand's rural roads the publisher does not say so: the two values are equal. For Adams County, Colorado, an earlier year in the file has exactly the same number |
| `junction_road_by_name` | by the publisher's name the section belongs to a junction of the motorway ("PRIKLJ.", Slovenia), so the volume is probably that of its slip roads and not of the motorway; there are no lines to check it. The value is unchanged |
| `one_direction_counted` | the count has one direction only; the file does not say if the street is one-way or if the other side was not counted (New York City, Jefferson County in Colorado) |
| `suspiciously_low` | a counted volume so low that the recorder probably failed: under 50 a day in New York City, under 20 in Cleveland. The value is unchanged |
| `code_variable_limit` | the publisher only says that signs set the limit as traffic needs (Hamburg, Sweden); the value is null |
| `lanes_change_along_stretch` | the number of lanes changes on the stretch and the smaller one is given (Austria, Netherlands) |
| `lanes_directions_not_stated` | road attributes: the publisher gives a number of lanes and does not say whether both directions are in it or only one. It stands in `lanes` (`lane_count` of a release) as published. Do not add it up or hold it against the lanes of both directions (Madrid, two-way streets of Vitoria) |
| `lanes_doubtful` | the publisher's number of lanes is probably wrong for this line, so a release leaves `lane_count` empty: above 8 (Austria), or on the other side of a divided road in HPMS 2025, where most states repeat the total of both sides or always say 2. Decided by state, so a few numbers are right; not in Iowa and Indiana, which give the side's own. Also 1 lane on a two-way street of 18 ft or more (Bloomington, Indiana), and 4 or more on one side of a divided road where the layer probably means both (Napa County, Sandy Springs) |
| `older_than_five_years` | road attributes: the value is for a year more than five years before the release (HPMS 2016, Mexico's census of 2020). A gravel road may be paved by now, a road widened. The value is unchanged |
| `lane_width_doubtful` | road attributes: 17 to 24 ft is more than one lane; probably half of a street with its parking, or the whole street (HPMS 2025, mostly New York and Nebraska). The value is unchanged |
| `one_line_for_two_carriageways` | the line stands for both sides of a divided road (Norway) |
| `second_side` | a second row on the same line, for the lanes against its direction (Netherlands); leave it out when adding up km |
| `line_in_pieces` | the road's line has gaps, so the whole of it is drawn and not only the stretch (Finland) |
| `line_with_gaps` | the publisher gives the two ends and some points between; where those are too far apart nothing is drawn, so the line has gaps (Brazil's concession highways) |
| `surface_layers_disagree` | the publisher has a paved and a gravel layer on one stretch; the newest is given (Norway) |
| `surface_sides_disagree` | the surface was written down from each side of the street, and the two do not say the same (Mexico's census): both codes stand in `surface_original`, and the value is empty, or `paved` where both mean a paved street |
| `surface_some_lanes_only` | the layer was laid on some lanes only (Norway) |
| `surface_no_date` | the day the layer was laid is not known (Norway) |
| `surface_doubtful` | the publisher calls the road unpaved, and in this state or county a good part of the roads so called is probably paved (six states of HPMS 2025, Columbus). The value is unchanged |
| `carriageway_width_not_believed` | the publisher's width leaves less than 7.5 feet for each of the lanes that lie beside each other, so the value is null (Tennessee); the publisher's number is still there |
| `paved_width_doubtful` | road attributes: the number is given as the width of all that is paved, and is probably less than that: the lanes without the shoulders (Valencia's road catalogue), or one carriageway of a divided road (three motorways of Castile and León). The value is unchanged; it is not in `width_rules` |
| `median_width_not_believed` | the publisher's median is 999 ft wide, all nines and no measure, so the value is null (Tennessee); the publisher's number is still there |
| `access_control_not_believed` | the publisher's code cannot mean what its manual says, so the value is null (HPMS 2025: Indiana and South Dakota, which call Interstates uncontrolled, and city and county roads in Texas, which all have full control); the code stays in `access_control_original` |
| `median_not_believed` | the publisher says that an Interstate of four lanes or more has no median, on most of those in the state, so the value is null (HPMS: Iowa and Vermont in 2025, Oklahoma in 2022); the code stays in `median_original` |
| `median_doubtful` | road attributes: no median beside four lanes or more on an Interstate or another road with full control of access, which is probably wrong (HPMS, mostly Iowa's principal arterials). The value is unchanged |
| `lanes_one_direction_not_believed` | the publisher's lanes of one direction are all the lanes of a two-way road, so the value is null (HPMS, nearly all of Oklahoma in 2022); the publisher's number is still there |
| `lanes_doubled_likely` | road attributes: the number of lanes is even on every row of the state, also on ramps and one-way roads, where it is probably twice the true one (Missouri in HPMS 2025). The value is unchanged |
| `shoulder_width_right_not_believed` | the publisher has a width of 0 on the right beside a shoulder with a surface and has its width on the left, so the value is null (Indiana in HPMS 2025, which has the sides the other way round); the 0 stays in `shoulder_width_right_original` |
| `shoulder_sides_exchanged_likely` | road attributes: the widths of the right and the left shoulder differ, and the state most likely has them the other way round (Indiana in HPMS 2025). A width that is there is unchanged |
| `aadt_combination_not_believed` | the publisher's number of trucks with trailers is a copy of the trucks in one piece, so ours is null and no share of heavy vehicles is worked out (Massachusetts in HPMS 2025); the copy is in `extra.aadt_combination_original` |
| `surface_not_believed` | the publisher calls the road unpaved, and other evidence shows that these roads are paved (Arizona and Illinois in HPMS 2025), or two of its own fields contradict each other (Salta), so the value is null; its code stays in `surface_original` |
| `surface_from_the_road_type` | the source names the kind of road (motorway, two carriageways), and paved is concluded from it (Spain's national road map; no longer France, Flanders or São Paulo). `road_surface` of a release stays empty |
| `few_days` | the mean comes from less than 90 days (São Paulo state) |
| `few_months` | the mean comes from less than 6 months of the year (Brazil's federal roads) |
| `part_of_the_lanes` | the sensor counts only some of the lanes of its direction, such as a turning lane, or leaves the bus lane out, by the publisher's name of the place (Rouen); do not take it for the street |
| `uneven_days` | the days behind the mean differ so much that some are probably missing or the counter failed (Brazil) |
| `uneven_months` | the months behind the mean differ so much that some are probably missing or the counter failed (Brazil) |
| `road_code_corrected` | road attributes: the file's code of this section belongs to another road, because a spreadsheet counted on where it should have repeated the code. `road_ref` has the code of the row where the road begins, `extra` the file's own (Surin in Thailand) |
| `part_of_the_road` | road attributes: the row stands for the km of one kind of surface on this road, and another row for those of another kind; where on the road each lies is not said (Ayutthaya in Thailand) |
| `few_offences` | the limit comes from fewer than 10 speeding offences at this camera, so a typing error is possible (Peru) |
| `in_national_count` | a motorway or federal road whose count is also in the national table `de_bast_svz_2021` (Brandenburg) |
| `low_value_unexplained` | a limit below 30 km/h, for which the publisher gives no reason (Kamloops) |
| `place_doubtful` | the place on the map may be wrong: the road was measured anew since (Alberta), the two ends of a road are farther apart than it is long (New Zealand), the counts of one section lie too far apart (Mexico), cameras more than 2 km apart have the same place (Peru), or a US bridge lies more than about 0.5 km outside its own county |
| `data_problems` | the publisher notes trouble with this counter's data in the year and gives the volume all the same (one motorway station in Germany) |
| `previous_year` | the volume is of the year before, because the newest table lacks this road or count (Mexico, Castile and León) |
| `private_road` | a private road, by the publisher's own code (County of Grande Prairie) |
| `name_has_another_limit` | the publisher's name for the stretch is the text of an order, for this stretch or a longer one, with another number than the limit; which of the two holds is not said (province of Pisa) |
| `publisher_doubts_value` | from a layer of streets whose limit the city itself wants to check (Bologna) |
| `repeated_count` | the same count, listed again for another state the road runs through; do not add it up (Mexico) |
| `segment_missing` | the publisher's street section for this count was not found, so there is no line (Toronto) |
| `short_count_not_annual_average` | the mean of a few counted days, not adjusted to the whole year (Toronto, New York City, Cleveland). For Taiwan's provincial highways and the temporary counts of Rouen, Lille, Madrid and Haute-Garonne the number of days is not in the file or about a week. For Adams County, Colorado, this is our reading of "average daily traffic", as the publisher gives no method |
| `segment_far_away` | the publisher's street section for this count lies more than 100 m from the counter, so the place has the point of the count and no line (Toronto) |
| `trunk_road` | a main road run by the national agency; the city gives no limit for it (Edinburgh) |
| `year_missing` | the publisher gives no year for the volume (Kitchener, New Zealand) |
| `geometry_missing` | there is no line |
| `part_without_shape` | one of several parts of the line was a single point and is left out |
| `outline_not_closed` | the outline had a gap and was closed |
| `geometry_repaired` | the outline crossed itself and was made valid |
| `coarse_line` | two points of the line are more than 1 km apart, so it may leave the road |
| `value_not_read` | limits of vehicles: the publisher's text is not one plain number, such as `2•2 m`. The text is there, the number is not |
| `value_doubtful` | limits of vehicles: the number is outside what is likely (heights 1.5 to 7 m, weights 0.5 to 100 t; all bounds in `limits.py`), or a picture shows another one on the sign. `doubtful_because` says why; only an impossible number is emptied |
| `sign_is_lower` | a plate seen in a picture at this place says less than our number, see `seen_on_sign_link`. A row without the flag was mostly never looked at |
| `rounded_by_publisher` | the road file has the sign's number rounded to one decimal, mostly up; the number shown is the sign's, and `limit_original` the rounded one (Netherlands) |
| `number_of_another_kind` | the national sign register has this number beside the stretch only on a sign of another kind, such as a weight for an axle load: in `kind_on_signs` (Netherlands) |
| `tenth_on_sign` | the national sign register has a sign of this kind beside the stretch with a tenth of the number, such as 1.5 t for 15 t: one of the two lacks its decimal point, or has one too many (Netherlands) |
| `signs_have_another_number` | the national sign register has signs of this kind beside the stretch, all with another number (Netherlands) |
| `advance_sign` | a plate on the post gives a distance: the limit is further on, not at the sign |
| `for_another_road` | a plate or the sign's place says that the limit is for a crossing road or in the direction of an arrow |
| `exceptions_on_plate` | a plate lets some vehicles through; its text, if recorded, is in `exceptions` |
| `number_on_plate` | a plate has a number of its own, such as the height in the middle of an arch |
| `number_and_text_differ` | the publisher's number and its text of the same sign do not agree; the number is the one shown |
| `plate_may_belong_to_other_sign` | more than one sign hangs on the post, and the publisher does not say to which the plate belongs |
| `exceptions_in_order` | the order lets some vehicles through: in `exceptions`, in the publisher's words or its codes, such as `cityLogistics` (deliveries) and `destinationTraffic` |
| `several_limits_in_one_rule` | the rule names more than one size at once, a row for each; that each holds by itself is our reading |
| `not_yet_in_force` | the order begins after the day of the download, see `valid_from` |
| `plate_not_read` | the publisher has a plate under the sign without its text, or calls it unreadable: it may limit or lift what the sign says |
| `zone_sign` | the sign begins or repeats a zone, so it holds beyond its road |
| `closed` | the road or bridge is closed to all vehicles, by the publisher's record |
| `value_from_text` | the publisher's field for the number is empty; the number was read out of its words |
| `several_numbers` | the words give more than one number; the lowest is taken |
| `point_for_thousands` | the words say `3.000 kg`, read as 3,000 kg |
| `weight_in_words` | a ban whose words speak of a weight that could not be read as a limit |
| `area_outline` | the limit holds for the roads inside an outline, not for a line |
| `stands_for_no_trucks` | the weight (3.5 t in Austria, 4.5 t in Tasmania) is, or often is, the publisher's way to say "no trucks", and not what the road or bridge can carry |
| `publisher_files_differ` | two files of the publisher do not agree, mostly because only one has the limit; the lower number is the one shown |
| `publisher_fields_differ` | two fields of the publisher do not agree on whether the bridge is closed or has a posted weight |
| `destination_decides` | a ban for through traffic, or one that depends on where the truck comes from or goes to: see `applies_when` |
| `class_and_name_differ` | the ban's vehicle class and its name give different weights, so no number is shown |
| `vehicle_class_not_described` | the publisher does not explain the ban's vehicle class |
| `above_required` | the posted weight is higher than the one the publisher says is required |
| `only_on_axle_groups` | the publisher gives the limit per group of axles only |
| `repeated_row` | the publisher has the same limit on the same stretch a second time, also under an id of its own (Victoria's speed zones) |
| `a_place_not_a_stretch` | the stretch is a metre or less long: the limit is known at a place, not how far it goes |
| `one_lane_only` | the height is that of one lane; others may be higher or lower |
| `above_usable_height` | the publisher's lowest height is above its greatest usable height of the same road, so one of the two is wrong |
| `above_lowest_lane` | the height shown is a little above that of the publisher's lowest lane (5.4 and 5.37 m) |
| `approach_unknown` | of a stop, yield sign or signal: which traffic it is for is not known; the nearest road may be the wrong one |
| `for_side_road` | the sign is for traffic that comes out of a road that meets the one in `route_id` here; which road is not said |
| `announces_stop` | a yield sign whose plate says that a stop sign follows |
| `section_of_other_road_likely` | the sign does not look along the road section that the publisher names for it, which is mostly the road that is crossed |
| `several_approaches` | the publisher's record names more than one approach; each is a row |
| `several_places` | one record with more than one place; which approach belongs to which is not said |
| `approach_too_near` | the publisher's two points are less than 0.5 m apart, too close for a heading |
| `approach_far` | the publisher's two points are more than 100 m apart, and the road between them may bend: the heading is less sure |
| `use_not_given` | the register does not say what the signals are for |
| `not_at_grade` | a rail crossing where the road goes over or under the railway, although signs are given |
| `sign_without_limit` | the row is a sign that ends a limit, or begins or ends a town, a motorway or a road for motor vehicles only: it has no limit of its own, so the value is empty. `extra.sign` has its code, `extra.ended_limit` the limit that ends (France) |
| `position_estimated` | the publisher calls the coordinates estimated |
| `zone_part_unknown` | the publisher does not know whether the sign begins or ends a zone |
| `removal_date_given` | the publisher has a date of removal, and still lists the sign as standing |
| `temporary` | the publisher marks the sign as temporary |
| `sign_not_in_use` | the publisher marks the sign as out of use for a time |
| `post_ended` | the register has ended the sign's post, but not the sign |
| `face_unknown` | it is not known which way the sign faces |
| `road_link_unknown` | the road link that the row names is not in the publisher's file, so nothing is known about the road |

One row for each flag: a release prints the meaning for its users. The tests behind `suspected_class_default`: in this area at least 90% of the road class has a value and two values make up at least 90% of it. In US local files and HPMS 2024: one limit stands on at least 90% of the km of a county, or of a road class in a county, of 20 km or more. In HPMS 2025 also: one limit stands on at least 90% of the km of a road class with the same kind of route sign in a state, 20 km or more and at least 10 roads, only without an Interstate, US or state sign. On volumes: Georgia's repeated values of HPMS 2024 on local roads and minor collectors, a few round numbers.

The general limits, with law and page, are in `areas/general_limits.csv`.

For the states of the USA they are in `rst/us_general_limits.csv`, by value and kind of road; `rst/general_limits.py` makes it from `defaults/speed_limits.csv` and tests a row of HPMS against it. A fact in the row (class, sign, owner, median, lanes) can
rule a law out, a gap cannot. Only HPMS 2022 uses it. What it would do to the tables of 2025 and 2024 is measured in `areas/general_limits_effect.csv`.

## Length

`ok_km` in `stats.json` adds up every row, so a road counts once per direction and per time. For sources without publisher
totals `ok_km_once` counts each stretch of line once, however many rows lie on it (within 2 m, in the same or opposite
direction). Divided roads still count twice where the publisher
draws each carriageway as its own line.

Road attributes count the same way, in every table that has lines (`attributes.once`), and so do the km of each attribute, so that no part is more than the whole. Until 2026-12-24 only tables whose record ids began with
the kind of row (`surface:1`) did, and Slovakia (`1:surface:80-241`) came out at 59,200 km instead of 19,743. There a row that only begins where another ends does not count as lying on it (`beside` in `line_pairs`); the
limits still have the older rule, which takes up to 1% too much away where rows are a few meters long. `release check` stops at more than 1.2 times the widest attribute, at a share above 1, and at one below 0.1%, unless
`apart` or `thin` in `release_known.yaml` has the reason.

| Source | Rows, km | Line once, km | How it is drawn |
|---|--:|--:|---|
| `au_vic_speed_zones` | 427,583 | 216,238 | every road twice on the same line, once per direction; divided roads as two lines |
| `au_nsw_speed_zones` | 207,910 | 205,279 | once; divided roads as two lines; school and variable zones lie on top of the ordinary zone |
| `nl_wkd_maximumsnelheden` | 157,545 | 152,734 | once; divided roads as two lines; 4,451 km of extra rows for other hours and open rush-hour lanes |
| `ca_on_orn_speed_limit` | 257,800 | 257,727 | once; divided roads as two lines |
| `ca_statcan_nrn` | 234,509 | 234,483 | once; divided roads as two lines |
| `ca_qc_rqrr` | 145,988 | 145,809 | once; divided roads as two lines |
| `fi_digiroad_nopeusrajoitus` | 165,433 | 154,957 | once; divided roads as two lines; 9,706 km of extra rows are winter limits |
| `be_vlg_afgeleide_snelheidsregimes` | 124,883 | 66,588 | every road once per direction, on nearly the same line |
| `us_va_vgin_vdot_speed`, limits | 50,218 | 50,160 | once; divided roads as two lines |
| `us_va_vgin_vdot_speed`, traffic | 131,611 | 131,416 | the same |
| `africa_wb_aicd_roads` | 251,877 | 251,815 | once; coarse lines |
| `au_qld_traffic_census`, traffic | 100,388 | 34,849 | three rows a segment: each direction and both; divided roads as two lines. The segments are 33,472 km long |
| `at_gip_ogd` | 72,884 | 72,081 | once; divided roads as two lines; 15,251 km more have several limits and no value; about a quarter of the km are farm and other tracks |
| `no_nvdb_fartsgrense` | 250,059 | 249,602 | once; divided roads as two lines; 153,482 km are private and forest roads |
| `no_nvdb_trafikkmengde` | 61,926 | 61,901 | once; divided roads as two lines, each with its own volume; 2,360 km are ferry lines |
| `jp_jartic_traffic_regulations` | 236,540 | 232,319 | by hand, by 47 police forces: often once per direction, some metres apart. Within 15 m instead of 2 m it is 218,728 km |

`jp_mlit_road_census_2021` has no lines; its 196,240 km are the publisher's section lengths, equal to its own totals.

### What a second source adds: "new" km

Measured the same way everywhere, so that the figures can be compared. The first source of an area is the base; only its rows with a value count.

1. Take three points on each line of the second source, at 1/4, 1/2 and 3/4 of its length. If two of them lie within 20 m of a line of the base, the
   road is already there.
2. Of the lines left over, a one-way line or one side of a divided road is not new if two of its three points lie within 100 m of a line of the base: it
   is the second carriageway of a road the base draws once. For volumes it is one only if its value is within 10% of the
   base's, or about half of it (0.375 to 0.625 times), because parallel roads have volumes of their own.
3. What is left is new. Write it, not the total, into `areas/coverage.csv` (`overlap` is `subtracted`), into the letters and into `real_km` of the
   send-first lists, and say in the note how many km rule 2 took off.

If the file does not say which lines are one-way, use its median or carriageway field; without either, state the km within 100 m with the same value
as doubtful. If the publisher marks the two sides itself, take one side of them first, and
then rule 2, because the base may have drawn the other one. A sample is enough to rank a source; give its size.

## Numbers about an edition

`uv run --with shapely python -m rst.quality <edition folder or its index.csv> --to <folder>` measures every table of an edition, compares tables that lie on the same roads, and holds both against the edition before (about 15 minutes for
900 tables on two threads; `RST_THREADS`, `RST_MEMORY`). It reads the edition's files, or makes the tables from `$RST_DATA/out` where they are not at hand; `--converted` takes all of `out/` before there is an edition. A second run only
measures what changed. Run it before an edition goes out, and read `changes.csv` from the top; the end of the output has it in short:

- `fault`: a wrong unit (median outside of what is likely), one value in every row, two columns with the same number, repeated rows, a word that is not ours, an index that does not fit the rows. New ones only: what the last edition had already is not named again.
- `pair`: two sources differ by one factor on the same roads (2: lanes of both sides; 3.281 or 0.305: feet; 1.609: miles), or hardly ever agree. `differ_most` and `examples` in `pairs.csv` have the values and places.
- `changed`, `new`, `gone`: rows, km, share, median or upper end moved. Mostly the publisher; look at the source's hand-back first.

A finding is a question and no proof: look at the publisher's own rows before anything is changed. When all are answered, copy `metrics.csv` and `pairs.csv` of the run to `rst/quality_base/`: they are what the next edition is held against.
The first two are of 2026-12-24.

## Raw data that is not converted

| Source | Also in the raw files |
|---|---|
| `ca_on_orn_speed_limit` | addresses (1,045,942), underpasses (8,617), blocked passages (3,411), toll points (287), junctions, parsed street names |
| `ca_statcan_nrn` | the same tables as shapefiles, with address ranges, junctions, blocked passages, toll points and ferries |
| `jp_jartic_traffic_regulations` | 4.2 million other regulations with coordinates: stop signs 1,524,042; pedestrian crossings 1,021,405; compulsory directions 284,095; no parking 269,060; signals 199,453; stop lines 124,657; one-way roads 112,845; lane use by direction 92,916; lanes 81,611; bicycle crossings 73,416; cycling on the pavement 62,083; no overtaking across the centre line 40,075; closed to vehicles 29,553; roadside strips 17,035; pedestrian streets 16,881; bus and other reserved lanes 1,469; minimum speeds 36. Codes: annex 2 of the format description |
| `au_qld_traffic_census` | yearly volumes from 2015, volumes by 12 vehicle classes |
| `mx_sict_datos_viales` | only 2024 is fetched whole; the publisher's second table goes back to 2013 |
| `us_va_vgin_vdot_speed` | all 661,110 road lines with names and addresses. `SPEED_MPH` must not be published: part of it may come from Navteq |
| `jp_mlit_road_census_2021` | speeds and volumes by vehicle size and direction, probe counts, widths of the median, sidewalks and bicycle paths, 2015 values. Hourly volumes are a separate download (`zkntrf<nn>.csv`), not fetched |

## Adding a source

Add `pipelines/<source_id>.yaml`: how to fetch it, an SQL expression per output column, the unit, valid range and basis,
and the areas. `$RST_DATA/` in a config is the folder of the downloads, for a file downloaded by hand (`file://$RST_DATA/raw/<source>/by_hand/*.zip`) or a second copy to compare with, and `$RST_HELD/` that of the project road-attributes: no config names a folder of one computer. `${basemap_de}` is a date in `rst/file_dates.yaml`, for publishers that put the day of the file into its address: a new edition changes it there, once. Another kind of server than these needs a pair of functions in `fetch.py` (`METHODS`):

| Fetch method | What it reads |
|---|---|
| `socrata` | pages, with the publisher's totals |
| `held` | tables that the project road-attributes on this computer has read: `tables: {our name: its path}`, `files_of` (its raw folders, whose files with address, date and hash become those of the data), `commit`, `url_of` for a folder that names no address, `where` for the rows of an area |
| `file` | `files: {name: url}`, for one area. `cookies: true` is for a server that sets a cookie with a redirect and wants it back: it is kept in memory for that one download only. Look at the redirect first; one to a login, terms, consent or bot check is not for a script |
| `wfs` | `layers: {name: {type, key, columns, where}}`, pages as CSV. A layer whose `key` repeats needs `step`, how many keys one page spans |
| `arcgis` | `layers: {name: {url, columns, where, params}}` of a feature or map service, `url` with the layer number. Pages are GeoJSON in EPSG:4326, `<name>.00001.json.gz` and so on; `params` changes that, such as `{f: json}` for a server without GeoJSON. `at_least` is the fewest rows to accept, for a layer that the publisher empties and fills every night. Set `page_rows` to at most the layer's `maxRecordCount` |
| `ogcapi` | `layers: {name: {url, params}}` of an OGC API Features service, `url` up to and with `/items`. Pages are GeoJSON in EPSG:4326, `<name>.00001.json.gz` and so on, and each names the next. Many of these servers do not count (`numberMatched`); the state file then says so under `no_count`, so give `expected` a number of rows from another copy |
| `nvdb` | `layers: {name: object type}` of Norway's road database, for the day in `params.tidspunkt`. A layer can also be `{type, params}`, with a filter (`egenskap`) of its own, or `{type, params, of: layer, gone: n}`: the objects of that type that those of an earlier layer name as parent or child; `gone` of them the publisher has ended and does not return |

The last three may also have `files: {name: url}` beside `layers`, for a source that is partly plain files; everything lands in one folder and
one `state.json`. Their rows have to add up to the server's own count, or the fetch stops. `arcgis` also stops if the layer was
edited meanwhile. Read GeoJSON pages with `select unnest(features) from read_json('{dir}/<name>.*.json.gz', maximum_object_size=100000000)` (more than the largest page; DuckDB reserves it for each thread) and
`ST_GeomFromGeoJSON`. For a GeoJSON file from Socrata add `format='unstructured'`: DuckDB guesses another layout for it and reads zero rows without
an error, which only `expected` shows (`au_act_speed_zones_2020.yaml`).

For `file`, `read` is the SQL that opens the files ({dir} is the area's raw folder). `unpack: [name.zip]` unpacks large databases
into the temp folder first, where `read`, and the SQL of `sample` for a source with one area, finds them under {unpacked}; they are deleted afterwards; `unpack_as: gzip` keeps them compressed there (`<name>.gz`), for text that is many times larger than its zip. `raw_of: <source>` is for a second table of the same files (`de_by_ways_basis_dlm.yaml`): downloads and licence pages are those of that source and stand once. A database with true curves, which stops with "Unsupported geometry type in WKB", is read with
`straight(SHAPE)` and `keep_wkb := true` (rst/curves.py): arcs become pieces of at most 4 degrees. `{in:<zip>:<file>}` is the path of a file in a
zip whose folder is not known beforehand. `by_hand: <page>` is for a file a person has to download: its address is then `file://<folder>/<name>`, * allowed, and the page is what goes into the records.
`converter: rst.zones` lays zones (areas) over the lines of a road network and cuts them at the borders; its `overlay` names both, see `pipelines/nz_nslr_speed_limit_zones.yaml`.
`converter: rst.outline` says which county a line lies in, by `outlines`, for a source that does not name it; see `pipelines/se_nvdb_slitlager.yaml`.
`converter: rst.noise_report` reads the table of major roads of the noise directive (DF1_5) however a country spells its columns, and marks flows that are only the threshold of 3 million; see `pipelines/be_wal_bruitmroadso_2020.yaml`.
`converter: rst.grouped` marks the HPMS volumes that were most likely given to a group of roads, by one measure for both years.
`converter: rst.general_limits` adds `may_be_general` to rows of HPMS: is the limit one that the state's law may have given the road by itself?
`converter: [a, b]` runs two, one after the other. `general_flag: {facts_from: <source>}` (HPMS 2025 and 2024) stands for that second converter and the flag `may_be_general_limit`, and does nothing while `LIVE` in `rst/general_limits.py` is `off`.
`converter: rst.recode` is for shapefiles whose encoding DuckDB's GDAL does not know (CP949). An area's value fills {code} in names,
addresses and SQL; if it is a mapping, each {key} in them. In SQL it can be any text between quotes, elsewhere only a number, `null`, `true` or `false`, or
SQL that is marked as such, `surf: {sql: "j->>'PAVETYPE'"}` (`africa_wb_aicd_road_attributes.yaml`). `rst/checked.py` checks and quotes all numbers, codes and names of a config before they reach SQL. Reproject there with `ST_Transform`, and
split a row that holds several limits. Also set `expected.<table>.rows`, SQL for the row count from somewhere other than that
reader, and `sample`, SQL for a second copy of the data to compare 30 rows with. `au_nsw_speed_zones.yaml` is the shortest
example. Optional: `extra: {name: SQL expression}`; per table `value_sql` (the number inside a text such as `50 km/h`),
`applies_when`, `usual_values`, `other_limits: true` (turns on `other_limit_on_line`), `extra` and `flags` of its own, and
`columns` for truck volumes and for common columns that differ in that table.
`class_default` with `network: rows` is for sources that have a row for every road. `extensions` loads DuckDB extensions.

In `sample`, `requests: {name: {url, params, key}}` asks a live service and puts the reply at {name} in the SQL; `by_shape`
compares lines whose points differ in number; `sql` may be one text per table.

`licence_evidence` lists the pages the licence was read on, each with phrases it has to contain (`says`), or a `sha256` for a
PDF. **When a page changes:** if the words still stand there, the run goes on, says so and keeps the new page. If they are gone, or the page is, the run stops before the download. The data
that we hold keep the terms they were taken under, and `publish-check` only makes a remark; data taken after the day of the last good reading are refused until a person has read the new terms and corrected the record. The source also needs a full licence block in `sources/`. `pass_on: true` marks a publisher's file that has to go with the data, such
as Maryland's metadata entry: `describe` puts it beside the tables unchanged, and `publish-check` refuses the source without it.
If that file came inside a download, `in_raw: <area>/<zip>#<file>` in place of `url` takes it from there, without asking the publisher again (`mx_inegi_rnc_2026.yaml`). For a page that is closed to scripts, `by_hand: <page>`, `file: file://$RST_DATA/raw/<source>/by_hand/<name>` and `read_on: <day>` in place of `url` take the publisher's own file, a saved page or a metadata file, that a person
downloaded there on that day (`dk_vd_state_road_limits.yaml`). Notes that we made about a page are not such a file. A name with a value of the areas in it, such as
`{code}.xml`, stands for one file of each area, and a release puts it only beside the tables of that area (`mx_inegi_entorno_urbano_2020.yaml`).

When every area has a catalogue record of its own, as the 35 African countries do, give each area a `record` and describe
the whole in `collection`. Each file then carries its own record's id and credit. `unit` may use an area's value too.

If expressions are not enough, set `converter:` to a module with `prepare(con, cfg, area, folder)` that replaces the `raw`
view; it may also have `check_table`, which sets up what `expected` and `sample` read. `rst/events.py` is a general one for
networks with event tables (values between two measures along an element): see `ca_on_orn_speed_limit.yaml`.
`rst/members.py` reads tables that lie in a zip inside a zip, in an old encoding (`hr_hc_brojenje_prometa.yaml`) or in a Brotli-packed script (`es_mitma_mapa_trafico_2022.yaml`).
`rst/jartic.py` reads the Japanese police format, and `rst/nvdb.py` the road objects of Norway's NVDB, with `properties: {name: number}`. `rst/nvdb_limits.py` reads its heights and sign plates, `rst/digiroad_limits.py` the limits, bans and signs of Finland's Digiroad, `rst/awv_limits.py` the signs of Flanders, `rst/dialog_limits.py` the limits in France's traffic orders.
It draws an object that holds for one side of the road, or lies on one-way roads, in the direction of its traffic.
