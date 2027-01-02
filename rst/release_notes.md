# What is new in release {{edition}}

For people who already use Road Commons, release {{before}} or older. Older releases do not change. Each stays online for at least 30 days, the last one of a month for a year.
{{?new_names}}
## Some names changed

What we called an edition is now a release, the word that Overture Maps uses. A query that has one of these names needs the new one:

| Where | Until now | Now |
|---|---|---|
| the index, `SOURCES.csv`, `latest.json` | `edition` | `release` |
| the index and the lists | `id` | `dataset`, as in the column `sources` |
| the index and the lists | `theme` | `type`, as in the folders of the combined files |
| volumes | `aadt_single_unit`, `aadt_combination` | `aadt_single_unit_trucks`, `aadt_combination_trucks` |
| `quality_flags` | `lanes_…`, such as `lanes_one_value` | `lane_count_…`, such as `lane_count_one_value` |

`road_surface` now has the word of the publisher as `surface` does, such as `asphalt`, and no longer only the fewer words of Overture's list. `FIELDS.md` says which word of Overture's stands for each.

`share_alike` and `group` are gone from the index and from `SOURCES.csv`: they said the same for every table. Every table was written anew for this, so `changes.csv` says `changed` for all of them. The addresses are built as before.
{{/new_names}}{{?complete}}
## Every release has all its tables

Until now the index of a release pointed to older ones for tables that had not changed. From now on each release has every table in its own folder. Those that did not change are the same files, byte for byte, with the same `sha256`; `last_changed_in`, new in `index.csv` and `SOURCES.csv`, names the release in which a table last changed. `release` in the index is now always this release.
{{/complete}}{{?new_form}}
## Column names changed: old queries need an edit

