# website

Makes the public site of Road Commons: the main page (what is covered, which sources, under which licence) and `license-request.html`, which the letters to agencies link to and which stands in the navigation as "For agencies". The files go to a repo of
their own, `road-commons`, which shares no history with this one. **Nothing else from here is meant for the public.**
`public/` is plain HTML, CSS and a little script. All content is in the HTML and is there without scripts. It loads nothing from other sites but the tiles of the map, Cloudflare's page counter and, while somebody searches, names of places; the tiles only after the text and the signs of the front page are on the screen ([map.md](map.md)).
**The front page** has five parts and no fold: headline with the sign of the world, a row of signs, the map, the comparison with OpenStreetMap for the world, the foot. One choice of attribute drives all signs and the map. Truck volumes and "Main roads only" are only on the map: the signs keep the last kind they can show, and a line beside the big one says so. The row is `ROW` in `figures.py`, chosen by hand to show the range, with fewer signs on phones (`ROW_NARROW`); `check.py` wants a full ring, some partly filled, a yellow one, a plate and blank ones in it, for any data and for speed limits.
**Folds** hide lists, never explanations (DECISIONS.md, 2); `check.py` knows the few that there are. An explanation is one short sentence where it is needed, or stands in `how-we-count.html` or a guide, or goes.
**The pages are short, the guides are long.** the owner in December 2026: the site is there to advertise the project. `use.html`, `license-request.html`, `how-we-count.html` and `about.html` have a limit of words each (200, 230, 150 and 300, in `check.py`). What they said until then stands in full in three guides, `repo/guides/REUSE.template.md`, `FOR-AGENCIES.template.md` and `HOW-WE-COUNT.template.md`: `build.py` writes the `.md` beside them with today's figures, `release.py` copies those into `guides/` of the public repo, and each page has one link to its guide there. `check.py` holds the facts and conditions where they stand, mostly in the guides. A new explanation goes into a guide first.
Under "Regions", regions with 1% or more of their road length (`OPEN_FROM` in `build.py` and `page.js`) stand open, and the others are behind one closed fold for each continent, for the attribute that is chosen. The US states have one fold with all of them. In the order "Most missing first" nothing is folded, since that list is about what is missing.
The regions have two orders, by continent and by the length of road without agency data (`#regions&order=missing`). The second replaced a view of its own in December 2026; its addresses `#gaps` and `#states` still lead there. Until then the regions were the front page and `#map` was a view of its own; `#map` with its `&at=`, `&show=` and `&roads=` now leads to the map on the front page.

    uv run python website/serve.py      http://127.0.0.1:8770/, as visitors get it
    open website/public/index.html      also works, but with the simple map

The color of the rings, bars and maps is one variable, `--ring` in `public/style.css`. After changing it: `build.py`, then `preview.py`.

