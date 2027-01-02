# A key for our rows

**Built on 2026-12-24.** `release build` carries the keys (`row_key.take_over`), writes `row_changes.parquet`, and `release check` compares the two editions. What differs from the plan below:

- **One `row_changes.parquet` for the edition**, not one beside each table, with `added`, `gone` and `carried` (called `removed` and `moved` below). Rows whose key and place stayed are not listed, nor is a changed value: a join on `row_key` shows it. FIELDS.md has the columns.
- **A key that went and came back.** Only the edition before is asked. The same words about the same line make the same key again, so such a row has its old key back, and it means the same stretch. A row that comes back otherwise has a new one. No new row gets a key that
  another row had in the edition before.
- **Rows without a line that give the same place** (Japan's census: about 5 sections for each route number, 47 tables; also `hr_hc_brojenje_prometa`, `fr_doubs_comptages`, `br_der_rj_road_surface`, `co_casanare_roads`, `th_samut_prakan_highway_lanes`) are told apart only by a number that
  follows year, value and record id. A new value would have swapped their keys. They keep a key only if record id, name, county and the publisher's length are the same too, and get a new one otherwise. How their first keys were made has not changed.
- **`flags` and `direction` in `extra`** (`ALSO`) count as direction in the rules `reference` and `drawing` too.
- **A direction that is taken back.** Where a table said `both`, `forward` or the like and now says `unknown`, because the word was ours and not the publisher's, the row keeps its key (rule `direction`): same record id, same condition, one such row in each edition, and the lines lie beside each other. Without lines the place has to be the same too.
- **Two computers.** Ten tables converted on the Mac and on Buildhost from the same files: up to 100% of the lines differ in the last digits, and 20 of 1,206,958 keys differ, all in `de_sl_svz_2021`, where the publisher rounds to 8 decimals and so 1 in 1,000 coordinates lies exactly on the edge of the fifth.
  carry() finds all 20 again (`handback/keys-checks/two_machines.py`). So keys need no coarser rounding, which would only move the edge.

## Recommendation

**Yes. Add one column, `row_key`: 16 hex digits as text, first made from what the row says and where it lies, then carried from edition to edition by comparing the new edition with the one before.**

What a reader can rely on, in one sentence: *a `row_key` never moves to another stretch of road; when it is gone, that row has ended, and the edition's list of changes says so.*

- **What it identifies:** one statement of one publisher about one stretch: source, place, direction, condition. Not a row of one edition, and not the value: a new limit or a new count keeps the key.
- **How it is made:** the first 16 digits of the md5 of a JSON array: source family, publisher's route and measures, direction, `applies_when`, corner of the line, md5 of the line at 5 decimals. Rows that still say the same are numbered.
- **How it is carried:** a new row takes over the old key when (1) nothing in that array changed, or (2) the publisher's reference is the same and the two lines lie beside each other, or (3) the ends, the length and the course of the
  line are the same though the reference changed. Two candidates are no candidate. Everything else gets a new key.
- **What it needs:** the edition before, nothing else. No server, no list of all keys, no road network.

Why not simply a publisher's number or a hash: no key that is made from the row alone passed the marks below. The publisher's row number survived on **0%** of the HPMS stretches and pointed to another road on 98–99.9% of the common numbers
in Slovakia, France, Mexico and Utah. The publisher's reference survives on 94% in HPMS, and 3.6% of the keys then lie elsewhere (13.9% in Arizona). A hash of the line has no false survivors but loses 10–30%. Carried over, 99.4% survive and none lies elsewhere.

**The limit, plainly:** a key can only outlive an edition if the stretch does. HPMS cut its sections anew between 2024 and 2025: of 3,353,231 old rows only 31% are still drawn, so about a third keep a key and the rest end. No key can mend that; it takes
positions along the road, which is the matching we do not do now.

## The numbers

Measured on 2026-12-22 with `handback/row_key_measure.py` on 23 pairs of editions (and one edition fetched twice, where every key gave 100% and no false survivor). Each cell: **survives % / false survivors %**. The marks are at the end.

| Pair | Old rows | Still drawn | Publisher's row number | Publisher's reference | Hash of ends, 10 m | **Carried** |
|---|--:|--:|--:|--:|--:|--:|
| HPMS limits 2024→2025, ten states | 1,011,125 | 370,846 | 0 / – | 82.1–99.0 / 0.14–13.9 | 73.1–98.8 / 0 | **99.1–100.0 / 0** |
| HPMS volumes 2024→2025, six states | 2,342,106 | 659,127 | 0 / – | 85.3–97.5 / 0.29–6.7 | 70.1–96.4 / 0 | **97.3–99.9 / 0** |
| Slovakia, counts 2015→2022/23 | 5,359 | 3,292 | 0.1 / 99.9 | 99.8 / 1.2 | 71.5 / 0 | **99.4 / 0** |
| France, toll roads 2019→2024 | 1,192 | 791 | 2.9 / 97.9 | 87.0 / 0 | 71.3 / 0 | **100 / 0** |
| Britain, count points 2015→2025 | 22,754 | 13,343 | 92.4 / 13.7 | 92.4 / 13.7 (the same id) | 99.3 / 0 | **99.95 / 0** |
| Mexico, count points 2023→2024 | 12,249 | 5,026 | 1.3 / 98.6 | 81.3 / 18.5 | 55.0 / 0 | **45.3 / 0** |
| England, trunk roads 2017→2025 | 20,269 | 113 | 0 / – | 0 / – | 1.8 / 0 | **33.6 / 0** |
| Finland, Digiroad Sept→Dec 2026 | 1,018,441 | 1,018,437 | 100 / 0 | 100 / 0 | 100 / 0 | **100 / 0** |
| Victoria, volumes 2018→2019 | 14,662 | 14,662 | 100 / 0 | 100 / 0 | 100 / 0 | **100 / 0** |

- **Against the marks:** carried passes 19 of 23 pairs, the hash of the ends 4, the reference and the row number 1 each (Digiroad). It fails in Mexico (the 2023 file repeats rows, 43% are unique), in England (two different networks; 113 stretches in common),
  and on uniqueness alone in Slovakia (99.85%) and Victoria (99.56%), where the publisher has rows that say the same.
- **Finland and Victoria say little:** almost nothing changed between those editions.
- **The zeros of "carried" are partly by construction:** the rule asks for 80% of each line within 20 m, the check for 50%. And I designed the rule after I had seen the other keys. Two checks that do not use the rule: in ten HPMS states the
  road name differs on 1.3% of the 20,597 rows carried by their drawing, against 0.9% on lines that did not change at all, so names are spelled anew rather than roads swapped; and England showed a real fault, two halves of a roundabout with the same
  ends, which is now excluded and has a test.
- **What the reference's false survivors are:** the same route, measured anew. Of the pairs whose lines are more than 20 m apart, all but 10 are within 2 km: 1,877 in South Dakota, median 148 m, and 1,284 in Alabama, median 71 m. In Britain 2,084 of 2,107 points that moved more than 100 m are still on the road of the same name.
  For a table joined by that key it is a wrong place all the same.
- Also tried: crosswalk's id with an H3 cell (0% in HPMS), the reference with an H3 cell (93.6% / 2.7% in HPMS: a coarse cell does not catch a shift of 200 m), the line at 1 m (70.7% / 2.5%; lines under a meter become empty and all alike, which
  my own first version had too).

