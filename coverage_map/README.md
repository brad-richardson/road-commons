# Coverage map

A zoomable world map: for each square, the share of Overture's road km beside which we hold a real value. It is a plain test of place and direction, not a match of road to road.

Run in this order. Everything goes to `$COVERAGE_MAP` (default `/Volumes/external-disk/road-commons-coverage`).

| Step | What it does | World, 2026-12-22 |
|---|---|---|
| `strokes.py` | our lines from the sources on the public list, one bit per attribute (`attributes.py` has the rules) | 6 minutes, 116 million pieces, 11 GB of memory at the peak |
| `points.py world` | a point for every 50 m of Overture road, read from its public bucket | 22 minutes, 1.1 billion points, 6.2 GB |
| `borders.py` | for the squares on a border, the places that have a road in them, so that the map can fade what is outside a picked place | 10 seconds |
| `match.py world` | is one of our lines beside the point: within 25 m (40 m for motorways and trunk roads) and 30 degrees | 2 minutes |
| `pyramid.py world` | squares of zoom 7 to 14, outlines, totals by place | 2 minutes, 62 MB, 6 GB of memory |
| `assemble.py` | puts the module, MapLibre and the data in one folder | |
| `check.py`, `pictures.py`, `compare.py`, `roads.py` | random points to judge by eye, pictures of an area, comparison with COVERAGE.md, single roads of one area as a trial | |

`strokes.py` and `osm_figures.py` need `public_ids.json`, and `compare.py` needs `public_records.json`: `uv run python website/map_files.py --sources` writes both, every source on the page (`website/snapshot.py` has the rule) but those that `areas/` marks as blocked. What the edition does not hand out is not on the page and not drawn (DECISIONS.md, 6). Rows under `leave_out` in `rst/release_known.yaml` are not drawn, and values that a release leaves empty as doubtful are not drawn as real ones. `website/check.py` stops if a place has a share on the page and nothing on the map.
New data or a new attribute: run all but `points.py` and `borders.py` again. A new Overture release: change `RELEASE` in `points.py` and `pyramid.py`, and run all of it.

**For a new edition,** once the tables in `out/` are final and `website/snapshot.py` has run. The points, borders and outlines of the Overture release stay. Peak 15 GB of memory, one step at a time; everything replaces files of the same size, about 100 MB are new.
`bash coverage_map/again.sh` does steps 1 to 7 in one go; its head says how to correct the map of the live edition.

| | Command (packages: head of each file) | Time |
|--:|---|---|
| 1 | `website/map_files.py --sources` | seconds |
| 2 | `strokes.py` | 3 to 6 min |
| 3 | `match.py world` | 2 min |
| 4 | `pyramid.py world` | 2 min |
| 5 | `assemble.py` | seconds |
| 6 | `outlines.py squares`: the outlines as they were made last (`tmp/outlines-overture.pmtiles`; if it is gone, `outlines.py tiles`, 20 min). `sea.parquet` and `wet.parquet` stay: they follow the roads of the Overture release, not our data | not timed |
| 7 | `osm_figures.py strokes`, `osm_figures.py match`, `website/osm_comparison.py`: the figures beside OpenStreetMap | 5 min |
| 8 | `website/edition.py <folder> --same-snapshot --tiles coverage-<hash>.pmtiles` | a minute |

## The map file