| File | What it does |
|---|---|
| `snapshot.py` | needs the data disk, takes a few minutes; stops and writes nothing if a listed source is gone or has shrunk, or if the US states do not add up (`--accept <id>` if it is meant to be so): runs publish-check on every pipeline and writes `snapshot.json` (passes or not, kind of reason, km, kind of values, day of the download, HPMS by state) and beside it `coverage.csv` and `attributes.csv`, those of `areas/` of that moment |
| `osm_comparison.py` | after `coverage_map/osm_figures.py`: writes `osm_comparison.json`, our speed limits beside those of OpenStreetMap by country and state (made from ODbL data, needs its credit) |
| `build.py`, `figures.py` | catalogue, `areas/` and `snapshot.json` to `public/index.html`, `public/use.html`, `public/how-we-count.html`, `public/license-request.html`, `public/about.html`, `public/credits.html` and `public/404.html` (for addresses that lead nowhere), with the text of the files of the same name here and of `page.html`. `WHO` is the line at the foot on what the project is |
| `cities.py`, `cities.json` | capitals and large cities from Overture's divisions, with which the search leads to a state or country while the geocoder can't be asked; only if the list should change |
| `check.py` | works the numbers out a second time, compares them with `COVERAGE.md` and the catalogue, looks for private text and British spelling; exit code 1 if something is wrong |
| `release.py` | build, check, then copies the files on its list, and no others, into `~/dev/road-commons`; stops if a check fails, the snapshot is old, the tiles of the map do not answer or our tables were not yet asked for at today's address. `--dry-run` does all but the copying. Searches that folder and its whole history for private text. Commits and pushes nothing |
| `preview.py` | draws `public/preview.png`, which chats and social sites show for a link, and `public/favicon.png`, with Chrome: the sign and the row of the front page. It writes down in `preview.json` what the picture shows; `check.py` compares that with the page and asks for a new run when they differ. `edition.py` runs it |
| `private_text.py` | what must not become public, used by `check.py` and `release.py` |
| `links.py` | asks every address on the two pages once, politely, and prints those that did not answer. With `--downloads` it tests the publishers' own files and services and keeps the result in `downloads.json`; only those that answered are shown |
| `our_files.py` | the switch for the downloads of our own tables, off as long as `our_files.json` is missing. After an upload: `uv run python website/our_files.py --show`, which asks for every file first, also for the `metadata.json` of each source, where its known problems are; `--hide` turns them off |
| `programs.py` | downloads with the programs that people use, under their own names: Python, requests, pandas, DuckDB, curl, GDAL. After every upload |
| `addresses.py` | asks the new and the old addresses, one of every kind: files, tiles, a query in DuckDB, the site and its forwards |
| `roadcommons.org.zone` | the DNS records of the site, to import at Cloudflare |
| `regions.csv` | names of regions for the links to our tables and for `state_name` in the index of a release: ISO 3166-2 (from pycountry 26.2.16; Åland shortened), Norway from Kartverket, because ISO there still had the counties of before 2024, Sweden's counties by their own numbers |
| `potential.py`, `potential.csv`, `potential-pictures/` | **private draft, not on the site:** "What could be open". Writes `draft/`, which git ignores; build, check and release know nothing of it. `potential.csv` ties sources with unclear terms to the questions in `areas/send_first.csv` |
| `own_length.yaml` | the sources that the map cannot match, with the reason in public words; the regions that live on them keep the length of the file |
| `map_files.py`, `map_files.json` | brings the coverage map into the site and keeps the address of its tiles: [map.md](map.md) |
| `serve.py` | the site on this machine, with the tiles from the disk |
| `not_handed_out.csv` | the data sets that the site once listed and that no edition hands out, with a short reason; only `datasets.json` names them (DECISIONS.md, 6) |
| `repo/` | README, licence and guides of the public repo |
| `shapes.py`, `shapes-overture.json` | outlines for the small maps, from Overture like those of the big map, only if they should look different (its head has the packages) |

**The search field** has two groups: our regions and sources, from the page itself, and "Places", from the owner's geocoder (its own repo, overture-geocoder; it knows countries, regions, counties and towns, no streets). `page.js` asks it from the third letter on (Chinese, Japanese and Korean: the second character), 300 ms after the last key, one request at a time, and remembers the answers of the visit. Our own cities (`cities.json`), which lead to their region, stand in only where it can't be asked: too few letters, or a failure. Enter waits for it, unless a region has just that name; `best()` in `page.js` says what it takes. When it fails, ours stay, one line says so, and nothing is asked for 10 seconds, after a 429 for a minute.
A place leads to the map with a pin, and to the region of ours that holds it; its address is `#map=…&at=US-MA&place=latitude,longitude,name`. `about.html` says what is sent, `credits.html` whose names they are: the sources of Overture's divisions, counted in the release of 2026-12-16. `tests/test_place_search.py` plays the geocoder in Chrome.
**Our addresses** stand in `rst/hosting.yaml` and nowhere else: the site, the files, the geocoder, and those from before the move with the editions that may hold them. `check.py`, `release.py` and `rst.release check` complain about an old
address in anything new; `tests/test_hosting.py` does so for this repo. `map_files.json` and `our_files.json` keep names and paths, and `our_files.json` also where they were asked for.

