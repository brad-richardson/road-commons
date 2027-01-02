# Is a road built-up? A test for four countries

The flag `differs_from_general_limit` says today: the value is none of the country's general limits. It cannot see 50 outside a town or 80 inside one. If a source says what is built-up **in the sense of the traffic law**, it could.
This folder tests that. It changes no converted table and no flag.

## Sources

| Country | Legal built-up areas | License | State |
|---|---|---|---|
| Netherlands | WKD "Komgrenzen" (file 002-KOM_BORDEN, monthly, 18 MB): stretches of road sections inside built-up areas "in the sense of the road traffic act"; drawn from the areas of the topographic register, which "in general" agree with the signs H1 and H2, says the manual (chapter 10) | no restrictions, public domain mark | used |
| Finland | none as a layer. Digiroad has the town signs E22 and E23 as points: 4,956 | CC BY 4.0 | used, by splitting the network at the signs |
| Sweden | NVDB "Tättbebyggt område": "traffic rule on built-up areas, made by regulation", from the municipalities' decisions | CC0 1.0 | **needs a person**: Lastkajen asks for an account (package 10084, or the county files, folder 5254) |
| Norway | none found: the road database has no such object, and its sign "Tettbygd strøk" was withdrawn from the catalogue; one is left in the whole register | | not possible this way |

Not used: statistical urban areas (Statistics Finland, Statistics Norway, SCB, CBS), and the Finnish road register's "land use" layer, which speaks of planned and statistical areas.

`prepare.py` makes the inputs from the downloads, `netherlands.py` and `finland.py` the kilometers and the pieces to draw from, `last_signs.py` the draw. Inputs for the Netherlands: files 002-KOM_BORDEN and 034-WEG_CATV2 of the WKD of 2026-12-01, and the sign register of the NDW (CC0) of 2026-12-23.

## The test, written before the draw (2026-12-23)

**Population:** km of road where the source's limit has basis unknown, today's flag is not set, and the limit is not the general one for that kind of road and side of the town border.
Netherlands: 4,904 km; inside 50, outside 80, expressways 100, motorways 130; 15 (home zones) left out. Finland: roads of municipalities within 1 km of a town sign along the network, 234 km; inside 50, outside 80; 20 left out.
Farther from a sign the Finnish split is wrong too often to be tried: on state roads, where the register tells, 49 of 11,438 km called inside were inside.

**Draw:** 100 places in each country, a random metre each, every metre with the same chance, seed 20261223.

**Real** means: an authority set this limit for this place, so that it is not the general limit there. The evidence must come from neither of the two files compared: the signs of the NDW's register (Netherlands), the speed signs C32 and C34 (Finland).
For each place the signs that a driver passes last on each way in are listed, up to 3 km along the roads (5 km on motorways and expressways): speed limit and its end, zone and its end, town and its end, motorway or expressway and its end.

| Verdict | When |
|---|---|
| real | the last sign on the nearest way in is a speed limit or zone with the source's value |
| border off | the last sign is a town sign that puts the place on the other side than the file does, and the source's value is the general limit of that side |
| kind of road | the place is on a motorway or expressway that was not known as one, or the other way round |
| error | the last sign gives another limit than the source |
| undecided | no such sign in reach, or the ways in contradict each other and reading the list does not settle it |

**The bar: the flag may be used in a country if at least 95 of the 100 are real.** Undecided counts as not real. If a country fails, a part of it (one kind of road, one value) may be proposed only after a new draw of 100 from that part, with the same bar.

## A second draw, for Dutch motorways only: rule written before the draw (2026-12-23)

The first Dutch draw failed (below). Among its 100 places the motorways did best, so they get the new draw that the rule asks for.

**Population:** the pieces of the first population that the publisher's file of road kinds calls motorway (`autosnelweg`): 1,821 km. **Draw:** 100 places, same method, seed 20261224.
**Evidence:** the same signs, but the walk stays on motorway sections, up to 10 km, because the file has no driving direction and the first walk went backwards up exits. Both ways along the road are walked; signs for the other direction do not count.
**Real:** the last limit sign on the nearest way in that has one gives the source's value, alone or together with another value on the same post (then one of the two holds by the hour). Another value: error. No limit sign in reach: undecided, which counts as not real. No reading by eye this time.
**The bar:** 95 of 100, as before.

