# Source record

Each `sources/<area>.yaml` is a list of records.

| Field | Meaning |
|---|---|
| `id` | lower_snake_case, unique, starts with the country code (`us_`, `no_`, `global_`) |
| `name`, `publisher`, `region` | official title, who publishes it, the area covered |
| `kind` | list of `speed_limit`, `traffic_volume`, `observed_speed`, `road_attribute` (the road itself: lanes, surface, roughness, widths), `restriction` (vehicle height, width, length, weight, truck bans). A source with only `road_attribute` or `restriction` is not listed in the area plans, which have three themes |
| `landing_url`, `data_url` | dataset page, direct download or API (null if none) |
| `format` | shapefile, geoparquet, arcgis_rest, csv, api and so on |
| `license` | `name`, `url`, `redistribute` (`yes`, `share_alike`, `non_commercial`, `no`, `unclear`), `attribution`, `evidence` (short quote or the page it was read on) |
| `origin_of_values` | optional, and empty rather than guessed: who made the numbers, which no licence says. `verdict`: `own` (measured, set or collected by the publisher or for it, or by the authorities whose roads they are), `own with bought parts` (a company's data or map had a part in it), `not stated` (looked for and not found), `bought`. `said`: one to three plain sentences that every release prints beside the table, so no guess and no blame: what the publisher's papers say, and what they do not; `url`: where it stands; `read_on`. `page`: the same for visitors of the website, only where they should know; a release prints it in place of `said`. AUDIT-origin.md has the evidence. A `bought` source needs a `hold` |
| `geometry` | `line`, `point`, `linear_ref` (route + measure only), `none` |
| `fields` | the columns that matter, with units and direction handling |
| `size` | rows and road km, each with how it was obtained |
| `populated_pct` | share of rows, or of km, with a usable value (null if not measured) |
| `updated`, `cadence` | date of the latest data, how often it changes |
| `coverage_notes`, `quality_notes` | road classes covered, known defects, posted versus statutory limits, modelled versus counted |
| `match_notes` | how hard it is to join to Overture segments |
| `checked` | `on` (date) and `how`: `probed` (queried or downloaded), `read` (documentation only) |
| `priority` | `high`, `medium`, `low`, with a reason |
| `superseded_by` | optional: another source has the same roads, as a newer edition or as the original of a copy, so a release leaves this one out. `id` and `why`; if only a part is meant, `areas` and `tables`; `keep`, an SQL condition on the converted table, for rows that are released all the same, with `kept`, the same in words; `keep_rows: true`, for the rows listed in `rst/kept_rows/` because the other source has no value beside them (made by `areas/kept_rows.py`); `columns`, if only these road attributes give way and the row stays for its others. A list of such rules where several sources take its place, each for a part. The form is explained in `rst/editions.py`. The rule rests while the other source is not released itself. The area plan has the source under `skipped` |

The licence block has more fields. They are optional in the catalogue, and required for a source with a file in `pipelines/`:

| `license` field | Meaning |
|---|---|
| `spdx` | [SPDX id](https://spdx.org/licenses/), or `LicenseRef-<name>` when the list has none |
| `dataset_terms_url` | where the publisher states the terms for this dataset, as against `url`, the licence itself |
| `commercial_use`, `derivatives`, `attribution_required`, `share_alike` | `yes`, `no` or `unclear` |
| `attribution` | the exact credit line to print. If the publisher prescribes no wording, `other_conditions` says so |
| `other_conditions`, `third_party` | anything else to comply with; material of others in the data. Null when there is none |
| `read_on`, `how` | the date the terms were read, and where. `how` starts with `first reading only` until somebody has read the terms a second time, independently |
| `also_named` | optional: another license that an official page of the publisher names for the same data: `name`, `url` of the license and `page`. We keep to the stricter one, and ask the publisher which holds. |
| `hold` | optional: why the source must not be published for now, in words, when the licence allows it but something else keeps it back: a question that the owner has to decide first, or one of the [rules below](#which-licenses-count), such as an indemnity. Leave it out when there is nothing in the way |

`python -m rst publish-check <source>` refuses anything but `redistribute: yes` with commercial use and derivatives allowed. It
also refuses a source with a `hold`, and one whose `how` starts with `first reading only`.

## Which sources are worth taking

First of all, a value has to come from a publisher. We make none ourselves: [DECISIONS.md](DECISIONS.md).

Decided by the owner on 2026-12-24, for new sources only. The numbers are a start and may change.

A new source is converted when it passes 1 and 2, or 3, or 4. The license has to pass in any case.

1. It gives at least 1,000 km that we do not have yet, for one attribute (limits, volumes, lanes, surface or width). Km that another source of ours has already, and values filled in by class, do not count.
2. That is at least 1% of the road length of its area: the state or province in Australia, Brazil, Canada, China, India, Mexico, Russia and the United States, elsewhere the country.
3. Or it is the full national data set of a country, however small.
4. Or it has only points: at least 500 places with a count or a limit.

Anything smaller gets a line in the list of side finds (`sources/side_finds.csv`) with its license, and is not converted. Many small sources of the same publisher or of one shape, taken with one configuration, count as one.

On the edition of 2026-12-24, rule 1 alone would have left out 69 of the 264 tables with lines: 0.05% of the km of road attributes, 0.5% of the limits and 2.3% of the volumes. Rule 2 and the 500 places are not tested yet.

## Which licenses count

This is the one place for these rules. The other documents link here. Decided by the owner on 2026-12-23.

1. **A license counts only when it is published where anyone can read it, for that data set.** An email or any other private answer is never the source, not even when it says yes. When an agency answers, we ask it to publish the license on the page of the data, and the record changes on the day we read it there. `dataset_terms_url` is that page, and `evidence` quotes it.
2. **An indemnity without a cap keeps a source out.** That is every text that makes the user cover the agency's costs or claims without a limit ("indemnify", "hold harmless", "defend"), also when the license beside it is open. In the notes on the agency: "asks users for an indemnity without a cap; ask for a standard license". A clause that covers only the user's own breach of the terms is not this case, and neither is a waiver, where the user only makes no claims against the agency. Quote the words, so that others can judge.
3. **"CC BY" without a version is on hold until the publisher adds the version.** The version has to stand on the page or behind a link in the publisher's own record; a link to `/licenses/by/4.0` there counts as the version. A version that only another portal shows, or that we suppose, does not. Never write 4.0 for such a source.
4. **Official orders are a case of their own.** Where the country's law leaves official documents out of copyright, values printed in orders and decrees may be used without a license; the record names the order, its date and the article of the law. In Vietnam a letter of an agency (công văn) with a road table counts too, marked as a letter (`order_kind`), because Article 15(2) of its Law on Intellectual Property names "administrative documents" (văn bản hành chính); the owner decided this on 2026-12-24, for Vietnam only. Statistics, databases, yearbooks and plain notices are not such documents and need a license.
5. **No draft letters.** What is missing, what stands in the way and what we would ask is kept as notes, one entry for each agency, in `areas/agencies.yaml` ([AGENCIES.md](AGENCIES.md)). There is one template, [handback/request-template.md](handback/request-template.md).

A source that rule 2 or 3 keeps out gets a `hold` with the quoted words. It stays in the catalog, and its agency gets an entry in the notes.

## Status in an area plan

Each source in `areas/*.yaml` has a `status`, and `check.py` compares it with the licence:

| `status` | Meaning |
|---|---|
| `ready` | can be converted and published: `redistribute: yes`, read twice, no `hold` |
| `share_alike` | open, but the licence is share-alike, so the data is not republished ([DECISIONS.md](DECISIONS.md), 3): `redistribute: share_alike`, no `hold`. The record stays in the catalogue, `datasets.json` of the public repo may name it (`website/registry.py`), and its publisher can be asked for a second licence ([AGENCIES.md](AGENCIES.md)). It does not count in the coverage table |
| `check_licence` | the terms are unclear, or have had a first reading only |
| `blocked` | cannot be used now; `blocked_by` says what is in the way, such as a login, a `hold`, or terms that forbid it |
| `none` | nothing found; the theme has no `primary` |

Write `null` for anything not established. Never estimate a number without saying so in the notes.