**Do the publishers' own ids hold?** `handback/link_id_measure.py`, crosswalk's public copies of July 2026 against our tables of December:

| Id | July ids | Still there | On another road |
|---|--:|--:|--:|
| Utah `OBJECTID`, our `source_record_id` today | 74,718 | 100% | **99.99%** |
| Utah `UNIQUE_ID` | 73,498 | 98.1% | 0.015% |
| Netherlands `WVK_ID` (Amsterdam) | 55,710 | 99.4% | 0.005% |
| Finland, Digiroad link (Helsinki) | 219,106 | 47%; our table has only links with a limit | 0% |

So real ids are good evidence and stay in the row; a number that merely looks like an id is the danger, and nothing in the file tells the two apart.

## Which sources have what

From the 211 configs with a `source_record_id` and the 219 tables in `out/` (69,158,543 rows):

| Kind | How many | Examples |
|---|---|---|
| Number of the export (`OBJECTID`, `FID`, `gid`, row number, by its name) | 99 configs; with HPMS's `shapeid` 23.4 million rows | HPMS, Utah, most counties |
| Reference on every row (`route_id`, mostly with measures) | 113 tables, 48.4 million rows | HPMS, Digiroad, Dutch WKD, French TMJA |
| No reference on any row | 86 tables | Victoria's speed zones, most city files |
| Unique by the whole array, without numbering | 98.0% of all rows; 175 tables at 99.9% or more | |

The repeats are 1,374,259 rows, and 1,350,090 of them are in two sources. Digiroad's attributes have one row per attribute, so **the kind of attribute has to go into the key there** (the same holds for the Dutch WEGGEG); Victoria's zones differ only
in the record number and in `extra`.

## Alternatives