## Results: no draw reached the bar

| Draw | Population | Real | Border off | Kind of road | Error | Undecided |
|---|---:|---:|---:|---:|---:|---:|
| Netherlands, all roads (`places_nl.csv`) | 4,904 km | **49** | 19 | 1 | 1 | 30 |
| Netherlands, motorways only (`places_nl_motorways.csv`) | 1,821 km | **91** | | | 9 | 0 |
| Finland, municipal roads within 1 km of a town sign (`places_fi.csv`) | 234 km | **34** | 3 | | 2 | 61 |

How the verdicts were made: the two Dutch lists differ. The first was read by eye by one reader (an AI agent), who also looked at the ways in after the nearest; no second reader checked it. The second was decided by the rule alone. Finland was decided by the rule alone; another limit met last on another road was counted as undecided there.
Counting every Finnish place where any listed way in has the source's value gives 64, still far below 95.

The first Dutch draw by kind of road:

| Kind, limit | Places | Real | Border off | Other |
|---|---:|---:|---:|---:|
| motorway, 100 or 80 | 40 | 32 | 0 | 8 |
| expressway, 80 or 50 | 13 | 10 | 0 | 3 |
| other, 50 outside | 39 | 6 | 15 | 18 |
| other, 80 inside | 6 | 1 | 4 | 1 |
| other, 100 outside | 2 | 0 | 0 | 2 |

What this says:
- Dutch "50 outside" (2,373 km, half of the first population) is mostly not shown to be a set limit: 6 of 39 were, and 15 of 39 lie on the town side of a sign, so 50 is the general limit there.
- Dutch motorways come close. The 9 errors are places where the nearest sign shows another value. The walk knows no driving direction, so some may be signs of an exit or the other roadway; that was not looked into, and they count as not real.
- In Finland 41 of the 100 nearest signs say only "town ends", with no sign for 50 after it. The register of signs may lack some, or the limit in the file may be wrong; these data do not tell which.

## Kilometers, Netherlands

Basis unknown, limits without conditions, sections with a row for each direction counted once. `netherlands.py` prints this.

| Road | km | Exactly general | 15 | Another | Of these, not flagged today |
|---|---:|---:|---:|---:|---:|
| all | 142,562 | 29,165 | 2,164 | 111,233 | 4,904 |
| other, inside | 71,369 | 15,980 | 1,941 | 53,447 | 189 |
| other, outside | 66,365 | 10,974 | 223 | 55,168 | 2,438 |
| motorway | 2,523 | 545 | 0 | 1,979 | 1,821 |
| expressway | 2,305 | 1,666 | 0 | 639 | 455 |

## Kilometers, Finland

Without Åland. Municipal roads only: today's flag is used on no others.

| Sign within | Side | km | Exactly general | 20 | Another | Of these, not flagged today |
|---|---|---:|---:|---:|---:|---:|
| 1 km | inside | 6,516 | 1,093 | 42 | 5,381 | 2 |
| 1 km | outside | 1,186 | 29 | 10 | 1,147 | 232 |
| 1 to 5 km | inside | 13,731 | 1,527 | 139 | 12,065 | 7 |
| 1 to 5 km | outside | 4,012 | 14 | 36 | 3,962 | 588 |
| farther | inside | 2,207 | 341 | 12 | 1,854 | 10 |
| farther | outside | 2,704 | 18 | 11 | 2,675 | 450 |

The split against the state register, km right of km called so: within 1 km, inside 276 of 290 and outside 247 of 275; 1 to 5 km, inside 228 of 815 and outside 2,263 of 2,309; farther, inside 49 of 11,438 and outside 27,032 of 27,120.

## Proposal

Leave `differs_from_general_limit` as it is in both countries. Do not try further cuts of the same Dutch data until one passes: with enough draws one would by luck.
- **Sweden** is the one worth doing next: its layer is made from the decisions themselves. It needs the download.
- **Dutch motorways** could be tried again with a walk that knows the driving direction. That would be a new rule and needs a new draw.
- **The Dutch sign register** (CC0) could say directly which limits are signed. As it was the evidence here, it would need other evidence for its own test.
