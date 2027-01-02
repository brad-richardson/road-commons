# Coverage

How much of the world the catalogue can cover, what to convert next, and whom to ask. Figures are from 2026-12-21; the plan for each area is in `areas/*.yaml`.

**Short answer.** Measured km of open, real speed limits reach 6.0% of the world's listed road length, and 6.2% with estimates. Official traffic volumes reach 8.7%, and 8.7% with estimates. If every open question were answered with yes and the logins opened, that would be 7.5% (9.0% with estimates) for limits and 10.1% (10.6%) for volumes. These figures are what is open to take, not what is converted: `rst/README.md` lists that.

## How to read the figures

- **Real** limits are set or posted by the road authority (468,585 km of the measured total) or come from a source that does not tell posted from statutory ones (2,067,980 km). Limits filled in by road class or area, and routing speeds, stand in the *default or modelled* column.
- **Set by inference** (class `inferred`): of the 2,067,980 km not told apart, 246,932 km have a value that is no general limit there (`areas/general_limits.csv`, flag `differs_from_general_limit`), so somebody must have set it: NL 106,222, SE 76,796, FI 26,039, NO 19,374, AU-VIC 15,830, FR 1,080, IT 579, GB-ENG 419, BE-BRU 286, DE-HH 137, DE-BW 60, RE 49, ES 37, CH-UR 22, BE-WAL 2. The publisher does not say so. Without the flag a limit may still be set.
- **May be the general limit** (class `default`, so not among the real ones): 673,770 km have the value that the law gives such a road where nobody set another one, and nothing says for the single road whether somebody did (flags `general_limit_likely` and `may_be_general_limit`): SE 562,460, US-NC 74,383, US-LA 21,752, US-AZ 7,095, US-OK 5,348, FR 2,196, US-WV 536. Some of them are on a sign. Of the US limits, about 389,000 km may be only the state's general rule for that kind of road; the data does not say which ones are posted. These (HPMS 2025 and 2024) are among the real ones all the same.
- **Official** volumes are counted, factored or estimated by the road authority; most sources do not say which for each row. Volumes from a traffic model, assumed by class, or given to a group of roads have their own column. HPMS 2025 has a volume on 2,547,149 km (without 33,852 km in Puerto Rico, whose lines are OpenStreetMap's), of which 358,991 stand there (rows for the other side of divided roads and for unbuilt roads, 30,906 km more, do not count, as for limits); HPMS 2024 adds 437,840 km in six states, of which 371,319 stand there. That those were given to a group is inferred from the values (one value on at least ten roads of a class in a county, `rst/grouped.py`); HPMS does not say so.
- **Method letters**: no letter is measured (summed from the source); `s` sampled (mean length of a sample times the row count); `e` extrapolated; `r` read in a report; `g` guess; `l` length of the roads that signs or stations stand on, which never counts towards a share. The methods are never added up without showing each.
- **Share** gives the measured km first, then the km with estimates. Each country is capped at 100%, because sources draw divided roads as two lines and some count both directions.
- **Overlap**: each road counts once per theme. One source is the base for an area; the others count only their km beyond it. In US states that is the source's km minus what HPMS has there, which assumes HPMS lies inside it. Where the overlap was not measured, the full km count and are an upper bound (`overlap` is `unknown` in `areas/coverage.csv`): 44,981 km of the US figures.
- **More after an answer or a login** adds roads that no open source has. It leaves out sources whose terms forbid redistribution.
- **Road totals** (`areas/road_totals.csv`) are from the CIA World Factbook, the copy of 2024-12-26, each with its own year; many have none. The current Factbook no longer has the figure. Eight totals come from Wikipedia's list instead, because the Factbook's leaves out local or private roads: Spain, Italy, Thailand, Malaysia, Turkey, Finland, Sweden, Peru. The countries add up to 42.3 million km; Wikipedia's own world figure is 64.7 million, so every world share here could be about a third lower. National definitions differ, and Portugal and South Korea list only part of their roads.
- "yes, km unknown" means open data on points or sections without a length.

## World coverage

<!-- coverage tables: made by areas/coverage.py, do not edit -->

| Continent | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| North America | 8,558,151 | 1,414,835 + 330 s | 17% | 1,255,894 | 346,256 + 504,294 s; default or modelled 1,162 + 174,264 s | 2,400,594 | 28% | 772,566 | 125,275 + 130,959 s |
| South America | 3,095,481 | 4,138 + 16,324 l | <1% | 6,106 | 5,005 s | 547 | <1% |  | 66,595 + 37,605 s |
| Europe | 8,288,969 | 555,550 | 7% | 851,851 | 205,482 + 1,030 s; default or modelled 48,147 | 647,614 + 2,034 e + 989 r | 8% | 19,390 | 93,454 + 3,824 r; default or modelled 15,368 |
| Africa | 3,129,225 |  |  |  | 1,900; default or modelled 33,324 | 211,908 | 7% | 79,390 | 49,057 |
| Asia | 18,162,054 | 221,119 | 1% |  | 109,020 | 244,392 | 1% |  | 232,339 + 41,200 e + 3,020 r + 20,596 l |
| Oceania | 1,020,019 | 340,923 + 32,743 l + 95,000 g | 33%, 43% with estimates | 270,705 | default or modelled 1,102 | 162,354 | 16% |  | 43,278 |
| **World** | 42,253,899 | 2,536,565 + 330 s + 49,067 l + 95,000 g | **6.0%, 6.2% with estimates** | 2,384,556 | 662,658 + 510,329 s; default or modelled 83,735 + 174,264 s | 3,667,409 + 2,034 e + 989 r | **8.7%, 8.7% with estimates** | 871,346 | 609,998 + 168,564 s + 41,200 e + 6,844 r + 20,596 l; default or modelled 15,368 |

Open but share-alike, so not republished (DECISIONS.md, 3), and not in the tables: United States limits `us_co_cdot_highways` 6,573; Dominican Republic volumes `do_mopc_toll_traffic` yes, km unknown; Colombia limits `co_bogota_street_regulated_speed` 5,062; Spain volumes `es_clm_aforos` 8,327 r; France volumes `fr_doubs_comptages` yes, km unknown; France limits `fr_rennes_vitesse` 3,489; France limits `fr_rennes_vitesse` 378.

Held for a decision, and not in the tables: United States limits `us_ak_akdot_speed_limit` 7,055; United States limits `us_ak_akdot_speed_limit` 5,905; United States limits `us_ut_ugrc_roads` 7,038; United States limits `us_ut_ugrc_roads` 168,281; United States limits `us_prince_georges_county_md_streets` 7,620; United States limits `us_mi_mdot_speed_limits` 10,600; United States limits `us_tn_ng911_centerlines` 14,923; United States limits `us_tn_ng911_centerlines` 67,694; United States limits `us_chesterfield_county_va_roads` 2,503; United States limits `us_newport_news_va_streets` 328; United States limits `us_newport_news_va_streets` 858; United States limits `us_bend_or_streets` 82; United States limits `us_bend_or_streets` 675; United States limits `us_pittsburgh_pa_streets` 3; United States limits `us_pittsburgh_pa_streets` 300; United States limits `us_santa_clara_city_ca_streets` 642; United States limits `us_santa_clara_city_ca_streets` 50; United States limits `us_anaheim_ca_streets` 202; United States limits `us_anaheim_ca_streets` 806; United States limits `us_springfield_mo_streets` 5,431; United States limits `us_springfield_mo_streets` 2,735; United States limits `us_greenville_county_sc_roads` 6,861 s; Canada limits `ca_ab_lethbridge_streets` 801 s; Brazil volumes `br_dnit_vmda_modelled` 162,751; Switzerland limits `ch_be_bern_hoechstgeschwindigkeit` 386; Switzerland limits `ch_ge_limitations_vitesse` yes, km unknown; Switzerland volumes `ch_astra_verkehrszaehlung` yes, km unknown; Cyprus limits `cy_dromos_speed_limits` yes, km unknown; New Zealand volumes `nz_auckland_traffic_counts` 7,874; India limits `in_goa_gazette_nh_speed_limits` 251; Israel limits `il_tel_aviv_speed_limits` 672; Malaysia limits `my_expressway_speed_limit_orders` 458; Malaysia limits `my_federal_roads_speed_limit_orders_west` 219; Malaysia limits `my_federal_roads_speed_limit_orders_sarawak` 67; Malaysia limits `my_federal_roads_speed_limit_orders_sabah` 23; South Korea limits `kr_police_expressway_limits` yes, km unknown.

### By country

**North America**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| United States | 6,586,610 (no year) | 995,485 | 15% | 579,572 | 341,900 + 463,283 s; default or modelled 174,264 s | 2,283,074 | 35% | 770,431 | 120,700 + 71,400 s |
| Canada | 1,042,300 (no year) | 418,744 + 330 s | 40% | 248,652 | 41,011 s | 64,672 | 6% | 2,135 | 59,559 s |
| Mexico | 704,884 (no year) | 606 | <1% | 427,670 | default or modelled 1,162 | 52,848 | 7% |  |  |
| Jamaica | 25,595 (2017) |  |  |  | 4,356 |  |  |  | 4,575 |
| Dominican Republic | 19,705 (no year) |  |  |  |  |  |  |  |  |
| 28 others | 179,057 |  |  |  |  |  |  |  |  |

**South America**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Brazil | 2,000,000 (no year) | 4,138 + 16,324 l | <1% | 6,106 | 5,005 s | 547 | <1% |  | 37,605 s |
| Argentina | 240,000 (no year) |  |  |  |  | yes, km unknown |  |  | 38,126 |
| Colombia | 206,102 (2022) |  |  |  |  |  |  |  | 16,770 |
| Peru | 175,589 (no year) | yes, km unknown |  |  |  |  |  |  |  |
| Chile | 77,801 (2016) |  |  |  |  |  |  |  | 2,941 |
| Ecuador | 43,950 (no year) |  |  |  |  |  |  |  | 8,758 |
| 7 others | 352,039 |  |  |  |  |  |  |  |  |

**Europe**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| France | 1,090,059 (2022) | 38,996 | 4% | 2,769 |  | 59,731 + 2,034 e | 5%, 6% with estimates | 350 | 2,439 |
| Germany | 830,000 (no year) | 9,620 | 1% |  |  | 126,825 | 15% | 2,785 |  |
| Spain | 683,175 (2020) | 1,782 | <1% | 172 | 124,380 | 46,249 | 7% |  | 13,201 |
| Sweden | 573,134 (2016) | 86,934 | 15% | 562,460 |  | 106,209 | 19% |  |  |
| Italy | 487,700 (2007) | 1,403 | <1% |  |  | yes, km unknown |  | 15,366 |  |
| Finland | 454,000 (2019) | 112,881 | 25% | 42,344 |  | 80,450 | 18% |  |  |
| Poland | 427,580 (2022) |  |  |  |  | 20,712 | 5% |  | 27,676 |
| United Kingdom | 416,461 (2022) | 8,358 | 2% |  | 39,920 | 51,534 | 12% |  | default or modelled 2,739 |
| Ukraine | 169,694 (no year) |  |  |  |  | 989 r | <1% estimated |  |  |
| Netherlands | 139,027 (2022) | 152,734 | 100% |  |  | 7,300 | 5% |  |  |
| Czechia | 129,418 (2022) |  |  |  | 224 | 379 | <1% |  | 666 |
| Austria | 126,233 (2022) | 14,666 | 12% | 44,650 |  | 6,272 | 5% |  |  |
| Belgium | 118,414 (no year) | 30,110 | 25% | 39,538 |  | 6,982 | 6% |  |  |
| Greece | 117,000 (2018) |  |  |  |  | yes, km unknown |  | yes, km unknown |  |
| Ireland | 102,227 (2022) | 806 | <1% | 17 | 2,577 + 1,030 s | yes, km unknown |  |  |  |
| Norway | 95,120 (2022) | 92,847 | 98% | 156,709 |  | 59,727 | 63% |  |  |
| Estonia | 89,382 (2022) |  |  |  | 3,382; default or modelled 14,397 |  |  | 602 | 16,717 |
| Romania | 85,387 (2022) |  |  |  | 5,251 |  |  |  | 3,869 |
| Lithuania | 83,821 (2022) |  |  |  | 21,095 | 21,066 | 25% |  |  |
| Switzerland | 83,131 (2022) | 2,213 | 3% |  | 1,392 | 2,598 | 3% |  | 1,011; default or modelled 843 |
| Denmark | 73,591 (2022) | 1,627 | 2% | 3,192 | 6,319; default or modelled 33,750 | yes, km unknown |  |  | 19,184 |
| Latvia | 57,972 (2022) |  |  |  |  | 17,343 | 30% |  |  |
| Slovakia | 45,106 (2022) |  |  |  |  | 11,939 | 26% |  |  |
| Serbia | 45,022 (2022) |  |  |  |  |  |  |  | 8,691 |
| Slovenia | 38,125 (2022) |  |  |  |  | 6,604 | 17% |  |  |
| Croatia | 26,958 (2022) |  |  |  |  | 4,838 | 18% |  |  |
| Cyprus | 13,027 (2022) |  |  |  |  | yes, km unknown |  |  |  |
| Iceland | 12,905 (2021) | 183 | 1% |  |  | 10,299 | 80% |  |  |
| Portugal | 11,217 (2022) |  |  |  |  |  |  |  | default or modelled 11,786 |
| Bosnia and Herzegovina | 8,619 (2022) |  |  |  |  |  |  |  | 3,824 r |
| Malta | 2,855 (2021) |  |  |  |  |  |  | 287 |  |
| Luxembourg | 2,746 (2022) |  |  |  | 130 | 557 | 20% |  |  |
| Faroe Islands | 960 (no year) | 390 | 41% |  |  |  |  |  |  |
| Jersey | 576 (2010) |  |  |  | 812 |  |  |  |  |
| 16 others | 1,648,327 |  |  |  |  |  |  |  |  |

**Africa**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| South Africa | 750,000 (no year) |  |  |  | 1,900; default or modelled 9,662 | 19,352 | 3% |  | 19,981 |
| Nigeria | 195,000 (no year) |  |  |  |  | 19,769 | 10% |  |  |
| Ethiopia | 180,000 (2023) |  |  |  |  | 5,139 | 3% |  |  |
| Kenya | 161,451 (no year) |  |  |  | default or modelled 23,662 | 25,384 | 16% |  |  |
| DRC | 152,373 (no year) |  |  |  |  | 323 | <1% |  |  |
| Tanzania | 145,203 (no year) |  |  |  |  | 9,872 | 7% |  |  |
| Mali | 139,107 (2014) |  |  |  |  | 10,840 | 8% |  |  |
| Zimbabwe | 97,267 (no year) |  |  |  |  | 12,014 | 12% |  |  |
| South Sudan | 90,200 (no year) |  |  |  |  |  |  | 11,210 |  |
| Côte d'Ivoire | 81,996 (no year) |  |  |  |  |  |  | 12,481 |  |
| Cameroon | 77,589 (no year) |  |  |  |  | 10,042 | 13% |  |  |
| Angola | 76,000 (no year) |  |  |  |  |  |  | 19,262 |  |
| Zambia | 67,671 (no year) |  |  |  |  | 2,970 | 4% |  |  |
| Morocco | 57,300 (2018) |  |  |  |  |  |  |  | 29,076 |
| Namibia | 48,875 (no year) |  |  |  |  | 15,416 | 32% |  |  |
| Guinea | 44,301 (no year) |  |  |  |  | 5,596 | 13% |  |  |
| Botswana | 31,747 (no year) |  |  |  |  | 4,034 | 13% |  |  |
| Madagascar | 31,640 (2017) |  |  |  |  | 13,117 | 41% |  |  |
| Mozambique | 30,562 (no year) |  |  |  |  |  |  | 5,712 |  |
| Sudan | 30,000 (no year) |  |  |  |  |  |  | 24,032 |  |
| Congo (Brazzaville) | 23,324 (no year) |  |  |  |  | 95 | <1% |  |  |
| Uganda | 20,544 (no year) |  |  |  |  | 3,225 | 16% |  |  |
| Niger | 18,949 (no year) |  |  |  |  | 8,466 | 45% |  |  |
| Senegal | 16,665 (no year) |  |  |  |  | 6,598 | 40% |  |  |
| Benin | 16,000 (2018) |  |  |  |  | 3,561 | 22% |  |  |
| Eritrea | 16,000 (2018) |  |  |  |  |  |  | 4,358 |  |
| Malawi | 15,451 (no year) |  |  |  |  | 10,081 | 65% |  |  |
| Burkina Faso | 15,304 (2017) |  |  |  |  | 6,384 | 42% |  |  |
| Gabon | 14,300 (no year) |  |  |  |  | 5,254 | 37% |  |  |
| Mauritania | 12,253 (no year) |  |  |  |  | 861 | 7% |  |  |
| Burundi | 12,000 (no year) |  |  |  |  | 948 | 8% |  |  |
| Sierra Leone | 11,701 (no year) |  |  |  |  | 2,863 | 24% |  |  |
| Liberia | 10,600 (no year) |  |  |  |  |  |  | 2,335 |  |
| Togo | 9,951 (no year) |  |  |  |  | 2,349 | 24% |  |  |
| Rwanda | 7,797 (no year) |  |  |  |  | 907 | 12% |  |  |
| Lesotho | 6,906 (no year) |  |  |  |  | 2,812 | 41% |  |  |
| Eswatini | 4,594 (no year) |  |  |  |  | 2,929 | 64% |  |  |
| The Gambia | 2,977 (no year) |  |  |  |  | 707 | 24% |  |  |
| 17 others | 405,627 |  |  |  |  |  |  |  |  |

**Asia**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| India | 6,371,847 (2021) |  |  |  |  |  |  |  | 115,984 |
| Japan | 1,218,772 (no year) | 218,728 | 18% |  |  | 191,491 | 16% |  |  |
| Thailand | 702,989 (2020) |  |  |  |  | 47,578 | 7% |  | 34,988 |
| Malaysia | 589,320 (2025) |  |  |  |  |  |  |  | yes, km unknown |
| Indonesia | 496,607 (no year) |  |  |  |  |  |  |  | 46,211 + 41,200 e + 3,020 r |
| Turkey | 438,633 (2024) |  |  |  |  |  |  |  | 30,608 |
| Bangladesh | 369,105 (no year) |  |  |  |  |  |  |  | 20,596 l |
| Sri Lanka | 114,093 (no year) | 1,759 | 2% |  |  |  |  |  |  |
| South Korea | 100,428 (no year) |  |  |  | 108,150 | yes, km unknown |  |  | 4,392 |
| Cambodia | 61,810 (no year) |  |  |  |  |  |  |  | 156 |
| Taiwan | 43,206 (no year) | 632 | 1% |  |  | 5,323 | 12% |  |  |
| Israel | 20,391 (no year) |  |  |  |  | yes, km unknown |  |  |  |
| Hong Kong | 2,193 (no year) |  |  |  | 870 |  |  |  | yes, km unknown |
| 39 others | 7,632,660 |  |  |  |  |  |  |  |  |

**Oceania**

| Country | Roads, km | Limits, real, open | Share | Limits, only default or modelled, open | Limits, more after an answer or a login | Volumes, official, open | Share | Volumes, only modelled, open | Volumes, more after an answer or a login |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Australia | 873,573 (no year) | 340,103 + 32,743 l | 39% | 260,924 |  | 80,612 | 9% |  | 43,278 |
| New Zealand | 94,000 (no year) | 95,000 g | 100% estimated |  |  | 81,742 | 87% |  |  |
| New Caledonia | 5,622 (2006) | 820 | 15% | 9,781 |  | yes, km unknown |  |  |  |
| Guam | 1,045 (2008) |  |  |  | default or modelled 1,102 |  |  |  |  |
| 19 others | 45,779 |  |  |  |  |  |  |  |  |

<!-- end of coverage tables -->

Modelled volumes for whole continents are not in the tables: `global_eth_aadt_extraurban` (7,250,674 km worldwide outside towns, 2015) and `global_nilu_europe_adt` (7,173,788 km in Europe). Both are derived from OpenStreetMap, so share-alike, and useful only as a labelled fallback.

## Surface, lanes and width

Unlike the tables above, this one counts what is converted, measured on the lines themselves by `areas/attribute_measure.py` (its rows: `areas/attributes.csv`). Each road counts once: a source adds only the km that no source before it has within 25 m (40 m on motorways and divided roads) in the same direction, and the two sides of a divided road are one road. Ferries, unbuilt roads, footpaths and cycleways are out, as in the edition, and so are values flagged as doubtful. A width that the publisher gives only as a class, such as "3.5 to 7 m", has its own column and counts where no open source has the width in meters. A source that holds only tracks and minor roads (Czechia's) is named below the table and in no figure. The shares use the same listed road length as above. To renew it: `python areas/attribute_measure.py US-MA NL` for the places that changed (without a name: all), then `python areas/coverage.py --write`.

<!-- attribute tables: made by areas/coverage.py, do not edit -->

| Continent | Roads, km | Surface, real, open | Surface, share | Surface, only filled in by a rule, open | Lanes, real, open | Lanes, share | Lanes, only filled in by a rule, open | Width, real, open | Width, share | Width, only filled in by a rule, open | Width, only as a class, open |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| North America | 8,558,151 | 4,769,167 | 51% | 208,788 | 3,085,482 | 36% | 3,238,208 | 361,477 | 4% |  |  |
| South America | 3,095,481 | 155,964 | 5% | 2,637 | 23,092 | <1% |  |  |  |  |  |
| Europe | 8,288,969 | 2,923,023 | 27% | 749,901 | 1,723,478 | 18% | 865,412 | 1,741,090 | 19% | 1,529,942 | 185,738 |
| Africa | 3,129,225 | 536,823 | 17% | 80,252 |  |  |  | 65,063 | 2% |  |  |
| Asia | 18,162,054 | 706 | <1% |  | 206,792 | 1% | 306 | 206,298 | 1% | 228 |  |
| Oceania | 1,020,019 | 1,085,326 | 95% | 1,186,902 | 709,634 | 70% | 1,992 | 102,517 | 10% |  |  |
| **World** | 42,253,899 | 9,471,009 | **19.6%** | 2,228,480 | 5,748,478 | **13.1%** | 4,105,918 | 2,476,445 | **5.5%** | 1,530,170 | 185,738 |

- **Filled in by a rule**: surface 2,228,480 km, lanes 4,105,918 km, width 1,530,170 km. One value on 99% of a road class in an area, the publisher's own default, or a rule that its figures show (two lanes on Germany's undivided roads, also where they are 3 m wide). It may be right, but nobody can tell, so it is in no share.
- **Lanes only where there is one**: New South Wales and the Australian Capital Territory give a number only for roads of one lane; 560,818 km of the real lanes are such. For wider roads there is no number, so an average or a map of them would mislead.
- **Width only as a class**: 185,738 km, such as "3.5 to 7 m", where no source has a width in meters. In no share.
- **Ramps** are in no figure above: surface 31,618 km, lanes 84,946 km, width 16,639 km.
- **Only tracks and minor roads**, in no figure above: Czechia surface 78,901 km (`cz_cuzk_zabaged_roads`). Nothing there on the numbered roads and the streets.
- **Shares that are too high**: some sources hold tracks and private roads that the listed length leaves out. Of all the roads of our sources there, a real value stands on: Australia (surface 45%, lanes 33%, width <1% of 2,171,454 km); France (surface 100%, lanes 76%, width 16% of 1,687,166 km); Mexico (surface 100%, lanes 35% of 1,023,688 km); Austria (surface 15%, lanes 11%, width 76% of 328,653 km); Norway (surface 24%, lanes 4%, width 24% of 248,609 km); Canada (surface 95%, lanes 49%, width <1% of 1,185,175 km); Sweden (surface 35%, lanes 2%, width 46% of 649,030 km); Belgium (surface 100%, lanes 12%, width 73% of 165,292 km); Finland (surface 23%, lanes 16%, width 16% of 489,646 km); Netherlands (surface 31%, lanes 20%, width 87% of 162,880 km); Portugal (lanes 100% of 25,116 km); Luxembourg (surface 100%, lanes 54%, width 0 of 16,410 km); Iceland (surface 100% of 24,541 km); Lithuania (surface 94%, width 100% of 90,527 km); New Caledonia (surface 100%, lanes <1% of 10,579 km); French Polynesia (surface 100% of 5,054 km); Faroe Islands (surface 100%, lanes 0 of 1,233 km). Counted so, the world's shares would be surface 18.1%, lanes 10.9%, width 4.9%.
- Open but share-alike, so not republished (DECISIONS.md, 3); km beyond the open real values: United States `us_co_cdot_local_roads_attributes` surface 100,776, lanes 108,555, width 108,717; Colombia `co_bogota_calzada` surface 7,149, width 7,130; Colombia `co_bogota_street_regulated_speed_attributes` lanes 7,661; Argentina `ar_salta_provincial_roads` surface 5,661; Colombia `co_bogota_carriageway_width` width 5,475; United States `us_co_cdot_highways_attributes` surface 4,402, lanes 31; Argentina `ar_pergamino_streets` surface 2,776, width 537; Colombia `co_casanare_roads` surface 3,015.
- Held for a decision; km beyond the open real values: Japan `jp_mlit_n13_roads` width 1,939,073; United States `us_ut_ugrc_roads_attributes` surface 82,860, lanes 885; Germany `de_ni_basis_dlm` lanes 71,519, width 10; Germany `de_bb_basis_dlm` surface 964, lanes 5,133, width 11,831; Spain `es_ic_eiel` surface 4,727, width 6,154; United States `us_tn_ng911_centerlines` lanes 6,935; Brazil `br_bh_pavement` surface 4,930; United States `us_pittsburgh_pa_streets` lanes 1,243; United States `us_newport_news_va_streets` lanes 819.

### Surface, lanes and width by country

| Country | Roads, km | Surface, real, open | Surface, share | Surface, only filled in by a rule, open | Lanes, real, open | Lanes, share | Lanes, only filled in by a rule, open | Width, real, open | Width, share | Width, only filled in by a rule, open | Width, only as a class, open |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| United States | 6,586,610 | 2,575,382 | 39% | 154,915 | 2,139,792 | 32% | 2,438,359 | 357,193 | 5% |  |  |
| Canada | 1,042,300 | 1,131,302 | 100% | 53,873 | 584,257 | 56% | 593,945 | 4,284 | <1% |  |  |
| Mexico | 704,884 | 1,023,688 | 100% |  | 361,433 | 51% | 205,904 |  |  |  |  |
| Nicaragua | 24,033 | 24,387 | 100% |  |  |  |  |  |  |  |  |
| Guatemala | 17,440 | 14,408 | 83% |  |  |  |  |  |  |  |  |
| Brazil | 2,000,000 | 38,135 | 2% |  | 10,307 | <1% |  |  |  |  |  |
| Argentina | 240,000 | 92,758 | 39% |  |  |  |  |  |  |  |  |
| Peru | 175,589 | 25,071 | 14% | 2,637 | 12,785 | 7% |  |  |  |  |  |
| France | 1,090,059 | 1,687,166 | 100% |  | 1,289,125 | 100% | 45 | 268,162 | 25% | 1,020,452 |  |
| Germany | 830,000 | 117,125 | 14% | 39,292 | 154,853 | 19% | 375,324 | 296,851 | 36% | 148 |  |
| Spain | 683,175 | 2,289 | <1% | 126,755 | 32,757 | 5% | 17,760 | 35,021 | 5% | 17,986 |  |
| Sweden | 573,134 | 226,999 | 40% | 422,031 | 13,786 | 2% | 92,056 | 297,466 | 52% |  |  |
| Italy | 487,700 | 112,736 | 23% | 35,069 |  |  |  | 916 | <1% |  | 94,103 |
| Finland | 454,000 | 112,965 | 25% |  | 78,590 | 17% | 1,707 | 78,799 | 17% | 410,847 |  |
| Poland | 427,580 | 217 | <1% |  |  |  |  |  |  |  |  |
| United Kingdom | 416,461 |  |  |  | 9,712 | 2% |  |  |  |  |  |
| Netherlands | 139,027 | 49,992 | 36% | 112,888 | 32,940 | 24% |  | 140,918 | 100% |  | 5,175 |
| Czechia | 129,418 | 3,204 | 2% |  |  |  |  |  |  |  |  |
| Austria | 126,233 | 48,092 | 38% |  | 35,386 | 28% | 129,771 | 248,144 | 100% | 80,509 |  |
| Belgium | 118,414 | 165,292 | 100% |  | 19,717 | 17% | 14 | 120,789 | 100% |  |  |
| Ireland | 102,227 |  |  |  | 4,069 | 4% |  | 2,222 | 2% |  |  |
| Norway | 95,120 | 60,884 | 64% |  | 10,665 | 11% | 237,944 | 60,762 | 64% |  |  |
| Estonia | 89,382 | 88,525 | 99% |  |  |  |  | 81,292 | 91% |  |  |
| Lithuania | 83,821 | 85,538 | 100% |  |  |  |  | 90,527 | 100% |  |  |
| Switzerland | 83,131 | 79,697 | 96% |  |  |  |  |  |  |  | 77,687 |
| Denmark | 73,591 | 35,764 | 49% |  |  |  |  |  |  |  |  |
| Slovakia | 45,106 | 4,354 | 10% | 13,866 | 7,943 | 18% | 10,310 | 19,221 | 43% |  |  |
| Iceland | 12,905 | 24,541 | 100% |  |  |  |  |  |  |  |  |
| Portugal | 11,217 |  |  |  | 25,116 | 100% |  |  |  |  |  |
| Luxembourg | 2,746 | 16,410 | 100% |  | 8,819 | 100% | 57 |  |  |  | 8,773 |
| Faroe Islands | 960 | 1,233 | 100% |  |  |  | 424 |  |  |  |  |
| South Africa | 750,000 | 135,575 | 18% | 18,825 |  |  |  |  |  |  |  |
| Nigeria | 195,000 | 19,768 | 10% |  |  |  |  | 17,818 | 9% |  |  |
| Ethiopia | 180,000 | 5,139 | 3% |  |  |  |  |  |  |  |  |
| Kenya | 161,451 | 56,144 | 35% |  |  |  |  |  |  |  |  |
| DRC | 152,373 | 33,804 | 22% |  |  |  |  |  |  |  |  |
| Tanzania | 145,203 | 9,870 | 7% |  |  |  |  |  |  |  |  |
| Mali | 139,107 | 33,995 | 24% |  |  |  |  |  |  |  |  |
| Zimbabwe | 97,267 | 6,748 | 7% | 5,265 |  |  |  |  |  |  |  |
| South Sudan | 90,200 |  |  | 11,210 |  |  |  |  |  |  |  |
| Côte d'Ivoire | 81,996 | 13,352 | 16% | 12,184 |  |  |  |  |  |  |  |
| Cameroon | 77,589 | 23,534 | 30% |  |  |  |  |  |  |  |  |
| Angola | 76,000 | 19,254 | 25% |  |  |  |  |  |  |  |  |
| Zambia | 67,671 |  |  | 2,966 |  |  |  | 2,966 | 4% |  |  |
| Ghana | 65,725 | 13,660 | 21% |  |  |  |  | 12,431 | 19% |  |  |
| Namibia | 48,875 | 15,438 | 32% |  |  |  |  | 10,860 | 22% |  |  |
| Guinea | 44,301 | 6,302 | 14% |  |  |  |  |  |  |  |  |
| Botswana | 31,747 |  |  | 3,995 |  |  |  |  |  |  |  |
| Madagascar | 31,640 | 22,425 | 71% |  |  |  |  | 7,812 | 25% |  |  |
| Mozambique | 30,562 | 5,816 | 19% |  |  |  |  |  |  |  |  |
| Sudan | 30,000 | 5,743 | 19% | 18,289 |  |  |  |  |  |  |  |
| Congo (Brazzaville) | 23,324 | 7,970 | 34% |  |  |  |  |  |  |  |  |
| Uganda | 20,544 |  |  | 2,963 |  |  |  | 3,225 | 16% |  |  |
| Niger | 18,949 | 13,399 | 71% |  |  |  |  |  |  |  |  |
| Senegal | 16,665 | 15,672 | 94% |  |  |  |  |  |  |  |  |
| Benin | 16,000 | 15,085 | 94% |  |  |  |  |  |  |  |  |
| Eritrea | 16,000 | 4,358 | 27% |  |  |  |  | 4,358 | 27% |  |  |
| Malawi | 15,451 | 10,110 | 65% |  |  |  |  |  |  |  |  |
| Burkina Faso | 15,304 | 6,703 | 44% |  |  |  |  |  |  |  |  |
| Gabon | 14,300 | 5,366 | 38% |  |  |  |  |  |  |  |  |
| Mauritania | 12,253 | 12,410 | 100% |  |  |  |  |  |  |  |  |
| Burundi | 12,000 | 2,964 | 25% | 1,110 |  |  |  |  |  |  |  |
| Sierra Leone | 11,701 | 4,012 | 34% | 353 |  |  |  |  |  |  |  |
| Liberia | 10,600 | 2,379 | 22% |  |  |  |  |  |  |  |  |
| Togo | 9,951 | 3,149 | 32% |  |  |  |  |  |  |  |  |
| Rwanda | 7,797 |  |  | 1,059 |  |  |  |  |  |  |  |
| Lesotho | 6,906 | 2,812 | 41% |  |  |  |  | 2,812 | 41% |  |  |
| Eswatini | 4,594 | 3,113 | 68% | 1,186 |  |  |  | 2,781 | 61% |  |  |
| The Gambia | 2,977 | 754 | 25% | 847 |  |  |  |  |  |  |  |
| Japan | 1,218,772 |  |  |  | 195,537 | 16% | 306 | 195,246 | 16% | 228 |  |
| Thailand | 702,989 | 706 | <1% |  | 203 | <1% |  |  |  |  |  |
| Taiwan | 43,206 |  |  |  | 11,052 | 26% |  | 11,052 | 26% |  |  |
| Australia | 873,573 | 986,912 | 100% | 1,184,542 | 709,612 | 81% | 1,967 | 12,459 | 1% |  |  |
| New Zealand | 94,000 | 82,814 | 88% | 2,327 |  |  |  | 90,058 | 96% |  |  |
| New Caledonia | 5,622 | 10,546 | 100% | 33 | 22 | <1% | 25 |  |  |  |  |
| French Polynesia | 2,590 | 5,054 | 100% |  |  |  |  |  |  |  |  |

### Surface, lanes and width by US state

Road length of the states: FHWA, Highway Statistics 2022, table HM-20 (`handback/us-local-states.csv`). Puerto Rico is empty because the lines of its HPMS table are OpenStreetMap's, whose license is not that of the table (`rst/release_known.yaml`).

| State | Roads, km | Surface, real, open | Surface, share | Surface, only filled in by a rule, open | Lanes, real, open | Lanes, share | Lanes, only filled in by a rule, open | Width, real, open | Width, share | Width, only filled in by a rule, open | Width, only as a class, open |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Texas | 520,404 | 39,657 | 8% |  | 146,050 | 28% | 366 | 599 | <1% |  |  |
| California | 293,066 | 102,946 | 35% | 7,613 | 96,653 | 33% | 194,367 |  |  |  |  |
| Illinois | 234,980 | 58,641 | 25% |  | 56,161 | 24% |  |  |  |  |  |
| Minnesota | 230,485 | 93,077 | 40% | yes, km unknown | 69,502 | 30% | 160,245 |  |  |  |  |
| Kansas | 223,717 | 23,282 | 10% |  | 56,366 | 25% |  |  |  |  |  |
| Missouri | 213,475 | 52,886 | 25% | 229 | 49,920 | 23% |  |  |  |  |  |
| Georgia | 202,394 | 36,390 | 18% | 11,067 | 52,030 | 26% | 152,506 | 426 | <1% |  |  |
| Florida | 199,264 | 35,411 | 18% |  | 61,475 | 31% |  | 1,862 | <1% |  |  |
| Ohio | 197,763 | 12,695 | 6% | 12,662 | 208,631 | 100% |  |  |  |  |  |
| Michigan | 196,401 | 117,148 | 60% |  | 28,292 | 14% | 166,978 |  |  |  |  |
| Pennsylvania | 196,155 | 14,130 | 7% |  | 46,278 | 24% | 148,578 |  |  |  |  |
| Wisconsin | 186,306 | 18,637 | 10% | 625 | 46,580 | 25% |  |  |  |  |  |
| Oklahoma | 185,767 | 186,004 | 100% |  | 52,301 | 28% | 136,399 |  |  |  |  |
| Iowa | 185,026 | 185,131 | 100% |  | 17,566 | 9% | 166,671 |  |  |  |  |
| New York | 184,148 | 26,492 | 14% | 18,905 | 172,924 | 94% | 15,341 |  |  |  |  |
| North Carolina | 174,268 | 50,813 | 29% |  | 38,296 | 22% | 93,932 | 620 | <1% |  |  |
| Arkansas | 159,465 | 163,249 | 100% |  | 36,677 | 23% | 284 |  |  |  |  |
| Alabama | 158,733 | 21,412 | 13% | 273 | 43,181 | 27% | 116,848 |  |  |  |  |
| Indiana | 156,412 | 142,502 | 91% | 219 | 39,118 | 25% | 117,810 | 386 | <1% |  |  |
| Tennessee | 155,150 | 9,953 | 6% | 169 | 155,402 | 100% | 77 | 153,786 | 99% |  |  |
| Nebraska | 153,776 | 147,416 | 96% |  | 14,222 | 9% | 135,773 |  |  |  |  |
| Colorado | 144,118 | 38,688 | 27% |  | 28,442 | 20% |  |  |  |  |  |
| North Dakota | 142,292 | 20,790 | 15% |  | 10,647 | 7% | 131,829 |  |  |  |  |
| South Dakota | 131,554 | 137,826 | 100% |  | 113,033 | 86% | 20,096 | 133,531 | 100% |  |  |
| Kentucky | 128,273 | 112,652 | 88% | 27,261 | 24,120 | 19% | 22,878 |  |  |  |  |
| Washington | 127,956 | 43,157 | 34% |  | 15,963 | 12% | 30,485 | 5,423 | 4% |  |  |
| Oregon | 127,373 | 108,779 | 85% | 5,430 | 16,354 | 13% | 30,397 |  |  |  |  |
| Mississippi | 125,112 | 10,649 | 9% |  | 35,701 | 29% | 90,553 |  |  |  |  |
| South Carolina | 124,254 | 7,755 | 6% | 1,168 | 34,150 | 27% | 90,010 |  |  |  |  |
| Virginia | 121,518 | 90,374 | 74% | 15,999 | 43,459 | 36% | 76,922 |  |  |  |  |
| Arizona | 119,907 | 61,154 | 51% |  | 32,405 | 27% |  |  |  |  |  |
| Montana | 119,899 | 37,535 | 31% | 6,325 | 11,876 | 10% | 11,778 |  |  |  |  |
| New Mexico | 116,132 | 27,736 | 24% | 14,451 | 20,043 | 17% | 102,757 |  |  |  |  |
| Louisiana | 106,144 | 32,458 | 31% |  | 23,816 | 22% | 83,924 |  |  |  |  |
| Idaho | 94,031 | 50,800 | 54% |  | 8,080 | 9% | 16,912 |  |  |  |  |
| Utah | 78,871 | 54,935 | 70% | 958 | 15,219 | 19% | 8,107 |  |  |  |  |
| Nevada | 76,199 | 19,124 | 25% |  | 12,836 | 17% | 3,655 |  |  |  |  |
| West Virginia | 62,512 | 25,354 | 41% | 13,183 | 6,641 | 11% | 49,488 |  |  |  |  |
| New Jersey | 62,415 | 17,558 | 28% |  | 17,595 | 28% |  |  |  |  |  |
| Massachusetts | 59,222 | 53,318 | 90% | 5,509 | 64,072 | 100% |  | 58,725 | 99% |  |  |
| Maryland | 52,420 | 11,229 | 21% | 6 | 53,487 | 100% | 521 |  |  |  |  |
| Wyoming | 48,393 | 17,063 | 35% | 357 | 7,451 | 15% | 31,917 |  |  |  |  |
| Maine | 36,762 | 10,240 | 28% |  | 4,032 | 11% | 6,170 |  |  |  |  |
| Connecticut | 34,388 | 3,355 | 10% |  | 33,290 | 97% | 1,191 |  |  |  |  |
| Puerto Rico | 32,150 |  |  |  |  |  |  |  |  |  |  |
| Alaska | 28,384 | 24,108 | 85% | 2 | 4,767 | 17% | 2,580 |  |  |  |  |
| New Hampshire | 26,147 | 2,048 | 8% | 493 | 3,189 | 12% | 2,644 |  |  |  |  |
| Vermont | 22,890 | 5,962 | 26% | 1,987 | 1,330 | 6% | 5,040 |  |  |  |  |
| Delaware | 10,581 | 8,820 | 83% |  | 2,489 | 24% | 120 |  |  |  |  |
| Rhode Island | 10,511 | 1,718 | 16% | 8,889 | 3,171 | 30% | 7,444 |  |  |  |  |
| Hawaii | 7,281 | 1,597 | 22% | 1,135 | 2,673 | 37% | 4,766 |  |  |  |  |
| District of Columbia | 2,446 | 728 | 30% |  | 1,836 | 75% |  | 1,835 | 75% |  |  |

<!-- end of attribute tables -->

## What to convert next

Open sources that count in the tables above and have not been converted: first those without a pipeline, then those whose pipeline is ready and waits for its data. "New km" is what the source adds in the tables.

<!-- to convert: made by areas/coverage.py, do not edit -->

| Source | Country | Theme | New km | Remark |
|---|---|---|--:|---|
| `mx_inegi_rnc_routing_speed` | Mexico | limits | 427,523 | only default or modelled |
| `es_clm_aforos` | Spain | volumes | 8,327 r |  |
| `us_fort_worth_streets` | United States | limits | 5,502 | only default or modelled |
| `ua_restoration_intensity_2025` | Ukraine | volumes | 989 r |  |
| `ee_tartu_liikluskoormus` | Estonia | volumes | 602 | only default or modelled |
| `ca_ab_cochrane_roads` | Canada | limits | 330 s |  |

16 more have less than 300 km or no known length.

**Pipeline ready, waiting for its data.** Most need a person to download a file, because the host closes it to scripts (`areas/browser_pages.csv`); the first comment in each `pipelines/<source>.yaml` says what it waits for.

| Source | Country | Theme | New km | Remark |
|---|---|---|--:|---|
| `nz_nslr_speed_limit_zones` | New Zealand | limits | 95,000 g |  |
| `us_va_vgin_vdot_speed` | United States | volumes | 2,893 |  |
| `us_va_vgin_vdot_speed` | United States | limits | 1,608 |  |

0 more have less than 300 km or no known length.

<!-- end to convert -->

Sweden came in on 2026-12-22: `se_nvdb_hastighetsgrans` has 649,231 km, measured with each stretch once, not the 713,603 km of the publisher's report. About 86,900 km of them are not a general limit (the estimate was 126,000). `se_trafikverket_adt` has volumes for 106,209 km of state roads.

## Whom to ask

[AGENCIES.md](AGENCIES.md) has one entry for each agency whose data we cannot use yet, by km: what is missing, what stands in the way and what we would ask. Nobody has been contacted. The older table of this section is in [the archive](handback/archive/letters-2026-12/coverage-whom-to-ask.md).

## Blocked

| Source | Area | Km | Reason |
|---|---|--:|---|
| `us_tx_txdot_roadway_inventory`, `us_tx_txdot_speed_limits` | Texas, limits | about 114,300 | redistribution only with TxDOT's written consent; so also `us_tx_aadt` |
| `us_az_ng911_centerlines` | Arizona, limits | 65,900 | no changes without permission from the Arizona 9-1-1 Program |
| `us_la_dotd_speed_limits` | Louisiana, limits | 26,400 | "solely for internal use only"; its 142,263 sign points have no such text |
| `us_ok_odot_roadways`, `us_ok_aadt` | Oklahoma | 23,400 | "authorized reference purposes only" |
| `us_fairfax_roadways` | Fairfax, Virginia | 22,403, partly VDOT | internal or personal use |
| `hu_kozut_figyelemmel_kiseres_2025` | Hungary, volumes | 1,347 stations | written permission needed |
| `uk_basemap_speed_limits` | Great Britain, limits | all | sold |
| `in_esri_livingatlas_etc` | India | not measured | terms forbid export |
| `us_npmrds` | US, observed speeds | not measured | road agencies only |
| `global_uber_movement`, `us_uber_movement`, `global_utd19`, `global_iutf`, `global_who_gsrrs_speed_limits` and two more | several | | non-commercial |

**Out because of an indemnity**: `us_mi_mdot_speed_limits` (10,600 km of new limits). The terms ask the user to indemnify the State of Michigan without limit, and the owner decided on 2026-12-23 that such sources stay out ([SCHEMA.md](SCHEMA.md#which-licenses-count)). `us_mi_aadt` has the same terms and is not needed: HPMS 2024 has its local roads and HPMS 2025 the others.

**Share-alike**: 20 sources, marked `share_alike`, are not republished ([DECISIONS.md](DECISIONS.md), 3). The largest with real values is Colorado's `us_co_cdot_highways` (6,600 km); the rest are toll plazas, detectors, or derived from OpenStreetMap.

**Needs a login or another connection**: Slovenia's limits (`si_nap_tn_its`), Romania, Montenegro, Iran, Saudi Arabia, the Philippines and Nepal for volumes. Reasons are in `areas/`.

## Other attributes

Found on the way; every one is in `sources/side_finds.csv` with its size, link and licence as first read. None has had the second licence check, except where a source in the catalogue covers it.

| Attribute | Biggest open sets | Licence | Bigger or notable, not open yet |
|---|---|---|---|
| Stop signs | Japan: all police stop rules, about 1.2 million (0.8 to 1.6 million), extrapolated from six of 47 prefectures | open, the same files as the limits we already convert | Los Angeles 52,825; Statewide South Carolina 69,107; both unclear. Louisiana's 172,422 are all from Mapillary |
| Sign inventories | Flanders 1,698,425 signs; Norway 1,163,554 plates; Finland 598,037 | open (Flanders: tie between licence and layer not confirmed) | New York City 1,282,060 current records, Maryland 311,615, Austin 268,610, all unclear. The Dutch national file, terms not read |
| Crashes with coordinates | Toronto 841,092; New Zealand 709,289; Great Britain 100,927 in 2024, with the speed limit at the site | open | New York City 2,314,276 and Virginia 1,185,422, both unclear; Germany 273,007 in the 2025 file, licence not read |
| Bridge limits | US National Bridge Inventory: 624,193 bridges, 62,441 coded as posted for load (code meaning from memory), clearance below on 110,033 | open, public domain | Finland 7,230 weight and 5,802 height limits, open; Norway 4,849 height limits, open |
| Sidewalks | DeKalb County, Georgia: 186,192 lines | open, CC BY 4.0 | Southeast Michigan: 892,560 lines of sidewalk and crosswalk, unclear |
| Kerb ramps | none open among the big ones |  | New York City 217,679 and Virginia state roads 84,435, both unclear |

Official lists hold far more than OpenStreetMap where this was compared: Austin has 15,392 stop signs against 1,177 in OSM, New York 46,673 against 29,054. OSM can mark a four-way stop with one point, so the gap is smaller than it looks, and these are only a few large cities.

The best value is in national systems that hold many attributes in one format: Norway's NVDB (427 object types), Finland's Digiroad, Flanders' sign register, the Dutch NDW and Japan's JARTIC. All five are already in the catalogue, so these attributes could come along with the limits.

## What stands out

- **A few countries carry the total.** The US, Canada and Australia hold 70% of the measured open limits; with Japan, Finland and the Netherlands it is 92%. China, India and Russia are 30% of the world's roads, and we found no open limits in any of them. Several Chinese and Russian portals did not answer from here, so those two are not settled.
- **Terms are the bottleneck, not data.** 261 of 560 sources have unclear terms, more than the 260 that are open. For real limits, unanswered questions and one Swedish login hold 765,127 km measured plus 1,345,464 km estimated or read in a report, against 2,465,841 km measured and open today.
- **US 911 road files are the hidden limit sources.** States build street files for emergency calls, and many carry a speed limit on nearly every local road, where HPMS has almost none. Of the eight statewide ones found, only Virginia's is open; Arizona's forbids changes and six state no clear terms. Some fill in a default.
- **"Speed" often is not the limit.** Mexico's 954,850 km network and several US county files hold routing speeds. In Utah, 159,655 km say 25 mph. Look at the spread of values before believing a field name.
- **Africa has volumes but no limits.** One World Bank series covers 36 countries under an open licence, but its data is old: 1998 to 2008 where the metadata names a year, and six of the files count passenger car units instead of vehicles; seven more are unclear about it. Nothing newer was found open for a whole country.
- **Some countries are one step away.** Spain, Lithuania, Estonia and Denmark need one answer each.
- **Checking licences twice paid off.** The second reading changed 39 of the first catalogue's records: 17 lost their plain "open", among them Estonia, Hong Kong and Singapore, and 15 gained it, among them Flanders, Croatia and Sweden.
- **Open labels can hide closed data.** Virginia's road file is CC0, but one of its speed fields was built partly from Navteq (now HERE) data. A Zenodo label of CC BY sits on data derived from OpenStreetMap.

## Left out on purpose

| Source | Km | Reason |
|---|--:|---|
| `mx_inegi_rnc_routing_speed` | 954,850 | routing speeds, which INEGI says are not limits; counted as modelled, without tracks |
| `us_ut_ugrc_roads`, 25 mph rows | 159,655 | looks like a default on every local street |
| `us_ntad_north_american_roads`, Mexican rows | 139,297 | 50 or 60 km/h almost everywhere, 100 or more on 4 km in the whole country |
| `us_mi_aadt`, program LR | 136,247 | a few values repeated thousands of times |
| `us_ar_aadt`, beyond HPMS | 122,700 | a few values repeated thousands of times |
| `us_mt_transportation_framework` | 113,755 | routing speeds, not limits |
| `us_tn_aadt`, code 0 | 104,225 | commonest values are 0 to 7 vehicles a day |
| `us_nm_aadt`, source B | 89,267 | a few values repeated thousands of times |

`sources/local_layers.csv` lists 76 US county and city layers with a speed field, with the ones left out as routing speeds or defaults and why.

## Biggest areas with nothing usable

| Area | Limits | Volumes | How far it was searched |
|---|---|---|---|
| China | nothing | nothing | lightly: web, ArcGIS Online, GitHub; the national portal did not connect |
| India | nothing | national highways, unlabelled, terms unclear | data portals and map servers |
| Russia | nothing | nothing | not settled: five official sites did not answer |
| Ukraine, Belarus, Central Asia | nothing | nothing open | Ukraine's and Kyrgyzstan's portals searched, the others lightly |
| Vietnam | nothing by road; width, lanes, surface of 14,731 km in nine decisions, no lines | nothing | since 2026-12-23: the road administration's list of notices |
| Egypt | 20 named roads and links, five orders, no lines | nothing | the official gazette through an archive; order 123/2023 not found |
| Pakistan, Sri Lanka, Myanmar | nothing | nothing | ArcGIS Online and web; several portals did not answer |
| Indonesia, Thailand, Bangladesh, Turkey | nothing open | national, terms unclear | map servers and portals |
| Africa | Cape Town only, terms unclear | the World Bank series, old, and Limpopo, terms unclear | portals, map servers, World Bank |
| Mexico, Colombia | routing speeds or class values | Mexico open, Colombia unclear | portals and map servers |
| Germany, Spain, Italy | cities; Spain waits for an answer | yes | catalogue search |
| Great Britain | trunk roads of England, Edinburgh, and 30 mph areas of Wales | yes | the complete sets are commercial |
| British Columbia | 250 km in Vancouver | to 2010 | catalogue search |

## Records merged

| Kept | Merged into it | Why |
|---|---|---|
| `tr_kgm_state_road_panel` | global_research and e_c_asia, same id and same Zenodo record 24493448 | one record; the limit columns are back-calculated, so speed_limit is not listed as a kind; motorway coverage disagrees and is noted |
| `re_rn_speed_limits` | fr_la_reunion_rn_vitesse (w_europe) | same dataset id at the region and at a mirror, same rows and km; the region's own portal is kept |
| `kr_standard_node_link` | e_c_asia, same id as in the repo | the exploration measured or opened what the first record could not; its record replaces the old one |
| `tw_provincial_highway_speed_signs` | e_c_asia, same id as in the repo | the exploration measured or opened what the first record could not; its record replaces the old one |
| `hk_annual_traffic_census` | e_c_asia, same id as in the repo | the exploration measured or opened what the first record could not; its record replaces the old one |
| `th_drr_aadt` | s_se_asia, same id as in the repo | the exploration measured or opened what the first record could not; its record replaces the old one |
| `th_doh_highway_traffic` | s_se_asia, same id as in the repo | the exploration measured or opened what the first record could not; its record replaces the old one |
| `au_wa_legal_speed_limits` | au_wa_rivn_legal_speed_limit (na_oceania) | the same Main Roads data through a hosted copy that answers; the existing id is kept |
| `au_act_speed_zones` | au_act_speed_zones_2025 (na_oceania) | a newer edition of the same dataset; the existing id is kept and the 2020 edition is named in the notes |
| `uy_mtop_national_routes_tpda` | uy_mtop_tpda_lines (latam) | the same MTOP series, as lines and as spreadsheets; the existing id is kept |
| `jp_mlit_road_census_2021` | e_c_asia, same id as in the repo | the record measured by the pipeline is kept; the exploration's claims (lines on the web map, 129,903 km counted) are noted as not taken over |

Related records kept apart: the 2016 and 2017 Argentine counts (`ar_tmda_2016`, `ar_tmda_national_routes`; the 2017 lines repeat), Saskatchewan's own network and the National Road Network, New Brunswick's own network and the same, `us_va_vgin_vdot_speed` and `us_va_vdot_posted_speed_limits`, Ohio's inventory and its LBRS centerlines, and `il_count_sites_2018_on`, the site list that `il_vehicle_counts` wrongly pointed to. `areas/duplicates.yaml` lists the pairs that are one dataset.