| | For | Against |
|---|---|---|
| Publisher's number as it is | nothing to do | see above |
| Key of the row alone, no carrying | anybody can recompute it; no edition before needed | a line moved by 2 m ends a key: 10–30% lost. **This is what the first step gives, and carrying mends it later without a break** |
| Publisher's reference where there is one, else a hash | survives well | false survivors, silent |
| A registry like Overture's | knows all keys ever given | a second thing to keep right. The published edition already is our registry; only a key that went and came back needs more |
| 128 bits or UUID | no thought about collisions | twice the size, and looks like a GERS id, which it must not |

## Five sources, worked through

| Source | Row | `row_key` | Next edition |
|---|---|---|---|
| HPMS, South Dakota | route 083, 117.913–118.013, 65 mph; `shapeid` 354784078 | `0000358ebe3a68ed` | `shapeid` 691607487, everything else the same: key stays |
| the same | route 014, 218.765–218.865; line unchanged | `001658cb3d998805` | the route is measured anew, 221.231–221.331, on the same line: key stays. At 063, 136.928–137.028 the reference stays but lies about 850 m further: `ec5f32348cc23802` ends, `11f92a868a675176` begins |
| Slovakia, counts | section 92440, 2,641 vehicles; row 3061 | `000c316019d8cf20` | 1,945 vehicles, row 2030: key stays, "changed". Both directions are `one_way` in our table and only `extra` tells them apart, so the direction code belongs into the key; without it 61% of the old rows keep a key instead of 94% |
| Finland, Digiroad | link `27d2dc62-…:3`, 0–19.599 m, 30 km/h | `000077c263f1c0b8` | `:3` is the link's version. It can stay in: a new version on the same line is carried by its drawing |
| Utah | row 183720, no route, 25 mph | `000028e24a40d8f7` | the number will mean another road; the key hangs on the line. `UNIQUE_ID` would make a good `route_id` |
| Sweden, NVDB (no table yet) | `ELEMENT_ID` 20526:2060544, 0.0–1.0, both ways | after conversion | see below |

**Sweden:** the file from Lastkajen has `START_MEASURE` and `END_MEASURE`, shares of the element from 0 to 1. With `ELEMENT_ID` and direction they are unique on 2,218,258 of 2,218,277 rows. The config instead numbers rows by their geometry, which
changes when a line does. `route_from` and `route_to` should hold these two.

## Changes between editions

Beside each table `row_changes.parquet`: `row_key`, `change`, `how`, value before and now, publisher's number before and now.

| `change` | Meaning | South Dakota's limits |
|---|---|--:|
| `unchanged` | same place, same value | 26,599 |
| `changed` | same place, other value | 433 |
| `moved` | same stretch, drawn or referenced anew; `how` says by which rule | 9,411 |
| `added` / `removed` | new key / ended key | 14,314 / 92,286 |

A split or a merge ends the old key and begins new ones. Which new keys lie on an ended one is not in the prototype; crosswalk needed it (134 of 195 lost ids were splits). Overture does not mark it either.
Overture publishes unchanged features too, as "a complete account of the release"; so should we, as counts at least.

## Later: GERS

**Decided by the owner on 2026-12-23:** `row_key` goes into the next edition, and links to GERS go into bridge tables of their own, never into columns of ours. The names are those of Overture's [bridge files](https://docs.overturemaps.org/gers/bridge-files/), read on that day:

| Column | What it holds for us |
|---|---|
| `id` | the GERS id |
| `record_id` | our `row_key` |
| `dataset` | our source id, as in `sources[1].dataset`. Needed: the same key stands in the tables of HPMS 2024 and 2025, which are one family |
| `provider`, `resource` | who supplies it; which file or table of ours |
| `version` | the version of the source: the day we fetched it, as in `sources[1].version` of our tables |
| `update_time` | the publisher's own day for the record, where there is one |
| `theme`, `type` | `transportation`, `segment` |
| `between` | the part of Overture's segment, 0 to 1 |
| `dataset_between` | the part of our line, 0 to 1. In Overture's own road bridge files it is empty: none of the 8.4 million rows read from 2 of the 96 files of 2026-12-16.0 has it, though one OSM way can lie on several segments. A row of ours is often only a part of a segment, or longer than one, so we fill it |

