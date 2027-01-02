# Decisions about what this project is

Settled by the owner. They hold until the owner changes them here, in words and with a date. An agent that has a reason against one writes it into BACKLOG.md and goes on without it.
Rules for single sources and licenses are in [SCHEMA.md](SCHEMA.md); this page is about the project as a whole.

## 1. We pass on data. We do not make it. (2026-12-24)

The owner's words: "I want this project to stay clean from any data inference/opinionated outputs - eg build an ml model to operate on open imagery, manual data collection, etc. To keep provenance somewhat clean - we're just aggregating + transforming + redistributing (+ matching eventually) for ease of use".

**The test:** can we point to the place in a publisher's file or document where this value stands? If not, it does not go out as data.

| We do | We do not |
|---|---|
| collect open data and official documents | run models on photos, aerial or satellite images to get values |
| convert: one format, one set of names, units, coordinates | survey roads, count traffic or gather values by hand |
| add up or convert what one publisher states, such as two directions into one total | estimate values, or fill gaps from the type of road, the law or a neighboring road |
| check, flag and leave out | choose the "right" value where sources disagree, or merge them into one best map |
| pass on, each source with its own license and credit | |
| later: match to a road network, in tables apart from the data | |

### How we read it for the cases at the edge

These follow from the decision, but the wording is Claude's, not the owner's.

- **Values that a publisher estimated or modeled** may go out, labeled as the publisher's. The rule is about what we make, not about what others publish. The same holds for data that is not from a public agency, which has its own list and says how it was made.
- **Flags and notes are not values.** "Looks filled in" is our finding. It stands beside the publisher's value and never replaces it. A value that is surely wrong is emptied, and the original stays in its own column.
- **What the publisher does not say is `unknown`**, also when other sources make the answer likely. What we found out goes into a note.
- **Joining two official files by a key that both of them carry** (a road number with kilometers, an id) is converting: the value stands in one of the two. Example: Finland's register says for each stretch of state road whether the limit is
  a general one, and Digiroad has the same road address. Concluding something because two sources have similar numbers, or lie near each other, is not.
- **Reading a law, an order or a PDF is copying, not collecting**, as long as every value can be found in the document. The table says who read it (`read_by`). Downloading a file by hand is the same as fetching it.
- **A table of what the law says**, such as general limits by country, is a copy of the law. Putting those limits on roads is filling in, so we do not.
- **Our figures about the data** (km covered, shares, comparisons) are ours, and say so. They are not part of any table of road data.

### Ruled by the owner on 2026-12-24, after the audit of all pipelines

The audit is [handback/audit-own-values.md](handback/audit-own-values.md). The owner agreed to these answers as Claude had worded them.

| Case | Ruling |
|---|---|
| The publisher names no year | `year` stays empty. The day of our download has its own place and never stands in for it |
| A number without a stated unit | It may be converted when only one unit makes sense of it (feet for the width of American streets, km/h for speeds), with a flag that the unit is not stated |
| The publisher says "posted" and we doubt it | The publisher's word stays. Our doubt is a flag |
| The publisher does not say whether a volume has one or both directions | `direction` is `unknown`. `both` only where the publisher says so |
| Yearly means that we work out from raw counts (days, hours, 5 minutes) | They do not go out. A mean needs rules on which days count, and those would be ours. Adding up numbers of one publisher is still converting. The owner: "yeah let's plan to drop 6 for the averaging/post-analysis, it hides some complexity there and opens up a suite of ambiguities that isn't the goal of the project. fine to continue collection though" |
| Codes that the publisher does not explain | A whole word may be translated ("Asfalto"). A code of letters or numbers may not: it stays as it is, in `extra` or `*_original` |
| The share of heavy vehicles | It may be divided out of two numbers of the same row of the publisher |
| Numbers read off photos of signs | They do not go out, also when the photos are the agency's own. Ecuador's 508 limits leave the next edition |

**Collection goes on.** Raw counts and the trial of live feeds may still be collected and kept. What is worked out from them (means, typical speeds, summaries) is not part of Road Commons.

**Ruled by the owner on 2026-12-24, evening** ("Agreed on rules still open except 19"), as Claude had worded them:

| Case | Ruling |
|---|---|
| The publisher gives only mileposts or street names | We may draw the line ourselves, marked as approximate. The values stay the publisher's (Alberta, Latvia) |
| US limits that may only be the state's general limit | They get a mark in the public table and stay in the headline figure, with one sentence beside it |
| The publisher says the values are its own, and we doubt it | Held back only on evidence that somebody else could check, such as a company named in the file or lines identical to its map. A suspicion alone goes into our notes, and the publisher is asked |
| Both directions in the counts of a German state | The federal definition is enough, as those counts are part of the federal program: six states get `both`. Berlin gets `unknown`, because it says that some of its counts are split by direction |
| Bought data was one input of an agency's own result | It may go out with a label, if the agency says so openly and the company's own figures are not in the file (Finland's volumes) |

**Ruled by the owner later that evening** ("Yes agreed on both"):

| Case | Ruling |
|---|---|
| May "posted" or "general" rest on a definition or on a law? | On the publisher's own words, yes: about the row, or about the whole data set (Calgary: the file has the limits that differ from the default). Not on a law alone: where only the number fits the law, `basis` is `unknown` and the flag `general_limit_likely` says what is probable (Slovakia) |
| Do the marked US limits belong in `speed_limits`, the column in Overture's form? | No. Like every limit with a doubt they stand in `speed_limit` only, so that a filled `speed_limits` always means "no known doubt". The README of an edition says that this column has far fewer US limits |

### What this ends

- Surface or turn lanes from aerial photos (`~/dev/road-imagery`), and reading signs from Mapillary's photos: not part of this project. That work may go on elsewhere; nothing from it comes in here.
- Widths that we would compute from road areas in Helsinki, Vienna and Berlin.
- The combined file with one best value per road, already turned down on 2026-12-23.

## 2. The site says little, and says whose data it is (2026-12-24)

The owner's words: "I feel like we have too many disclosure/expansion things across the site allowing for too much copy to creep in and overwhelm", and on the front page: "Focus on just the world stats + map + OSM world stats on front page, the rest goes down to the other tab." the owner agreed to the rules below as Claude had worded them.

- **A fold may hide a list, never an explanation.** Lists are regions, states, the details of one source. An explanation is one short sentence where it is needed, or it stands in a guide, or it goes.
- **The front page has three things:** the figure for the world, the map, the comparison with OpenStreetMap for the world. All that goes by region stands under "Regions".
- **And one row of region signs, between the figure and the map.** the owner, about the picture that chats show for a link: "I really like the site preview that got generated here, so let's try to keep this or something similar", and "May be we should keep that one row of region signs above the map for this and keep some of the character?" One line at every width, chosen by hand (`ROW` in `website/figures.py`), without heading or explanation, and the same in the picture.
- **Regions are ranked bars, not signs.** the owner on 2026-12-25: with "any data" the page was "a sea of these white circles"; of three designs he chose the bars, without yellow on the figures, as "we don't have the sign shapes on this screen". Of each continent up to six regions stand open, those with the most km of road with data; all others are in one fold.
- **Downloads are one quiet link there,** and stand with each region and source, where people know what they want.
- **"Agency data", not "open data".** the owner: "'open data' does include OSM and I don't want to ruffle feathers around that." So a place without our data has "no agency data here yet". Names of licenses and publishers stay as they are. "Permissive" does not fit either: some of our sources are share-alike.
- What the page on reuse says about people's obligations is cut only after the owner has seen the cut.
- **The pages are short, the long texts are guides in the public repo** (2026-12-25). The owner: "Honestly, it's all really good copy. So like maybe it goes in like internal docs", and "really the site is for advertising the project more than anything". So a page has what a visitor needs to want the data and to use it rightly; the full text stands in `guides/` (`website/repo/guides/`), and `website/check.py` holds the pages to a number of words and the guides to the facts. A new explanation goes into a guide first.

## 3. No share-alike data (2026-12-25)

The owner's words: "we don't republish any share alike datasets of any kind including odbl. The only exception is the overture link piece and the tile data and metrics. Part of the ask can be to dual license to the agencies that only have a share alike license. This helps avoid some of these legal questions I don't feel comfortable interpreting and simplifies a bunch of explanations around 'what/how can I use'."

**The test:** does the license ask others to publish under the same license what they build from the data? Then we do not republish the data set. This holds for every such license: CC BY-SA in all versions, the ODbL, and licenses of agencies that ask the same.

**The exceptions** are things we make with the roads of OpenStreetMap and Overture, not data sets of an agency:

- the tables that will link our rows to Overture's roads (later);
- map tiles: squares, coasts, waters, borders, names;
- figures: road lengths, shares, the comparison with OpenStreetMap.

They name their source and stay apart from the tables of road data.

### How we read it for the cases at the edge

The wording is Claude's, not the owner's.

- **It starts with the next edition.** The editions of 2026-12-24 and 2026-12-25.0 stay as they are: their 8 share-alike sources are marked, in a folder of their own, under their own licenses.
- **The 8 that leave:** `ar_pergamino_streets`, `ar_salta_provincial_roads`, `co_bogota_calzada`, `co_bogota_street_regulated_speed_attributes`, `co_casanare_roads`, `fr_doubs_comptages`, `us_co_cdot_local_roads_attributes`, `us_oh_cleveland_traffic_counts`. This replaces the yes to Bogotá's lanes and to share-alike sources on the street map.
- **They stay in the catalog,** with their license and our notes, and their agencies get an entry in [AGENCIES.md](AGENCIES.md): could the same data also be offered under CC BY 4.0 or CC0, beside the present license? An agency can do that only for data that is its own, not for data that it took from a share-alike source such as OpenStreetMap.
- **The site does not list this data.** The page for agencies says why we do not republish it and that a second license is enough. Which data sets we know of stands in `datasets.json` of the public repo, for programs (`website/registry.py`).
- **Where a publisher shows two licenses for the same data set** and one of them is not share-alike, that is a question for the publisher, not a choice for us.

## 4. How long we keep what (2026-12-25)

The owner's reason: "As the dataset grows, I don't want this to balloon to like a three figure monthly bill for storage is my primary concern." On editions: "I'd maybe prefer to just continually copy", and "maybe we do preserve the last one every month for a year?" On raw data: "at least two and everything up to 6 months old". He agreed to the whole on 2026-12-25.

| What | How long |
|---|---|
| Raw data | the newest two versions of each source, and every version up to 6 months old |
| Editions | 30 days, and always the newest two |
| The last edition of each month | a year, with the tables of each source, without map tiles and combined tables: those can be made again from the tables |
| Small records: file lists, `SOURCES.csv`, licenses, changes, checksums; saved license pages | for good |

**Each edition is complete.** Every table stands in the edition's own folder, also one that did not change. Until 2026-12-25.0 the index pointed to older folders for those, so a reader who went by the folder missed a fifth of the tables without an error, and no folder could be deleted by its age.

**Rhythm:** check every source each week, and make an edition when something changed. First two editions by hand, with the two commands of [RUNBOOK.md](RUNBOOK.md); weekly after that.

### How we read it for the cases at the edge

The wording is Claude's, not the owner's.

- **Raw files behind an edition that is online stay,** also behind one that is kept for a year, even if they are older than 6 months.
- **Nothing goes because time has passed without us.** If no edition is made for months, the newest two stay.
- **An unchanged table is copied inside the bucket, byte for byte,** so its checksum in the index stays and who has it need not load it again. The edition named in the file is then the one in which it last changed, and is called that.
- **What must not be public goes at once,** whatever this table says ([RUNBOOK.md](RUNBOOK.md)).
- **Deleting starts as a list.** The program says what it would delete and why. The owner approves the first real run. Until then nothing is deleted.
- **The site says it:** an edition stays for at least 30 days, the last of a month for a year. Who needs one for longer keeps a copy.
- **When to look again:** when storage costs more than about $30 a month. Then the raw data moves first, to a cheaper place such as Backblaze B2, which would also be a second company. A rough guide: with these rules each GB in an edition costs about $0.30 a month (R2 at $0.0185 for a GB and month, its price from 2027).
- **For citations in papers** a research archive with permanent links, such as Zenodo, fits better than a longer time here. Looked at when somebody asks, because it can hardly be undone there.

## 5. What is out stays as it is (2026-12-27)

The owner's words: "I think a combined file should be remade, like, going forward. I don't think we should ever change prior editions. So that also applies to if they withdraw a license. I would say at the time it was published, the license still applies. [...] we would just have the natural kind of like, okay, we have this retention policy. You know, we could make an exception if it's like they're withdrawing the data entirely. But if they're like relicensing from CC0 to like CC by 4 or something, I don't think we will be removing its data."

| What happens | The next edition | Editions that are out |
|---|---|---|
| A source is corrected | has the corrected table, and combined files made anew from it | stay as they are, and go when section 4 says so |
| A publisher changes to another license that we take | has the data under the new license | stay, under the license they came with |
| A publisher changes to a license that we don't take, or takes the license back | is without the source | stay, under the license they came with |
| A publisher takes the data itself back | is without the source | the exception: the owner decides whether the files go at once |

### How we read it for the cases at the edge

The wording is Claude's, not the owner's.

- **What makes this safe is the saved copy of the terms** (`raw/<source>/licence/`), with the day on which we read them. It shows what held when an edition came out.
- **CC0 and the CC BY licenses cannot be taken back** for copies that were given out under them. An agency's own terms may say otherwise. If such a publisher takes them back, read the saved copy first, and ask the owner if it reserves that right.
- **A license that never held is another case:** the publisher had no right to give the data away, or the file has something in it that must not be public, such as names. That is a file that must not be public ([RUNBOOK.md](RUNBOOK.md)), and goes at once.

## 6. The site has only what can be downloaded (2026-12-27)

The owner's words, on the 61 data sets that were on the site and that no edition hands out: "I'd remove them from the site and stats actually, but keep them in a source index in the repo, I think that was the prior decision."

- **A source is on the page, in the figures and on the map only if the edition online has its tables** (take=yes in the edition's list). Before, one that had been on the page stayed there when an edition left it out.
- **The index is `datasets.json` of the public repo**, as for share-alike data (section 3). Each of the 61 is `not_included` there, with one of three short reasons.

### How we read it for the cases at the edge

The wording is Claude's, not the owner's.

- **The short reasons speak of us, not of the publisher:** we are not sure of the terms, we have an open question about the data, or there is a newer one. Our full notes stay private (`rst/release_sixth_batch.csv`).
- **Only data sets that were public already are named.** Others that we left out without ever listing them stay out of the file until the agreed list of data that we looked at and left out ([BACKLOG.md](BACKLOG.md)).
- **When a question is settled,** the source goes into the next edition, and from there back to the page, the figures and the map by itself; its row in `website/not_handed_out.csv` has to go, and `check.py` asks for it.
- **A source that a later edition leaves out** leaves the page with that edition. It gets a row in `website/not_handed_out.csv`, unless it was withdrawn for something that must not be public.
