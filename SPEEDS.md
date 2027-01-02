# Measured driving speeds

Searched on 2026-12-22. All sources with licence sentence, address and counts: [sources/measured_speeds.csv](sources/measured_speeds.csv). The four held sources have their speeds in `extra`; the others are not converted.

**Two large sources for country roads are already here: Japan and Denmark.** Open speeds on US country roads barely exist: agencies publish
them, but without a licence. New York State alone has 7,802 rural places, so a few letters would close the gap.

## The ten best with an open licence

| # | Source | Places | On country roads | Limit beside it | State |
|--:|---|--:|---|---|---|
| 1 | Japan, road census 2021: mean travel speed, stops included | 86,604 sections, 152,238 km | 44,553 (51%): rural, at most 2 lanes | yes | held |
| 2 | Denmark, Mastra: mean, 15th and 85th percentile | 33,311 | 9,371 (28%): municipal roads, limit 60 to 90 | yes, at 31,921 | held |
| 3 | Finland, Fintraffic: every vehicle, since December 2021 | 508 stations | not measured; 132 stations are not on class 1 main roads | join Digiroad | new |
| 4 | Castile and León: mean, 2010 to 2025 | 821 sections with their own station | 799 (97%): regional roads, no dual carriageway | no | held |
| 5 | France, radar cars: every vehicle met | 12.8 million rows for 2023 | 90% of the rows have a limit of 80 or 90 | yes | file of 2023 held, not converted |
| 6 | Logan, Queensland: mean, 85th percentile | 2,769 counts | 325 (12%): limit 80 to 100 | yes, on most | new |
| 7 | Victoria, state sensors: 5 km/h classes every 15 minutes | 51 | about 44, by name | join the state's zones | new |
| 8 | Nova Scotia: 85th percentile, 2005 to 2025 | 140 sections | 98 (70%): off the 100-series highways | no | held, 639 of 676 speeds |
| 9 | Alpes-Maritimes: 85th percentile, mean | 731 | not measured; departmental roads only | no | new |
| 10 | Wyoming, radar study: free-flowing vehicles | at least 34, on 6 stretches | all, two-lane, limit 70 mph | in the report | new; look at the licence page once |

"Country road" is measured differently in each source, so do not add the numbers up. Towns on the way are not taken out in 4 and 8.

## Worth a letter: open to read, no licence

| Source | Places | On country roads |
|---|--:|--:|
| New York State DOT, counts of 2010 to 2019 | 23,162 | 7,802 |
| Pennington County, South Dakota | 457 | 201 with a limit of 50 mph |
| Klamath County, Oregon | 198 | 118 with a limit of 55 mph |
| Brooke-Hancock-Jefferson, West Virginia and Ohio | 622 | 189 on county and township roads |
| Strathcona County, Alberta; the county has an open licence, this layer does not name it | 1,466 | 945 outside the main town |
| Idaho DOT, permanent counters, yearly PDFs, "All Rights Reserved" | 148 | 93, without interstates |
| South Africa, national roads, on a private firm's server | 3,069 sections | 1,426 with two lanes |

New York shows why this matters. With the same 55 mph limit, the median of the mean speeds on rural roads is 54.6 mph on minor arterials,
52.0 on major collectors, 47.2 on minor collectors and 38.0 on local roads.

## Not usable, though labelled open

An open licence on bought data does not count here. Speeds for every road section, with percentiles, are nearly always bought.

- **Louisville, "Jefferson Speed Weekday" (CC0):** almost certainly HERE. The layer names no source, but the city's plan says "Speed data
  obtained from HERE data" for the hours 6 am to 8 pm, and a third of the values are exact averages of 14 numbers.
- **England, National Highways and DfT:** bought from Inrix and Ctrack, says GOV.UK.
- **Spain, state roads:** source not stated; most values lie close to 77 or 114 km/h, as if set by road type.
- **NPMRDS (USA):** for road agencies only.

**Rule:** we also do not learn a factor from files without a license, New York State's included, unless the owner of this project says otherwise.

## Before converting

- Japan: keep only sections with source code 1 and a probe count, as counted above. The rest may hold values of 2015, when 19% of the length was
  bought data.
- France: the speed includes "la marge technique", and the PDF beside the files does not say how large it is or whether it was taken off. A large one
  probably was not: the mean at limits of 80 and 90 is 77.2 km/h, and the road safety observatory (ONISR) measured 76.8 for cars by day in 2023.
- Castile and León: use the 821 sections with a station. The other 153 have speeds of unknown origin.
- The present speed table (Seoul) holds a mean only. It needs percentiles, number of vehicles, days, the limit at the site, and whether the
  value is a spot speed or a travel speed with stops. Japan is the second kind, all others above are the first.
- An 85th percentile alone (Nova Scotia) needs its own factor.