- For the whole file, in its metadata: Overture's release, our edition, the matcher's version. Our edition is still needed there: a new converter can draw a line of the same `version` anew, and `dataset_between` holds only on the line it was measured on.
- `record_id` means the publisher's number in `sources` of our tables and `row_key` in the bridge. Say so in the bridge's README.
- Overture's own promise is narrower than its name: the same id means the same thing in the real world, "splits and merges produce new identifiers", at most one piece keeps the old one, and the way from old to new "is not yet published"
  ([stability](https://docs.overturemaps.org/gers/stability/)). Its [changelog](https://docs.overturemaps.org/gers/changelog/) has added, removed, data_changed and unchanged. Only ids in the [registry](https://docs.overturemaps.org/gers/registry/) carry a commitment.

## Size and speed

3 million keys, Parquet with zstd, 50,000 rows a group:

| Form | Bytes a row | 300 million rows |
|---|--:|--:|
| **16 hex digits, text** | 9.7 | 2.9 GB |
| the same as UBIGINT | 8.0 | 2.4 GB |
| 32 hex digits | 18.4 | 5.5 GB |
| UUID | 16.0 | 4.8 GB |

On today's 12.3 GB in `out/` it adds about 0.67 GB, 5.5%. Text, because a 64-bit number loses digits in JavaScript, in spreadsheets and in pandas with gaps. At 64 bits 300 million keys expect 0.002 colliding pairs, a billion 0.03; the run stops on
one within a table. Making the keys took 2.6 s for 1.05 million rows, carrying them 4.2 s, with 2 threads.

## What it breaks today

- **Fingerprints** (`rst/release.py`): a new column changes every table, so the next edition would hold all of them again, about 4 GB, once. Adding it to `provenance.ADDED` avoids that, but then unchanged tables stay without a key. I would send them again.
- **Names with a year:** `us_fhwa_hpms_2024` and `_2025` are two sources to us and one to the key. Each config needs a family name; `superseded_by` already knows most of them.
- `source_record_id` stays, for reporting faults to the publisher and for the HPMS joins inside one edition. `release_fields.md` should say that it may change with every edition.
- Converters, `validate.py` and existing tables: nothing. The key belongs in `release build`, where the edition before is at hand.

## The smallest first step

1. In `release build`, call `row_key.mint()` and write the column; stop on a repeated key. Family names in the configs that carry a year.
2. A line `key:` in the configs of Digiroad's attributes, WEGGEG and Slovakia for what is only in `extra`; Sweden's measures.
3. At the edition after that, `row_key.carry()` against the edition before, and `row_changes.parquet`. No key given in step 1 changes by it.

Step 1 is in the release tool behind `ROW_KEYS` in `rst/release.py`, **on** since 2026-12-23; the family name is the id without its year, and Slovakia's direction code is in (`FAMILY`, `ALSO` in `rst/row_key.py`). Turned on after an edition of
`schema_version` 2.0 is out, it sends every table out once more; turned on for that edition, not. The key stands once in a table, not once in an edition: the same stretch in HPMS 2024 and 2025 has one key in both tables, because they are one family.

`rst/row_key.py` has all three functions, with tests in `tests/test_row_key.py`; nothing calls `carry` and `changes`. `python -m rst.row_key old.parquet new.parquet changes.csv` compares two files today. It does not read `road_attributes` yet.

## Not verified

- No source here has three editions, so carrying over several steps is tested only on made-up lines. Small shifts could add up; each step allows 20 m.
- Digiroad's new model of spring 2027 will be the first real test of a publisher changing its links.
- Only Slovakia, France, Britain, Mexico, England and HPMS really changed between editions; 16 of the 23 pairs are HPMS. City and county files, most of our sources, were not measured in two editions, because we hold one of each.
- Row numbers were counted by the name of the field. Some may be kept stable by their publisher.
- Seen on the way: on 35,751 stretches of Missouri that HPMS did not redraw, only 14% have the same limit in 2024 and 2025; in the other nine states 75–100%. One of the two years may be wrong there.

---

## Pass marks, set before anything was measured (2026-12-22, commit c264235)

Two editions of the same source, old and new. For each candidate key:

| Measure | How | Pass |
|---|---|--:|
| Unique | share of the old edition's rows whose key no other row of that edition has | 99.9% |
| Survives | of the old rows whose stretch is still drawn in the new edition, the share whose key is there too and lies on the same road. "Still drawn": a new row with both ends (either way round) within 10 m and a length within 5% | 90% |
| False survivors | of the keys that are in both editions, the share where less than half of the old line lies within 20 m of the new line with that key; for points, more than 100 m apart | at most 0.1% |

False survivors weigh most: a lost key is seen as "removed" and "added", a wrong one is silent. Crosswalk holds the same (docs/ROADMAP.md, 2026-12-07: they prefer ID churn over incorrect matching).
A source passes with a key only if it passes all three. The share of all old rows that keep their key on the same road is reported too, without a mark, because it also holds what the publisher really changed.
