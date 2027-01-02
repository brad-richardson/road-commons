# Legal defaults for roads

What the law says where no sign stands: speed limits (`speed_limits.csv`) and other values a router needs (`other.csv`). One row for each rule,
read in the law itself (`status = official`) or, where a program could not open it, on an agency's page (`secondary`), with the section, the address, a few of the law's own words and the date of reading.

**A legal default is not a driving speed.** It is the most the law allows where nobody has put up a sign. In a test in Kentucky the
default of 55 mph was far too fast for narrow, winding roads. (The law there is narrower than the common lists say, too: Kentucky's 65, 55 and 35
hold on state highways. For county roads and city streets the state law names no number.) Use a default to answer "what is
the limit here?", never "how long does this road take?". And use a posted limit first wherever there is one.

## How to use it

1. **Take a posted or official limit if you have one.** These rows are for roads without one.
2. **Keep only `applies = without_sign`.** `needs_sign` rows (many school zones) bind only where a sign or beacon stands, or where an authority has adopted that number for the road. `cap_for_posting` rows are not
   limits for drivers at all: they are the highest number an authority may put on a sign, and `floor_for_posting` rows the lowest. Reading a cap as a default is the easiest mistake to make here,
   above all on US interstates.
3. **Go from the finest place to the coarsest**: `city`, then `division` (ISO 3166-2), then `country`. A division's row replaces the country's row for the same
   situation; nothing is inherited between two divisions. US federal law does not set speed limits; the states do.
4. **Find the situation.** `situation` is our word, `situation_law` the law's. `general` is the fallback of that law. `rural_*` words hold outside built-up
   areas only (a rule for "any road outside built-up areas" is `rural` too and then holds on motorways as well; `situation_law` or `notes` say so); `divided_any`, `undivided_any` and `multilane_any` hold everywhere, because that law asks only how the road is built. Decide built-up or not
   by `built_up_test`: `signs` (Europe: a place-name sign), `density` (most US states: so many houses along so many feet, see `built_up_note`), `lighting`
   (Great Britain: street lamps), `boundary` (inside a municipality), `designated`. A density rule has to be computed from buildings; no map has it as a line.
   `situation_class` puts the words into nine groups (fallback, built_up, zone, rural, road_kind, motorway, spot, act, other), for a use that needs no more than that. `CODING.md` has the rules that decide which word a rule of law gets.
   **If `ambiguous = yes`, the codes are not enough**: the same place has another number under the same codes, for a finer class of road or vehicle that these words do not have. Read `situation_law`, or leave the row out.
5. **Find the vehicle.** `all` is every motor vehicle without its own row, and `all` with a weight every motor vehicle of that weight. Where several rows fit a vehicle (a truck on a rural road: the road's number, and the truck's
   number under `general`), the lowest holds. Weights are in metric tons (`weight_over_t`, `weight_to_t`); the law's number is in `situation_law`.
6. **Check `conditions`** (day, night, rain, winter, children present) and `force`: `prima_facie` means that faster is evidence, not proof, of an unreasonable
   speed; `recommended` is advice; `none` means that the law says there is no general limit; `not_set` that the law of this place names no number for this
   situation, so the limit has to come from a sign or an authority's order. In both, `limit` is empty. It is also empty where `unit` is `walking_pace`:
   the law says "walking pace" and leaves the number open.

`limit` and `unit` are the law's own; `kmh` and `value_si` (meters, metric tons) are computed. All words are explained in `vocabulary.csv`.

## The other values, and why a router needs them

