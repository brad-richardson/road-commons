# The map on the front page

Nothing about the map is loaded before the text and the signs are on the screen, and nothing at all while another view is open (`painted` in `page.js`). Its place has its full height from the start (`#map-box` in `style.css`), so nothing moves when it comes. Then `page.js` tries `public/roads.js`, the map by road. If that throws (no WebGL, tiles not there, page opened from the disk),
`public/map.js` draws outlines with one shade for each country and US state, and the line below says that this is a simple map. If that fails too, a line in its place leads to the regions. The page of a place always uses `map.js` for its small map.

| File | What it is |
|---|---|
| `public/coverage/` | a copy, made by `map_files.py`: the module of `coverage_map/page/`, MapLibre, pmtiles.js, and `coverage.json`: names and boxes of places, under `km` the map's km by place, from which the site has its figures, and under `by` the sources that have trucks, lanes or surface, with their places |
| `map_files.json` | **the one setting for the tiles**: their name, size and hash, written by `map_files.py`. `build.py` puts the address, `base` of `rst/hosting.yaml` + `/map/` + the name, into the page (`data-tiles`) |
| `map_files.json`, `streets` | only when single roads are part of the map: the name of their list and the files beside it, by `map_files.py --streets`. `build.py` then puts the list's address into the page (`data-streets`), and `public/coverage/streets.js` is there too |
| `public/roads.js` | fits the module to the page: colors, buttons, credit line, touch |
| `public/map.js`, `public/outlines.js` | the outlines |

## New map

    uv run python website/map_files.py <name>   after coverage_map/assemble.py or outlines.py; name: the .pmtiles in $COVERAGE_MAP/page; prints which file to upload, and to which address
    uv run python website/map_files.py --figures <folder>   only coverage.json, from a folder with coverage.json, strokes.json and the tiles that are online; it stops if the tiles are others
    uv run python website/map_files.py --streets <folder>   single roads: the files of street_map/; --no-streets takes them out again
    uv run python website/map_files.py --check   after the upload: is the whole file there, in parts and for this site
    uv run python website/build.py
    uv run python website/serve.py           the site at http://127.0.0.1:8770/, with the tiles from the disk; --remote takes the uploaded ones

The server of the tiles must answer range requests and allow other sites (CORS). A new file gets a new name, so it can be cached for good. Release the site after the upload; until then visitors get the outlines. If the start of the file comes back empty or broken, `roads.js` asks once more and then takes the outlines too.

## What the page passes in, and what it expects back

`mount(box, options)` gives an object, or a promise of one.

| Option | |
|---|---|
| `show`, `roads` | the layer (`l` limits, `v` volumes, `t` trucks, `n` lanes, `s` surface, `u` any data) and the roads (`a` all, `m` main) at the start |
| `open` | the layers with what they show, in words: `{l: "speed limits from agencies", …}` |
| `tiles` | address of the tiles |
| `places`, `attributes`, `any(code)` | the site's figures; only the outlines use them |
| `pick({code})`, `pick(null)` | a place was chosen, or the world. The page then calls `select` |
| `square({wide, numbers, place})`, `square(null)` | a square was chosen, with its km as in `coverage-map.js`, or a spot without roads |
| `none` | codes and names of areas without a page, such as Åland: they can be picked, and have no share |
| `small` | only the outlines: no buttons, for the page of a place |

| Back | |
|---|---|
| `show(letter)`, `select(code or "")` | both maps |
| `pin([latitude, longitude])`, `pin("")` | only the map by road: the mark of a place that was searched for |
| `roads("a" or "m")`, `detailed: true`, `facts` | only the map by road. `facts` is `coverage.json`, for the figures and sources beside the map. Without `detailed`, the page hides the layers and choices that the outlines do not have |

Colors come from `style.css`: `--sea --land` (no roads) `--edge --coast --k0` (roads, but nothing yet) `--k1` to `--k5 --mark`. `--k1` to `--k5` follow from `--ring`.

## Single roads

With `data-streets` on `#map-box`, the address of a `streets.json`, the map goes on to single roads and `page.js` puts the panel of a tapped one beside it. `street_map/README.md` has the rest. Without it none of these options is set and nothing more is loaded.

| Option | |
|---|---|
| `streets`, `view` | that address; where to begin, `[zoom, latitude, longitude]` |
| `road(html, [latitude, longitude])` | a road was tapped: the panel, or "" where there is none of ours |
| `moved("zoom/latitude/longitude", close)`, `near(true)` | the view for the address (`#map=…&road=…`), close: from zoom 9. From farther away the page keeps it only with a place that was searched for; whether single roads are what is seen |

Without `streets` a searched place is shown at zoom 9 at most, since closer up squares alone show little, and the address keeps that view.

Back: `tap([latitude, longitude])`, `untap()`, `panel()`, `look(view, glide)`; with `glide` the map flies there, for a place from the search, and without it or with reduced motion it jumps. In the address `map` and `road` stand for these two; opening a panel is a step for Back, moving is not.

## One count

Every share and length of a region is the map's: the roads of Overture that have a line of ours beside them, out of all of them. `one_count()` in `figures.py` takes them from `km` in `coverage.json`, so a new map changes the figures and nothing else has to be done. What does not count (general limits, filled in, modeled) comes from there too, by the rules of `areas/`: `coverage_map/README.md`, "What counts as real". Until December 2026 the text had the lengths of the agencies' files, which also hold tracks and driveways, and the map said something else.

**The exception** is `own_length.yaml`: sources that the map cannot match, with the reason that the page gives. A region keeps the length of the files for a kind of data, up to all its roads, if more than half of that length comes from such sources (`GOOD_PART`) and the map finds less than 90% of it (`FOUND`). Half, because then the map misses more than it finds; no region is near it. The list shrinks when lines are matched to roads properly. A candidate for it shows as a note of `check.py`: "the map finds less than half of the length in the files".

**A kind of data that no source has in a region** stays empty, also where the map has some km of it, since a square on a border has the roads of both sides. More than 1% of the roads and 300 km is a fault for `check.py`. Small neighbors whose roads are in a listed file are in `ALSO_IN`, such as Liechtenstein in Switzerland's.

**Lengths by source**, on the Sources page and under a region, stay those of the agency's file, and the list says so.

`check.py` works all of this out a second time and stops if a figure on the page is not the map's and its place is not on the list, if the US states do not add up to the country, and if the limits differ from those in the comparison with OpenStreetMap, which counts at the same points.

## Any data

The first choice above the map and above the regions and what the page starts with (`START` in `figures.py`), letter `u`. An address without `show` means it; until December 2026 that was speed limits. The map counts a road with several kinds of data once (`coverage_map/README.md`), and truck volumes count too. Where a kind of data has the length of the file, any data is the larger of the two, never their sum.
The front page needs tiles whose `coverage.json` has `u` in `shown`; `build.py` stops without them.

## Another attribute

- With figures by place: a line in `ATTRIBUTES` in `figures.py`, and its km there. With any data, six fit in the switch on a phone, in two rows of three; a seventh needs another look at `.switch` in `style.css`. The switches, signs, bars, columns and filters follow from it. For the address and the wording, see `WORD` and `say` in `page.js`; `check.py` needs its own count.
- Only on the map: a line in `ON_THE_MAP` in `figures.py` (the letter as in `coverage_map/attributes.py`), and a word in `WORD`. The front page leaves it out, with its figures, while the tiles draw it from a source that is not on the public list; `map_files.py` says so.
