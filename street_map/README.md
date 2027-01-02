# Single roads on the map

Zoom in until single roads show, tap one, and see what agencies say about it and who says so. Online since the edition 2026-12-26.0, for the whole world. The site loads them only with `data-streets` on `#map-box`, which comes with `website/map_files.py --streets`.

    export RST_DATA=<folder of the edition> STREET_MAP=<folder for all of this> COVERAGE_MAP=<folder of the squares>
    uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/shapes.py US-MA         lines of a place: a US state, or a country by its two letters
    uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/pack.py US-MA    its tiles
    uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/every.py        both for all places of the edition, two side by side
    uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/join.py         all places in a few files, and streets.json
    uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/waters.py               rivers and lakes from Overture's public bucket
    uv run --no-project --with pmtiles,duckdb,shapely,pyyaml,numpy,numba,pyarrow python street_map/ground.py                      shore and borders in detail, for the world
    uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/trial.py --phone         prints the address for a phone in the home network

Everything goes to `$STREET_MAP` (default `$COVERAGE_MAP/street-trial`). `STREET_THREADS` (4) and `STREET_MEMORY` (6GB, for DuckDB alone) set what each place may take, `STREET_FREE` the GB that must stay free on the disk. `every.py` goes on where it stopped and removes the text of a place when it is packed; `lines/<place>/sources.json` must stay for `join.py`. **Only the places whose tables changed:** take a copy of the last `places/`, `lines/` and `tiles/`, delete `places/<place>.json` and `.pmtiles` of those that changed, and run `every.py` and `join.py`. The server has the tables, but not `tippecanoe`: there `shapes.py` only, then `pack.py` on the Mac. A rebuild has the same roads and values, but not always in the same order, so the names of the files change.

**The edition 2026-12-25.0** has 111 million rows and 28 million km here. Its 134 places took 58 minutes, joining 3, and the shore with rivers and lakes 75, only when Overture's release changes. That needed 22 GB of disk and at most 13 GB of memory for a place; `every.py` puts places side by side while they fit in 25 GB. The files for the site have 8.1 GB, and the places, which `join.py` needs, 6.6 GB more; Overture's waters, for `ground.py`, 7.8.

| File | |
|---|---|
| `shapes.py` | the lines and points that the edition hands out, by the rules of `rst/release.py`; its head lists what a line says |
| `once.py` | which line is drawn where several agencies have the same road |
| `pack.py` | the tiles of a place; `--weigh` says what they weigh by zoom |
| `lighter.py` | a part of `pack.py`: pieces of a road that say exactly the same become one line; at zoom 11 alone, points less than a pixel beside their line are left out |
| `numbers.csv` | which source a number in the tiles means. New sources go at its end and no number ever changes, so the tiles of a place whose tables did not change can be kept; `join.py` stops if a place has others |
| `every.py` | the two steps above for every place |
| `join.py` | all places as files of at most 290 MB, and `streets.json`: the files, the sources, and the places with data on most of their roads |
| `waters.py` | fetches Overture's rivers and lakes that have an area, once for each release: 29 GB pass through, about 11 minutes; `waters/about.json` says release, address, day and size |
| `ground.py` | ocean, lakes, reservoirs, rivers and borders from zoom 8, as Overture has them; lakes by size and rivers by width (`SEEN`); cut into files like the roads |
| `trial.py` | a copy of the site with these tiles, served here |
| `coverage_map/page/streets.js` | draws them and finds what lies at a tap; `coverage-map.js` loads it from zoom 6.5 on |
| `website/public/roads.js` | the words of the panel |

**From squares to roads.** Main roads come at zoom 8, and by 8.5 the squares behind them have faded to a quarter: until December 2026 that was zoom 10, and below it a city was a block of squares. The tiles have the motorways and the next kind there (`FROM_ZOOM`); the third kind follows at 10. Not every agency says which roads are the main ones, and where two tables have a road the line that is drawn may be the one without a class: the speed limits of the Netherlands, nearly all of Sweden. There the squares would fade with no road to take their place, so `join.py` measures each place's tiles of zoom 9 and lists in `late` of `streets.json`, for each kind shown, the places where the main roads drawn make up less than 1 % of the road length (`FEW`). Their squares stay as they are until zoom 10. Local streets come at 11, and by 11.5 the squares are gone. When the files hold the whole world, squares with data go everywhere. Gray squares, roads without anything of ours, go too in a place with data on at least half of its roads; elsewhere they stay, paler, as no line takes their place. From zoom 12 a tap means a road; below 14 the map first moves in to 14, where the shapes are exact enough.

**Which roads show from afar** (`classes.csv`). The words of the US classes are in `CLASS` in `shapes.py`; `classes.csv` has those of the other agencies: table, field, word, the kind from 1 to 5, and where the agency says so. Kind 1 shows from zoom 7, 2 from 8, 3 from 10. A country without a class for motorways has its highest class as kind 1. A few tables have only road numbers, and there the number decides. Sweden publishes neither, so there the state roads with 2,000 vehicles a day or more come first, then those with 1,000. Nothing else follows from the kind, and the panel does not show it.

**Roads without a class** (`unclassed()` in `shapes.py`). Many agencies do not say whether a road is a main road. One with a road number, one with a traffic count and those of a national or state network come with the main roads, from zoom 10. All others come with the local streets, from 11, and "Main roads only" leaves them out. This only decides when a line shows and how wide it is; the panel does not mention it.

**One line for each road** (`once.py`). Where lines of two tables run beside each other, within 10 m (motorways 20 m) and in the same direction, one is drawn for each kind of value: first one with a real value of that kind, then one with a filled-in value, then the table with more km in that place. A line is cut where the other one ends, but not into pieces under 60 m. Nothing is merged, moved or taken out: a line that is not drawn is in the tiles with the letters for which it is not (`z`), and a tap finds it.

**Share-alike** sources are not on the map (DECISIONS.md, 3): `shapes.py` leaves them out, and `join.py` and `website/build.py` stop if one gets there all the same. The shore, waters and borders are from Overture and OpenStreetMap and lie in files of their own.

**What belongs to a tapped road** (`belong()` in `streets.js`). The nearest line is the road, and so are all within 3 m of it in the same direction. A line farther off, up to 25 m (motorways 40 m), belongs to it only if it has the same road number or name and is for both directions, or if its agency has nothing on this road and no other road lies nearer to that line. Nothing is merged or chosen; proper matching comes later.

**The value on the road** is one agency's where there are several: the map writes what has room. The panel has them all.

**Files.** Each tile is in one file only, and tiles on a border hold the roads of both sides, so the browser has one source and asks one file for each view. The files are cut along the order in which PMTiles numbers tiles, at squares of zoom 7; `streets.json` has the first square of each. None is over 290 MB, the limit of our tables too.

**Waters.** Each zoom has what can be seen there: lakes from a size on and rivers from a width on, not by area, for Overture cuts rivers into short pieces. What touches is joined, so no line crosses a river or the mouth of a harbor. Center lines of rivers were tried in Paris and Denver and left out: at zoom 10 they look like the pale main roads. Bays and straits are left out as names; their water has a shape of its own.

**For a release:** `website/map_files.py --streets $STREET_MAP/tiles`, upload what it names, `build.py`, `map_files.py --check`. It stops if the files hold only a part of the world. `check.py` compares the sources with those that the page names, and `release.py` asks for every file at its address.