| Topic | Why it matters |
|---|---|
| `driving_side` | turn costs, which side a stop or a charger is on, roundabout direction |
| `max_height`, `max_width`, `max_length_*` | a truck route is legal or not; also what an unsigned bridge must clear (an unsigned bridge is as high as the law's maximum, or higher) |
| `max_gross_weight`, `max_axle_*` | the same for weight; differs between main network and local roads |
| `turn_on_red_near`, `turn_on_red_far` | delay at signals |
| `priority_unmarked_junction` | who waits where there is no sign, so the delay in residential grids |
| `motorway_bicycles`, `motorway_mopeds`, `motorway_pedestrians` | access: in several US states a bicycle may use the shoulder of an interstate |
| `motorway_min_speed` | whether a slow vehicle may use the road at all |
| `u_turn` | whether a route may turn back at a junction without a sign |
| `keep_right_rule` | lane advice, and speeds measured by lane |

## Places

2,718 speed rows and 1,535 others, for 136 places.

- **Pilot (2026-12-22, covered by the last test, 149 of 150):** the 50 US states and DC; Germany, Great Britain (rows for all of it, and for England, Wales and Scotland where they differ), Spain, Italy, Sweden, Finland,
  Japan, India (and Puducherry), Brazil, South Africa. City defaults: New York City, Boston, Minneapolis, Saint Paul, Portland, Seattle, Durham.
- **Expansion (2026-12-23, covered by its own test, 150 of 150, where it has official rows):** Canada: Ontario, New Brunswick, Nova Scotia, Newfoundland and Labrador, Northwest Territories, Alberta (general limits only). Australia: Queensland, South Australia, Tasmania, Northern Territory.
  Europe: Northern Ireland, Ireland, the Netherlands, Belgium (Flanders, Brussels), Luxembourg, Denmark, Norway, Iceland, Austria, Switzerland, Liechtenstein, Czechia, Slovakia, Poland, Hungary, Estonia, Latvia, Portugal, Andorra,
  Croatia, Serbia, Bosnia and Herzegovina (and Republika Srpska), North Macedonia, Albania, Kosovo, Greece, Bulgaria, Turkey.
- **Populous countries (2026-12-24, speed rows only, read twice, not covered by any test):** China, Indonesia, Pakistan (national highways; Punjab), Russia, Vietnam, Nigeria, Ethiopia, Tanzania, Kenya, Mexico (federal highways; Mexico City,
  State of Mexico, Jalisco, Puebla, Guanajuato, Veracruz; Nuevo León caps only), Argentina, Colombia, South Korea, Iran (towns only), Morocco, Ukraine, Uzbekistan, Peru, Angola, Ghana. Bangladesh and Malaysia have one row each: the law names no number.

**Missing, because their sites are closed to programs and need a person** (`law_sites.csv` has the addresses and the reason): British Columbia, Saskatchewan, Manitoba, Quebec, Prince Edward Island, Yukon, Nunavut; New South Wales, Victoria,
Western Australia, the Australian Capital Territory; Slovenia, Lithuania, Malta, Monaco, San Marino, Montenegro, Cyprus, Romania, Moldova, Belarus; France and New Zealand; Thailand, Egypt, Uganda, Iraq, Mozambique, Nepal, Myanmar, Saudi Arabia, Venezuela, Madagascar, Côte d'Ivoire, Sudan, Yemen, Afghanistan, Cameroon.
**Read only in a private copy, so not in the table:** the Philippines, DR Congo, Algeria, and Iran outside towns; their numbers wait in `handback/p-law_waiting.csv` until somebody has seen the official text.

Weak places of the pilot: Illinois, Mississippi, Tennessee, New York, Connecticut, Alaska, India and South Africa have many or only `secondary` rows. Oklahoma was
read in a text of 2019, South Africa in one of 2012 with some later gazettes. Alaska has no rows in `other.csv`. California is read in the bulk file of the code that its legislature offers; the legislature's site for readers is closed to programs. Tennessee has no general rural number.

Weak places of the expansion: only `secondary` rows for Alberta, the Netherlands (the government's English translation, end of 2023), Belgium's national rules (codex of the Flemish Government), Norway (road administration), Brussels, Czechia, Poland (extract of 2024), Hungary (police pages, some of 2010 to 2019),
Serbia, Bosnia's state act, North Macedonia, Albania and Bulgaria. Portugal is read in the republication of 2020, Andorra in the text of 2021, Iceland in that of 2019: later changes were not checked. Norway, Alberta, Iceland and the Northwest Territories have few rows.
Bulgaria (77 rows) and two rows for Brussels have no quote and no address (`notes` begins with "No quote:"): the copies that could be read belong to private publishers, so the source given is the law itself and the copies are not kept.

Weak places of the populous countries: only `secondary` rows for Nigeria, Kenya, Ghana, Peru, Mexico City, the State of Mexico and Jalisco. Veracruz (text of 2015, two articles that differ), Guanajuato (2016) and Peru (September 2021) were not checked for later changes. Colombia's and Nuevo León's numbers are mostly caps. In Indonesia signs must show
the limits and the law does not say what holds without one. Ethiopia's rule of 2022 allows 60 and 80 km/h on some town roads, a later one of 2024 at most 50 (`confidence = low` there). Angola's table is a picture with one block printed out of line. South Korea is read in the amending orders; its 90 km/h on roads for motor vehicles only is missing.
In Argentina provinces, in China cities and provinces have rules of their own that were not read.

A refusal is final here: nobody looked for a way round one. Two topics with few rows were dropped.

## Limits of the table

- It is a reading of laws by a program, not legal advice. `confidence` says how plain the text was.
- `status = secondary` rows come from an agency's page or manual, because the official text could not be opened by a program (refusals, robots.txt,
  commercial hosts with terms). They are never from memory.
- Laws change. `read_on` is the day of reading; `in_force_since` is filled only where the text itself shows it.
- Cities may set their own default in many places. Only a few are here, so a missing city is not proof that it has none.
- Empty is "not looked up or not found", never "no such rule".
- `compare` says what a second source says: an official manual or an agency's page. Where it differs, `notes` says why; the law wins.
- The laws' vehicle classes do not map one to one onto `vehicle`; read `situation_law` before you use a truck, bus or trailer row.

## Checks

`uv run --with pypdf python defaults/check.py --offline` checks the words, codes and units. With the kept texts (in `$RST_DATA/raw/_laws`, or where `LAW_STORE` points) it also checks that every quote
stands in the text of its address. `read_law.py` is the reader: it keeps robots.txt, pauses and refusals, and there is no switch to turn that off.

**The last test was passed: number, situation and vehicle class were right in 149 of 150 rows** (99.3%; 95% interval 96.3 to 100.0%). The bar was 147. Two of the 149 are rows on which the rules leave two words open; with those counted as
wrong it is 147, still a pass. The method was committed before the draw and stands in `MEASURE.md`. **This number is for the official rows of the pilot only**, the first 65 places.

| Sample of official speed rows | Number right | Number, situation and vehicle right | Who ruled |
|---|---|---|---|
| 1 to 3, pilot, 60 rows each | 59, 60, 59 | 48, 51, 56 | the author of the table |
| 4, after a second reading of all rows | 60 of 60 | 57 of 60, bar 59, **not passed** | an agent who neither wrote nor read any of it |
| 4b, 30 `secondary` rows | 30 of 30 | 26 of 30 | the same |
| 5, after final rules and a full pass | 150 of 150 | **149 of 150**, bar 147, passed | two such agents, each alone; they differed on no row of the 150 |
| the expansion, after a second coding and a last pass | 150 of 150 | **150 of 150**, bar 147, passed | two new ones, each alone; they differed on one row, and a third ruled |

What stands behind it: the speed rows of the pilot were coded twice; then the coding rules were made final and four more agents went through every row with them. So the test measures the table together with its rules: a row is right if it follows `CODING.md`.
Twenty rows with a planted error were mixed into the last test, and both judges found all twenty.

**The expansion has a test of its own, and passed it: 150 of 150** (bar 147; 2026-12-23). The method was the same and was committed before the draw: 150 official rows, at most 8 from one place, two new judges who saw the law and the row, a third where they differed, 20 planted errors. Both judges caught all twenty.
Before that, 999 of its speed rows had been coded a second time by readers who saw only the law (same number in 997), judges had ruled on the rest, and the author had gone through all official rows once more. The numbers of Portugal and Greece exist only in pictures; the judges read those.

| Covered by | Places | Official speed rows |
|---|---|---:|
| the last test, 149 of 150 | the 62 places of the pilot that have official rows; 54 had a row in the draw | 1,005 |
| the test of the expansion, 150 of 150 | 28 of its 41 places; 25 had a row in the draw, Flanders, Newfoundland and Labrador and the Northwest Territories had none | 792 |
| **no test** | Illinois, Tennessee and Alaska; Albania, Alberta, Belgium's national rules, Bosnia's state act, Brussels, Bulgaria, Czechia, Hungary, the Netherlands, North Macedonia, Norway, Poland, Serbia | 0, all 390 are `secondary` |

`tested_places.csv` says it for each place with the number of rows drawn; a test speaks for the group, not for one place. `tested_rows.csv` lists the rows of both tests.

What the tests do not show: the 448 `secondary` rows were in neither, and did worse before (26 of 30). `other.csv` was not measured. All readers and judges were language models of one family, so they may share blind spots, and
nobody with a law degree has looked. Read the law's own words in `situation_law` before a row carries weight.

## A first use: set or general?

Many sources give a limit and not whether it was set or is the general one. `against_sources.py` asks for ten countries how many km have exactly the general limit for that kind of road, using only the kind the source itself names (km of rows, 2026-12-23):

| Source | Kind named, km | Exactly the general limit | Another, so set | Of these, unseen by `areas/general_limits.csv` | Kind not named, km |
|---|---:|---:|---:|---:|---:|
| England, trunk roads | 13,722 | 12,752 | 970 | 163 | 0 |
| Hamburg | 330 | 195 | 135 | 25 | 1,752 |
| Bologna | 1,031 | 300 | 732 | 149 | 0 |
| Zaragoza | 396 | 349 | 47 | 47 | 645 |
| Austria, motorways | 297 | 0 | 297 | no list | 4,721 |
| Japan, census of main roads | 49,764 | 49,397 | 367 | no list | 0 |
| Netherlands, Sweden, Norway, Finland (municipal and private roads) | 0 | | | | 1,166,381 |

"Unseen" are limits that are general somewhere in the country but not on that kind of road, such as 90 on Bologna's ring motorway. The kind finds them; the list cannot. But the four countries with nearly all the km name neither built-up areas nor
motorways in these files, so for them the table adds nothing until built-up areas come from elsewhere. "Exactly the general limit" never proves that nobody set it. "Set" is only as good as the source's word: England's towns and villages (208 of the 970 km)
have 30 mph only where there are street lights, and Japan's 60 holds on roads with a center line, which was assumed.

Between the two lists of numbers one real difference was found: this table had 90 outside built-up areas for Brussels, where the limit is 70; corrected. France and Victoria are only in `areas/general_limits.csv`; its 5 km/h for Norway's home zones has no source here.

## Prior art and licenses

An open table with statute references exists already, for speed limits: the page "Default speed limits" of the OpenStreetMap wiki, and the JSON made from it in
[osm-legal-default-speeds](https://github.com/westnordost/osm-legal-default-speeds) (code BSD-3-Clause, data CC BY-SA 2.0). Its version of 2026-02-04 covers
158 countries with 242 places. **Nothing here is copied from it.** It was used to count places and to find disagreements; no value was changed to match it. This table differs in
that every row has the law's words, the date of reading, and whether the number binds without a sign.

| Source | What it is | Use here |
|---|---|---|
| OSM wiki and osm-legal-default-speeds | speed only, with references; share-alike | finding disagreements |
| Wikipedia, "Speed limits by country" and others | share-alike | not used |
| WHO, Global status report on road safety 2023 | country answers on urban, rural and motorway limits; CC BY-NC-SA 3.0 IGO (license from search results, not opened) | not used |
| IIHS, "Maximum posted speed limits" | highest posted limits by state, not defaults; no statutes; IIHS copyright | not used |
| NHTSA, "Summary of State Speed Laws" | 12th edition, 2013, with statutes; no newer one found | not used, too old |
| FHWA, traffic-law database for automated driving | prototype; repository archived, no license | not used |

No open table with references was found for the other topics (turn on red, priority, vehicle sizes), after a short search. 
## May the words be reused?

`law_sites.csv` has one row for each of 370 sites, also those that were closed or gave nothing; 160 of them stand behind rows: who runs it, what its terms or the country's law say about reuse and about programs, with the decisive words and their address. It is a reading, not legal advice.

| `reuse` | Sites with rows | Rows of both tables | Meaning |
|---|---|---|---|
| `free_by_law` | 74 | 2,040 | official texts have no copyright there: US statutes and bills by the Supreme Court's ruling in Georgia v. Public.Resource.Org, elsewhere by the copyright act |
| `open_license` | 15 | 656 | an open license or a like permission: Britain, Ontario, Queensland, South Australia, Tasmania, Ireland, Austria, the Netherlands and others; name the source |
| `unclear` | 48 | 1,087 | no terms found, or they could not be read. Many are official law sites, whose texts copyright often leaves free; nobody has looked that up for the countries of the expansion |
| `restricted` | 14 | 244 | the owner claims rights: agency and city pages, a publisher's copy of the South African regulations, the Portuguese road safety authority, the sites of Nova Scotia, Newfoundland and the Northwest Territories (no commercial use). We publish numbers, sections, links and at most 15 words |
| `terms_not_read` | 9 | 147 | left out of the public copy: the terms could not be opened by a program (Slovakia, Luxembourg, Denmark: 101 rows), or they were read and speak against it (6 sites of the populous countries, 46 rows; `basis` opens with "held back"). `check.py --public <folder>` writes both tables without these rows; use it for anything public |

**Before anything is published, a person should go through [TERMS_TO_READ.md](TERMS_TO_READ.md)**, the open sites with the most rows first.

**Whose refusal counts for whom.** One office is the office that publishes the site, by its own imprint; `owner` names it. Its refusal holds for all its sites. It does not hold for another office of the same state, unless the terms say that they
speak for all its services, as those of Western Australia do. So Ireland's statute book (Office of the Attorney General) is used though www.gov.ie refused.

Some free texts come with wishes (Spain and Italy: name the source, say that the text is not the authentic one). One site, michigan.gov, forbids programs in its terms though its robots.txt does not say so; what came from there was
taken out, and the reader stays away from it. Later sites whose terms or robots.txt forbid programs were left the same way. For most sites no word about programs was found, which often means that no terms page could be read.