`coverage.pmtiles` holds outlines, colors and numbers as separate tiles, each at zooms of its own; the head of `pyramid.py` has the format. A view loads only the outlines and the colors.
A tile of colors has 512 by 512 squares with the color of every attribute, so a square is 1 to 2 pixels wide, and a switch to another attribute loads nothing.
**Any data** (letter `u`) is a value of any attribute at a point, so a road with several counts once. It is the OR of the real bits of `attributes.py`, and `match.py` works it out at each point, because sums by attribute cannot be put together again. Truck volumes and road width count too: a truck count is a count of traffic, and any data must never be less than one of the things in the same menu.
Where no attribute has a real value and at least one has a filled-in one, it is filled in. The five attributes of the menu and the two bits of `outlines.py` fill the 32 bits of a square, so any data has one more byte for each square, after the words of its tile, and its numbers come after those of the others. A module from before reads such a file as ever, and this module reads a file from before: its `coverage.json` does not name `u` under `shown`, so nothing offers it.
The numbers of a square come when it is picked, a few KB each time. When a country or state is picked, one more tile for each tile of colors says to which places its squares belong, and those without a road in the picked place are faded. A square on a border can belong to several.
**What counts as real** follows the ledgers `areas/coverage.csv` and `areas/attributes.csv`, by source, area and kind (`attributes.py`), so a correction there changes the next map and there is no second list:

- A source that a ledger has in an area only as `default`, `modelled` or `class` is drawn there as filled in. A width that is only a class is too.
- Where a ledger has both real and other km of a source, the flags of the rows tell them apart. For limits that is `kind()` in `map/lines.py`, which the comparison with OpenStreetMap uses as well. `may_be_general_limit` never counts for HPMS 2022; for 2025 and 2024 it is up to `LIVE` in `rst/general_limits.py`. Where only the note of the ledger says which rows count, `NOT_COUNTED` has them as SQL.
- Lanes, surface and width are drawn only from the table that `areas/attributes.csv` was measured on. Many sources have the same values a second time in `extra` of the limits or volumes, without the flags. Farm tracks and paths say nothing about the road beside them and are left out.
- Limits and volumes of a source that is not in the ledger yet are drawn by their flags alone.
A picked square is 4 to 8 pixels wide, so up to zoom 6 it is larger than the squares that are drawn; its width is part of the answer.
**Nearly empty country is drawn faint from afar.** The colors tell the share only, so one highway through Alaska would be as dark as a city. `outlines.py squares` puts into the last two bits of the second array how little road there is around a square: km of road for each km2 of land, in it and the eight squares of zoom 10 around it, under 0.2, 0.1 or 0.05. Land and not area, so that small islands stay. `PALE_SQUARES` in `coverage-map.js` is the switch: "off", "soft" (35% of the color) or "strong" (12%). `LITTLE` and `FAINT_UNTIL` say from which step on squares fade, and that they have their full color from zoom 6.5 on. A picked place keeps its colors. A file without these bits is drawn as before, and a module from before does not see them.
Otherwise the module and the file belong together: a module from before 2026-12-23 cannot read this file, and this module refuses an older one.

## In the site

`page/coverage-map.js` is a module with the interface of the stand-in `RC.drawMap`; its head lists every call. `page/test.html` uses all of them. The site has to set `--k0` (roads, but nothing of ours): `--track` is the fallback, and it is too bright in dark mode of design B.

Text that belongs beside the map:

> We take a point every 50 meters along each road in Overture Maps and check whether a road in our data runs the same way within 25 meters, or 40 meters for motorways and trunk roads. Roads are not matched one by one, so a street next to a covered road can sometimes count by mistake.
>
> All roads are motorways down to residential streets, without driveways, parking lots and tracks. Main roads are motorways down to tertiary roads. Divided roads count once for each side.
>
> Some places look emptier than they are, because the data there has no exact lines. Sources with only points or tables, such as Japan's traffic counts, are missing. Traffic counts for much of Africa, New Zealand and the United Kingdom are drawn coarsely or as straight lines, so many of them miss their road.
>
> Roads: © OpenStreetMap contributors, Overture Maps Foundation. Outlines: Natural Earth.

## Outlines from Overture

`outlines.py` makes `page/coverage-<part of its hash>.pmtiles`: the same squares, but with borders from Overture's divisions and the coast from the ocean and large lakes of its base theme. `website/map_files.py <name of the file>` brings it to the site. It is not online yet.