The tables now have the columns of [Overture Maps' road segments](https://docs.overturemaps.org/schema/reference/transportation/segment/) wherever they say the same as the publisher (`schema_version` 2.0). So a query that works
on Overture's roads needs few changes here. Rows were not matched to Overture's map. A query that names one of these columns stops with an error:

| Until now | Now |
|---|---|
| `source_id`, `source_record_id` | `sources[1].dataset`, `sources[1].record_id` |
| `area` | `region`, or `country` where that is empty: `coalesce(region, country)` |
| `road_name` | `names.primary` |
| `road_ref` | `routes`, a list: `routes[1].ref` |
| `license`, `retrieved_on` | `sources[1].license`, `sources[1].version` (text: add `::DATE`) |
| `flags` | `quality_flags` |
| `speed_limit_kmh` | gone: `speed_limit * 1.609344` where `speed_limit_unit` is `mph` |

All others, such as `speed_limit`, `speed_limit_unit`, `basis`, `direction`, `aadt`, `year`, `extra` and `geometry`, are as they were. **To keep an old query,** put this in place of the file; it gives the old names back:

```sql
SELECT sources[1].dataset AS source_id, sources[1].record_id AS source_record_id, coalesce(region, country) AS area, names.primary AS road_name,
  array_to_string(list_transform(routes, lambda r: r.ref), ';') AS road_ref, sources[1].license AS license, sources[1].version::DATE AS retrieved_on, quality_flags AS flags, *
FROM read_parquet('<address of the table>');
```

New is `speed_limits`, the limit as a rule in Overture's form, with direction, hours and vehicles. It has only limits that were set for the road as far as anybody knows. General rules, estimates and values that were probably filled in are not
in it, and `not_in_overture_form` says why; `speed_limit` has the number in every case. Every table was written anew for this, so do not read old and new files in one query. `latest/` has only new ones.
{{/new_form}}{{?new_columns}}{{?traffic}}
## Volumes: two new columns, and marks on estimates

- **`heavy_share_pct`** is the share of heavy vehicles in percent. Publishers call it by many names, or give a number of trucks instead; these names stay in `extra`. **They do not mean the same vehicles**, so do not compare two publishers before you have read `heavy_vehicles` in `SOURCES.csv`: it has the publisher's own definition, or says that there is none.
  The cell is empty where the share cannot be right: below 0 or above 100%, without a volume, from another year than the volume, or 0 on a road with 1,000 or more vehicles a day. Three flags say when it is an estimate, may be one, or was probably filled in.
- **`count_year`** is the year in which the vehicles were counted. `year` stays the year the volume is for. In HPMS it is always empty, because the file does not say when a road was counted.
- An estimated volume now says what is behind it: `estimate_from_count`, `estimate_without_count` or `estimate_unexplained`.
{{?au_vic_historical_aadt}}- In Victoria, Australia, `direction` now says `forward` or `backward`, along or against the line, where the publisher's compass word fits the line. Until now it only said `one_way`. The same holds for Victoria's limits.
{{/au_vic_historical_aadt}}{{/traffic}}{{/new_columns}}{{?road_attributes}}{{?new_theme}}
## Road attributes

`road_attributes.parquet` is a new kind of table: lanes, surface, roughness, widths, shoulders and medians, for {{attribute_sources}} sources. Values that look filled in carry a flag;
in some countries that is most of the lanes, and `FIELDS.md` has a table of them. An empty cell means "not known": `attributes.csv` has the share of road with a value, by place and column. `lane_count` is empty where the number is probably wrong or counts both sides of a divided road on each side; the publisher's number stays in `lane_count_original`.
{{?se_nvdb_slitlager}}
Sweden's tables of limits and surface come in one file for each county (län). The county is ours, by a coarse outline: near a border a road can stand in the neighbor's file.
{{/se_nvdb_slitlager}}{{/new_theme}}{{/road_attributes}}{{?row_key}}
## A key for each row

`row_key` is new in every table: 16 characters that name one stretch of road at one publisher, for one direction and condition. From the next release on a row keeps its key as long as its stretch is there, even if the publisher numbers its rows anew, and a key never moves to another stretch.
A new limit or a new count does not change the key. Use it, not the publisher's `record_id`, to keep notes or matches of your own. A key stands once in a table; the same stretch in HPMS 2024 and 2025 has one key in both.
{{/row_key}}{{?bbox}}
## Every table has a new column: `bbox`

It is the last column of every table with lines or points: the box around the line, `xmin`, `ymin`, `xmax`, `ymax` in degrees, by the same names as in Overture's files. The files now are GeoParquet 1.1, which tells programs about it. So DuckDB, and programs that use GDAL such as QGIS, can skip the parts of a file that are far from your place, also over the network.
The third query in `README.md` shows how.

For this every such table was written anew, so it has a new address. **That does not mean that its data changed:** `changes.csv` says `same_rows` where the column is all that is new, and `changed` where rows or notes are others than before. Older queries work as they are. Do not read old and new files together without `union_by_name`.
{{/bbox}}
## No warranty

{{no_warranty}} The README says the same, and each table carries it.
Where a publisher has words of its own on warranty or liability, `publisher_on_warranty` in `metadata.json` and `SOURCES.csv` leads to them.
{{?from_before_1225}}
## No OpenStreetMap data, as far as we can tell

We compared the lines of every table with OpenStreetMap's roads. Tables and rows whose lines seem to come from there are not in this release. Some lines are the same in both, because OpenStreetMap has them from the publisher, or both have them from a third file; those stay.
The test does not see lines that were drawn anew after copying, and it says nothing about points and tables without lines.

## Km: some roads count no longer

Roads not built yet and ferry lines are still in the tables, but no longer in our totals of km. The index has them in `km_left_out`, together with the other side of divided roads.{{?nl_rws_weggeg_attributes}} In the Dutch `nl_rws_weggeg_attributes`,
the second row of a road for its other direction is not in `km` either.{{/nl_rws_weggeg_attributes}}
{{/from_before_1225}}{{?alike}}
## No share-alike data any more

A share-alike license asks you to publish what you build from the data under the same license. From this release on, Road Commons does not republish such data, so that one answer holds for every table: use it, and give credit where the license asks for it. These sources left:

{{alike}}

The older releases still have them, under their own licenses, and do not change. A source can come back if its publisher also offers the data under a license without share-alike, such as CC BY 4.0 or CC0.
{{/alike}}{{?license_facts}}
## Licenses: a new column

`osm_import` in the index and in `SOURCES.csv` says whether a license lets the data into OpenStreetMap. What we add to the data is now under CC0. "Licenses" in `README.md` explains it, and has a query for the credit lines to print.
{{/license_facts}}{{?corrections}}
## Corrections

{{corrections}}
{{/corrections}}{{?withdrawn}}
## Withdrawn: please delete your copies
{{withdrawn}}
{{/withdrawn}}
{{?credits}}## Credits that need more than a name

{{?at}}- **Austria:** in "Datenquelle: gip.gv.at", `gip.gv.at` has to be a link to <https://www.gip.gv.at/>. This holds for the older releases too.
{{/at}}{{?fi_digiroad_attributes}}- **Finland, Digiroad:** Fintraffic asks you to keep its notice, to link to the original and to the license, and to say what you changed.
{{/fi_digiroad_attributes}}
{{/credits}}## New sources and tables

{{new}}
{{?new_signs}}
`fr_signalisation_vma` is another kind of table than the rest: the places of road signs in France that a program read from pictures. The rows have no length, and only those with `B14` as `sign` in `extra` carry a limit.
{{/new_signs}}
{{changed}}{{?gone}}

No longer here{{?alike}}, apart from the share-alike sources above{{/alike}}. Their files stay in the older releases as long as these are online, unless they are withdrawn above:
{{gone}}{{/gone}}

`changes.csv` has every table with `new`, `changed`, `same_rows` (only written anew), `unchanged` or `gone`, and for those that are gone the reason. `README.md` and `FIELDS.md` explain the rest.