After a change of the catalogue, while nobody converts on the data disk:

    uv run python website/snapshot.py
    uv run python website/links.py --downloads      after new sources
    uv run python website/our_files.py --show       after an upload of our tables
    uv run --with pandas --with pyarrow --with requests --with pyogrio python website/programs.py       the same day: can everybody download?
    uv run python website/map_files.py --check      after an upload of new tiles
    uv run python website/release.py --dry-run
    uv run python website/release.py

Then look at the change, commit and push in `~/dev/road-commons`. A new source with a length also needs a row in `areas/coverage.csv`; `check.py` asks for it.

**A new edition that was built on the server** comes in with `new_edition.sh`, from the server's file to the public repo ([../RUNBOOK.md](../RUNBOOK.md)); it uses `edition.py --results`. **One whose tables are on this computer** comes in with one command, from the folder that `rst.release build` made, before its upload. It does all of the above in a copy of the last commit and takes the result over only if nothing is wrong; `--dry-run` never does. Its output ends with what is left for the day.

    uv run python website/edition.py <folder> --dry-run
    uv run python website/edition.py <folder>
    uv run python website/edition.py <folder> --ask-nobody     for a rebuild of the same edition: does not test the publishers' addresses

The figures by region are the map's count (`one_count()` in `figures.py`, [map.md](map.md)). Which kinds of data a region has, and the lengths where the map cannot match a source (`own_length.yaml`), come from `website/coverage.csv` (limits, volumes) and `website/attributes.csv` (surface, lanes, width), not from `areas/`, which goes on for the next edition; the snapshot files change together. The page lists what the edition hands out and what still passes; the name of that list is `LIST` in `snapshot.py`, so change it for a new edition. The new squares of the map need the new snapshot first, so: `snapshot.py`, the steps in `coverage_map/README.md`, then `edition.py --same-snapshot --tiles <name>`.
**Licenses that are no standard ones** stand in `licenses.csv`: decided yes, no or open, by whom and on which day, and whether a source with it was live. A no takes its sources off the page, also those that are live. An open one takes off only what is not live, and only if `RULE` in `licenses.py` is on; for the preview it is off. `licenses.py` as a command says what each decision takes away. After a no, or a new `license.hold` of one source in `sources/`: `snapshot.py --licenses`, which only takes these sources out (a hold counts as new if the catalogue did not have it in the commit of the snapshot; `--hold <id>` names an older one; what else does not pass any more it only prints) and leaves all other figures of the edition as they are (it needs no disk); after another decision `snapshot.py`. If a source with lines came or went, the map and the comparison follow as for a new edition, since `check.py` wants the page and the map to have the same sources: `coverage_map/again.sh` (with `RULES`, see its head, or the map of the live edition follows the rules of the next one), `map_files.py <name>`, `build.py`, `check.py`. The new tiles go up before the site, and the old file stays until no open page asks for it. After a publication, put the day in `live` for what is live now.
**Sources and tables.** The snapshot, the catalogue and `sources.csv` have a row for each data set of ours (one pipeline). On the page, data sets of the same source are one entry: `same_source` in `figures.py` has the rule, `entries` the groups, and `check.py` works them out again. A *source* is an entry; a *table* is one kind of data from a source to download, in one file or one for each area; a *region* is a country, territory or US state. The parts of a table are *areas*, never regions. All ids of an entry lead to it.
Tables of road attributes: a new column needs a word in `COLUMNS` in `figures.py`. Share-alike data is in no edition after 2026-12-25.0 (DECISIONS.md, 3).
**"Can go into OpenStreetMap"** and `share_alike`, which is `no` for every listed source, come from the lists `rst/license_use.yaml` (by license) and `rst/osm_permissions.yaml` (by source), which are made by hand. They are in `sources.csv` as `share_alike` and `osm_import`; the second is also in the entries of the page, in words among the details and as `data-o` for the filter (the words are in `OSM` in `build.py`). "Can go into OpenStreetMap: yes" also takes the sources whose publisher gave OpenStreetMap a permission. `note` in the first list is written for readers too: for the French Licence Ouverte it says that the French community accepts it, with the link, though the answer is `not settled`. A license that is not on the list stops the build.
**Known problems** of a source are a link to the notes beside its table. Where the notes differ from state to state (`whole` in `rst/release_papers.yaml`), the page has their text, folded, as soon as the files of the edition in `our_files.json` have the same.