- The sea lies above the squares, so a square ends at the coast. Its figures stay those of the whole square, and which place a square belongs to is still decided by `pyramid.py`.
- Up to zoom 9, squares with a value of ours lie above the sea, or small islands would lose their color: at zoom 8 the Florida Keys still fall apart into spots. From zoom 9 only bridges, causeways and narrow islands do: squares with most of their road in the water, or with at most a quarter land in them and around them and no neighbor that is mostly land. Where single roads are drawn these go between zoom 10 and 10.5, as the roads themselves lie above the sea. Without the last rule the tip of a headland, like the one north of Bondi Beach in Sydney, stood out into the sea as a square.
- The coast of the land shapes in divisions is coarser than the coast of the base theme, and the two do not fit. So it takes the shapes that reach into the sea (`is_territorial`) and cuts them at the ocean. These fit without gaps.
- Lines that Overture marks as disputed are dashed. Disputed areas with a code of their own belong to no country and cannot be picked. The French overseas territories and a few others are picked with their country until the figures by place follow Overture too.
- Towns stay those of Natural Earth, because Overture's prominence ranks many small towns before large cities.
- The outlines come from OpenStreetMap, so they are under the ODbL, with parts from Esri Community Maps (CC BY 4.0). geoBoundaries is in the release too, but only in regions of Cyprus, which are not drawn. `website/credits.html` names them.
- `website/shapes.py overture` does the same for the small maps and writes `shapes-overture.json`.

## Trial, switched off: our speed limits beside those of OpenStreetMap

It answers where our data adds to OpenStreetMap. Traffic volumes are not in OpenStreetMap, so there is nothing to compare for them. None of this enters our totals, sources or downloads, and it lies in its own folder, `$COVERAGE_MAP/overture_compare`.

| Step | What it does | World, 2026-12-22 |
|---|---|---|
| `overture_limits.py world` | the limits in Overture at the points of `points.py`, in the same order; it stops if a point differs | 23 minutes, 3 GB of memory |
| `overture_compare.py strokes` | our lines with a limit once more, with the value and the direction | 1 minute, 5 GB of memory |
| `overture_compare.py match tables` | both, only ours, only theirs, neither, and whether the two values are equal | 3 to 4 minutes, 4.5 GB of memory |

- A limit in Overture counts at a point if its `between` range holds the point. Limits for some vehicles or times are left out. A limit for one direction counts, and so does a variable limit without a number.
- Where Overture has a different limit for each direction, ours is compared with the one for the same direction, if our line says for which direction it holds. If it does not, the point is counted under `directions_differ_km` and left out of the agreement. Of two lines of ours that lie equally near, such as one for each direction, the one with the higher limit is taken.
- Miles per hour are rounded to whole km/h on both sides.
- To see it: put `overture.json` and `overture.pmtiles` beside the page and pass `compare: "overture.json"` to the module, or open `test.html?compare`. Without the option the module asks for neither file.
- The files hold numbers derived from OpenStreetMap, so they are under the ODbL. The page has to name the OpenStreetMap contributors and Overture, and must not offer them as our data.
- Overture takes a release away after 60 days at most ([release calendar](https://docs.overturemaps.org/release-calendar/)). Link to its page [Getting data](https://docs.overturemaps.org/getting-data/), never to the address of a release. A program can read the newest release from the field `latest` of <https://stac.overturemaps.org/catalog.json>.

### Figures for the site

`osm_figures.py strokes`, then `match`, then `website/osm_comparison.py` make `website/osm_comparison.json`: km with a limit in both, only from an agency, only in OpenStreetMap, in neither, and how often the two agree. The file explains its own fields, rule and weak spots. It needs `points.py` and `overture_limits.py world` first. The steps take 2 minutes (5.2 GB of memory), 2 minutes (3 processes) and half a minute.

The figures are made from ODbL data. They stay in that file, with its credit, out of our totals, sources and downloads.