`our_files.py --show` takes the newest edition from `latest/latest.json`; up to 2026-12-25.0 its index also names tables in older editions. `--try <folder>` shows an edition before its upload.
The commits there use the GitHub noreply address, which is set in that folder only; `release.py` refuses any other.

A source is listed only if the edition hands out its tables (take=yes in its list; `snapshot.py --handed-out` takes the others out without the disk), it passes publish-check, has a value in at least one row and is not replaced by a newer edition. Where another source takes only a part (`superseded_by` in `sources/`: single rows, columns, tables or regions), the figures are those of what a release has left of the table, by the code of the release itself (`rst/editions.py`), and the entry says so under "Used here". The others are only part of the rounded number of known data sets, without names.
`figures.py` turns the catalogue's free text into plain values: how often a source is renewed (`FREQUENCY`; a wording it does not know stops the build), formats, and the publisher's date. Its exceptions to the catalogue:
the archived copy of a Spanish legal notice whose own page is gone (`LICENCE_LINK`), two dates (`UPDATED`), one data year (`YEAR`), and the addresses of files that `data_url` has with a remark, in part or not at all (`DOWNLOAD`).
The columns of `sources.csv` are explained in `repo/COLUMNS.template.md`, from which `build.py` writes `repo/COLUMNS.md`; `id` is the id of the pipeline, which is also the address of its entry on the page (`#id`) and part of the addresses of our tables. Nowhere else may an id of ours be public.
Each source says two things, and they stay apart: what the agency says of its values (`kinds` in the snapshot) and what our own check found (`tests` there, and the classes and notes in `areas/coverage.csv`). `WHY` in `figures.py` turns a note into a public reason; a new note that fits none stops the build, so that no reason is ever a guess. These sentences say what we did and why, never what an agency did wrong; `check.py` looks for such words. What they say of our own table follows the edition in `our_files.json` (Puerto Rico's limits).

Lengths of places are rounded in the lists as in the sentences (`near` in `build.py`, `len` in `page.js`); the exact km are in the data of the page.

`example.sql` is the example on `use.html`; `{{base}}` is the address of the files. Try it after a change: `uv run python website/addresses.py files` runs it.

**Credits.** `credits.html` has all of them, with the licenses. Elsewhere there is only the short line at the foot of the first page, which every view shows, and the one in the corner of the online map, which has to be seen without a click. `check.py` stops at any other. When the map, the outlines, the cities or the software change, look at `credits.html`: the outlines that we draw have parts from Esri Community Maps, none from geoBoundaries (looked up in the release of 2026-12-16).
**Using the data.** `use.html` is in the menu as "Reuse". Its counts come from `reuse()` in `build.py`, by the entries of the page. Share-alike data is not republished (DECISIONS.md, 3). The edition 2026-12-25.0 still has 8 such sources, whose ids `our_files.py` keeps in `our_files.json` as `alike`. The page is not true for it, so as long as there are any, `build.py` stops, and with it `release.py`; `build.py --ahead` builds the site for a look, as it will be with the next edition. The conditions that a reader must not miss are in the guide, and `must` in `check.py` has them. The page and the guide have one query: `look-up.sql` while the edition has a `combined.json`, which `our_files.py` looks for, else `example.sql`. A part between `{{#x}}` and `{{/x}}` stays only where x is something. The way to all files stands there too (`#get`). What the guide says of the ODbL was read in the license (4.4 to 4.6) and on the pages of the OpenStreetMap Foundation on 2026-12-24.
**Data sets for programs.** `docs/datasets.json` in the public repo has every data set of the site and the share-alike ones that we know of and do not republish, with the reason (`registry.py`, from the site's list and the catalog; `uv run python website/registry.py` prints the share-alike ones, and why the others are not in it). `build.py` writes it to `repo/datasets.json`, `release.py` copies it. The 8 of the edition online are `included` in it until the next one. No page leads to it, and the site speaks of share-alike data only on the page for agencies; `check.py` looks at both. So are the data sets of `not_handed_out.csv`. Data left out for other reasons is not in it.
**For agencies.** A license counts only when it is published for that data set where anyone can read it; an email is never the source, and `check.py` stops at words that say so. The names of the fields in its guide were read on 2026-12-23 in the makers' guides, which the guide links to: Esri (ArcGIS Online "Configure item details and settings": "Overview", "Edit", "Terms of use", "Acknowledgements"; ArcGIS Hub "Manage content items": "Manage", "Details", "Choose terms of use"), Tyler ("Edit dataset metadata", updated 2024-04-05: "Edit", "Edit Dataset Metadata", "Save", "Update"; "Using the Data & Insights Data Management Experience": "Licensing & Attribution") and CKAN 2.12 (user guide: "Edit", "License", "Description", "Update dataset"). Esri's guide spells "Acknowledgements"; the item page of Sioux Falls, opened that day with American settings, "Acknowledgments". The two examples were opened as a visitor on the same day: Sioux Falls (ArcGIS) and Queensland (CKAN) show the license with its version and a link. After a change of the links: `links.py --agencies`.
**Translations** of the page for agencies: a copy of `license-request.html` as `website/pt/license-request.html` (or `es`, `fr`; `LANGUAGES` in `build.py`), with translated words, the same ids and the same gaps in `{{ }}`. `build.py` writes it to `pt/license-request.html`, sets its language and links all languages with each other; `check.py` compares the ids and the figures. Add the file to `FILES` in `release.py`. `links.py --agencies` asks the links of this page, of `use.html` and of the guides.
**Map credits.** The credit in the corner of the online map has a link to `credits.html`, whose first part this is, where `map_credits()` in `build.py` names every source that the map draws, with its license: from `map_files.json` and `coverage.json`, which `map_files.py` writes, and the data behind `sources.csv`. Nothing is kept by hand, and the build stops if a share-alike source is among them. The credit may fold after five seconds or on the first use of the map, and the "i" brings it back, as the guideline of the OpenStreetMap Foundation asks: `tests/test_site_credits.py` tries it in Chrome.
**No warranty.** Our own notice is a section of `about.html`, and one line at the foot of every page leads to it.
**Speed limits compared with OpenStreetMap.** One attribute only, and the page says so under each of the three headings, since it starts with any data. Two questions, two tables on a view of their own, `#openstreetmap` (`osm_rows` in `build.py`, for main roads `osmRow` in `page.js`). It belongs to "Regions" in the menu: the front page has the row of the world from both and leads there, as does the page of a region with its own row (`besideOsm`): how many roads have a limit in either one, from agencies and in OpenStreetMap, each with a bar from zero, and where both have one, how often they agree, one bar of three parts. No table shows what both have, because readers took the parts for the whole. A region with under 1% of its roads compared (`THIN`) has its figures without a bar and comes last in "Least agreement first". The figures come from the map, by way of Overture (`osm_comparison.json`, which explains its fields), and `beside_osm()` in `figures.py` reads them.
About 5% of the km that agencies add come from another road beside it (`notes.wrong_road`). They enter no total. The agencies add limits where OpenStreetMap has none on that stretch, not on that road. No text says who is right, and a place that is not in the file has no row. The credit stands beside the figures. `check.py` holds the figures against the table and the texts against a list of words.

**The road total** of every region is `road_totals()` in `figures.py` and nowhere else: roads in Overture Maps, motorways down to residential streets, as the map measures them. `TOTAL` has the words for it. `COVERAGE.md` divides by the national figures of `areas/road_totals.csv`, so its shares differ. `MORE`, `OVER` and `remarks()` have what a reader should know beside a figure. Areas of the map without a page are in `without_total()`.
The head of the pages (logo, menu, search field) wraps by itself where it does not fit. `tests/test_site_header.py` measures it with Chrome on all pages, from 320 to 1000 pixels and with text up to twice the size.
`screenshots/` shows the page. The other two designs of December 2026 are in the history, commit 5697f4b.

## The move to roadcommons.org

The site goes to `https://roadcommons.org`, still from GitHub Pages; the files get `https://data.roadcommons.org`, on the same bucket. Both old addresses go on working. Until the last step no page, README or letter gives a new address that does not work yet.

Who does what: **wrangler** can connect the domain to the bucket [1], but has no command for DNS records. **gh** can set the domain and https [2]. **The owner** signs wrangler in, imports the DNS records in the Cloudflare dashboard, and verifies the domain in GitHub's settings, for which GitHub describes no other way.
Each step ends with a test. Do not start the next one before it passes. A name that was asked for too early can stay "not found" for a while on this Mac; `dig +short <name> @1.1.1.1` asks past that.

**Before.** `npx` works and `npx --yes wrangler@4.177.0 whoami` answers with the owner's account. `snapshot.py` is up to date, and `release.py --dry-run` stops only at the tiles and at our tables. `cd` to this repo, branch `domain` merged.

1. **Files** (wrangler). The zone ID is on the domain's Overview page at Cloudflare.

        npx --yes wrangler@4.177.0 r2 bucket domain add road-commons --domain data.roadcommons.org --zone-id <ZONE-ID> --min-tls 1.2
        npx --yes wrangler@4.177.0 r2 bucket domain list road-commons        both domains, the new one active after a few minutes
        uv run python website/addresses.py files

   This makes the DNS record too, and `roads.bradr.dev` stays connected: a bucket can have several domains [3]. The record of `data` stays proxied. The bucket already allows every site (CORS `*`, seen on 2026-12-22), so nothing changes there.
2. **Our tables at the new address:** `uv run python website/our_files.py --show`, `build.py`, `check.py`, then `release.py --dry-run`, which must now pass. Commit here.
3. **Verify the domain** (the owner), so that nobody else can put a site of theirs on it [4]. GitHub, own picture > Settings > Pages > Add a domain > `roadcommons.org`. It shows a TXT record named `_github-pages-challenge-brad-richardson`; add it at Cloudflare (DNS > Records > Add record). When
   `dig +short TXT _github-pages-challenge-brad-richardson.roadcommons.org @1.1.1.1` shows it, press Verify. The record stays for good.
4. **DNS records of the site** (the owner, dashboard). DNS > Records > Import and Export: unselect "Proxy imported DNS records", choose `website/roadcommons.org.zone` [5]. All nine must say **DNS only**, and nothing else may stand at `@` or `www`.

   | Name | Type | Value [6] |
   |---|---|---|
   | `@` | A | 185.199.108.153, 185.199.109.153, 185.199.110.153, 185.199.111.153 |
   | `@` | AAAA | 2606:50c0:8000::153, 2606:50c0:8001::153, 2606:50c0:8002::153, 2606:50c0:8003::153 |
   | `www` | CNAME | brad-richardson.github.io |

   Test: `dig +short roadcommons.org @1.1.1.1` gives the four 185.199 addresses. Addresses that begin with 104. or 172. are the proxy's. The name now shows GitHub's 404 page, and nothing links to it yet.
   GitHub's page wants the setting (step 6) before the records, because in between somebody else could take the name [6]. Step 3 closes that gap, and in GitHub's order the old address would lead to a name that does not exist yet.
5. **The file `CNAME`, alone.** The rest of the release waits for step 8, because it links to https://roadcommons.org, which has no certificate yet.

        cp website/public/CNAME ~/dev/road-commons/docs/CNAME       then commit and push it there

   GitHub's pages differ on what it does: one says that such a file sets nothing [7], another that GitHub commits it when the domain is set [6]. With the file there first, that commit has nothing to add; its author would not be the noreply address, and `release.py` would refuse the history.
6. **The domain in the settings of the public repo** (gh, or Settings > Pages > Custom domain). At this moment the old address begins to forward.

        gh api -X PUT repos/brad-richardson/road-commons/pages -f cname=roadcommons.org
        curl -sI https://brad-richardson.github.io/road-commons/sources.csv | grep -i location        http://roadcommons.org/sources.csv
        curl -sI http://roadcommons.org/sources.csv | head -1        200
        git -C ~/dev/road-commons pull        Already up to date: GitHub made no commit of its own

   The forward must say `http:` until step 7. If it says `https:`, visitors get a warning about the certificate: `gh api -X PUT repos/brad-richardson/road-commons/pages -F https_enforced=false`, and ask again.
7. **Certificate, then https.** GitHub gets it by itself, within an hour as a rule and at most 24 [8][9]. `gh api repos/brad-richardson/road-commons/pages` shows its state under `https_certificate`, `.../pages/health` what GitHub thinks of the DNS records. If nothing happens after several minutes: remove the domain in the settings, type it again, Save [9].
   If the zone has CAA records (it has none today), one must allow `letsencrypt.org` [8].

        curl -sI https://roadcommons.org/ | head -1        200, no complaint about the certificate; the same for https://www.roadcommons.org/, which leads to it
        gh api -X PUT repos/brad-richardson/road-commons/pages -F https_enforced=true
8. **The release:** `uv run python website/release.py`, look, commit and push in `~/dev/road-commons`. Then `uv run python website/addresses.py`: everything must be ok. Look at the map and at one old link with a # part, such as `https://brad-richardson.github.io/road-commons/#NO`.
9. **Only now** the letters, the website field on the repo's front page, and other places that name the site.

**What old links do.** GitHub's documentation does not say that github.io forwards to the domain. It does so for other projects: on 2026-12-22 `leaflet.github.io/Leaflet/examples.html` answered 301 with `https://leafletjs.com/examples.html`, and `jekyll.github.io/jekyll/docs/` likewise, so the path stays and the name of the repo goes.
Servers never see a # part. Browsers must carry it over when the forward has none (RFC 9110, 10.2.2); Chrome and WebKit did with both. All links inside the site are relative.
The forward lasts as long as the public repo keeps its name and its Pages setting, and `roads.bradr.dev` as long as that domain is paid for and stays connected to the bucket: the first editions name both.

**The way back.**
- After step 1 or 2: nothing public has changed. `wrangler r2 bucket domain remove road-commons --domain data.roadcommons.org` also deletes its record [3]. Never remove `roads.bradr.dev`.
- After step 4 or 5: delete the nine records and `docs/CNAME`.
- After step 6: `echo '{"cname": null}' | gh api -X PUT repos/brad-richardson/road-commons/pages --input -`, delete `docs/CNAME`, and only then the records. The old address works again at once, but a browser that saw the 301 may go on to the new one until its cache is cleared.
- After step 8: also `git revert` of the release there. By then others may have links to roadcommons.org, and those would break, so rather mend than go back. If only the files are the trouble, set `base` in `rst/hosting.yaml` to the old address (and take it out of `before`), `our_files.py --show`, and release.

[1] https://developers.cloudflare.com/workers/wrangler/commands/r2/ ·
[2] https://docs.github.com/en/rest/pages/pages ·
[3] https://developers.cloudflare.com/r2/buckets/public-buckets/ ·
[4] https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/verifying-your-custom-domain-for-github-pages ·
[5] https://developers.cloudflare.com/dns/manage-dns-records/how-to/import-and-export/ ·
[6] https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site ·
[7] https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site ·
[8] https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/troubleshooting-custom-domains-and-github-pages ·
[9] https://docs.github.com/en/pages/getting-started-with-github-pages/securing-your-github-pages-site-with-https

That the records must be DNS only stands on neither company's pages that we read; many who tried it with the proxy got no certificate, and got it after the change to DNS only: https://github.com/orgs/community/discussions/22052. Leave it so, because the certificate is renewed the same way. Cloudflare says what the proxy does to a record, namely
that the name then answers with Cloudflare's addresses: https://developers.cloudflare.com/dns/proxy-status/.
