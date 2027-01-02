# How a rule becomes codes

Every speed row has codes for the kind of road (`situation`), the vehicle, the conditions and how the number binds (`applies`). Two readers must come to the same codes, so
these rules say which word wins. They are final since 2026-12-22. The words themselves are in `vocabulary.csv`. **Code what the law's words ask for, not what the lawmaker probably meant.** Where two readings
are left, the more literal one wins.

## situation

Take the first line that fits.

1. **An act or a spot**: `overtaking`, `stopped_vehicle` (passing any stopped school bus, tram, emergency, service or vending vehicle, or a school bus about to stop), `railway_crossing`, `obstructed_junction`,
   `curve_or_crest`, `bridge`, `tunnel`, `toll_booth`, `parking`, `beach`, `beach_road`, `work_zone`.
2. **A zone**: `school_zone` (also a school crossing), `playground_zone`, `park` (a road in a public park, or what the law calls a park zone), `living_street`, `pedestrian_street`, `zone_30`, `bicycle_street`, `alley`.
3. **A motorway**: interstate, freeway, turnpike, limited-access or controlled-access highway. `motorway_rural` or `motorway_urban` only if the law itself says outside
   or inside an urban area. A toll road is one only if the words also say one of these; else it is `other`. A rule for "freeways or expressways" together, or with both side by side, is one motorway rule. So is one for interstates and parkways.
   `expressway`: the law says expressway, super-two, or a road for motor vehicles only that is not a motorway (Kraftfahrstraße, motortrafikled, strada extraurbana principale). "Partial or no control of access" is neither: see line 6.
4. **Inside a built-up area** (urban district, municipality, thickly settled district, place-name sign): `business_district`, `residence_district`; `built_up` for the main number of the town,
   also if some streets are excepted; `built_up_divided` for several lanes or a divider; `built_up_other` if the rule is only for one kind of street or part of the town (arterial or non-arterial streets, bus routes, houses along a certain length of road, only the local streets). A count of driveways and side roads without a word on a town is `other`. A suburban, urban or rural residence district is `residence_district`.
5. **The surface or the paint**: `unpaved`, `no_centerline`, `narrow_road` (narrow, winding).
6. **Lanes or a divider**: `rural_divided`, `rural_multilane`, `rural_undivided` only if the words also say outside built-up areas, outside municipalities, or "in other locations" after the law's
   own districts. If the words ask only how the road is built, it is `divided_any`, `multilane_any`, `undivided_any`. Divided wins over the number of lanes.
   If the words say both how the road is built and whose it is, or name it, this line still comes first.
7. **Whose road it is**: `state_highway` (also a U.S. route), `county_road` (county, township, town or other local road, "highways under the jurisdiction of local authorities", "not part of the state system", "not numbered by the state"), if the words
   name the owner or the system. The owner wins over "outside a district".
8. **Outside built-up areas**, nothing more: `rural`.
9. `general`: the law's fallback ("in other locations", "on any highway") and every limit of a vehicle class that names no kind of road. "Any highway other than an interstate" is `general` too.
10. `other`: nothing above fits.

- **Business and residence district in one sentence** make two codes. So do an urban area and a rural one, or a motorway and another road.
- `curve_or_crest` needs a curve or a crest in the words; "where the view is obstructed" alone is `other`.
- **Definitions decide**, also over a heading, if they stand on the cited page. An "expressway" that is defined there as a divided road with crossings at grade is a divided road (line 6). A heading that only sorts the rules ("outside urban districts") does not make an
  interstate `motorway_rural`.
- **In the row of a city** (the column `city` is filled; the District of Columbia is a division, not a city), the number for all its streets is `built_up` (a limit of a vehicle class stays `general`), and `conditions` is `any`, not `named_place`.
- **Weather, light and hours** are `conditions`, not a situation: the situation is then the road, or `general`.
- **A rule for roads, counties or cities that it names** gets the plain word for that road (Interstate 465: `motorway`; State Route 1: `state_highway`) and `conditions = named_place`. "Outside" named counties is `named_place` too. A place that is only described, not named, is not. If the words do not say what kind of road or whose road a named road is, it is `general`.

`situation_class` is the coarse group of the word. It is looked up in `vocabulary.csv`, never chosen.

## vehicle

- `all`: vehicle, motor vehicle, person, driver; "all other vehicles", whatever is left over; and **"motor vehicle over X tons"** without a word on goods, with the weight in its column. If the law names no vehicle, `all`.
- **A list of classes** gives each class that is named its own code, even if the list is long. A class that is only implied ("other uses") gets none. If it says "cars and all other vehicles up to 3.5 t", that is `car`.
  A row that has one of the named classes is right; the others have rows of their own.
- `truck`: goods vehicle, truck, "vehicle not designed for passengers". `truck_trailer`: truck tractor (alone too), tractor and semitrailer, goods vehicle with a trailer, "combination of vehicles". `car_trailer`: a car or light vehicle with a trailer.
  A rule for any vehicle with a trailer makes two codes, `car_trailer` and `truck_trailer`; so does "vehicles in combination". The weight columns hold the weight of the vehicle or of the whole combination; a trailer's own weight stands in `situation_law`.
- `house_trailer`: what US laws call house trailer, mobile or manufactured home, in tow.
- `tractor`: farm, forestry, industrial or road tractor, with or without trailers, and implements of husbandry. Other working machines, tracked and military vehicles: `other`.
- `moped`: moped, motorized bicycle, motor-driven cycle, motor scooter with a seat. A scooter without a word on a seat, a golf car, a low-speed or all-terrain vehicle: `other`. A pedal-assist bicycle: `bicycle`.
- `bus`: every bus that is not a school bus. `school_bus`: also a vehicle that carries children to school or activities. `bus_standing`: with standing passengers.
- A bus, motorcycle, motor home or tractor keeps its own word when it pulls a trailer.
- **What narrows a class.** Size, weight, axles, engine, and equipment (belts, brakes, springs, lamps, speed rating) do not: a bus without belts is `bus`, a motorcycle up to 250 cc `motorcycle`; `situation_law` says the rest. But a truck, a combination or a
  trailer that the words narrow by **what it carries, what it is used for or how its body is built** is `other`, so that nobody takes its number for the whole class: trash trucks, trucks that carry persons, pole transporters, farm trailers behind trucks,
  tank trailers, tow trucks, a vehicle that tows a broken-down one. The words below go before that.
- `hazmat`: dangerous goods, explosives. `solid_tires`: solid rubber, cushion or metal tires. `oversize`: moves only by a permit for size or weight.

## conditions

One word; the most particular one. `children`: only while children are present, at school hours, or in the hours posted for a school. `named_place` as above. `day`, `night` as the law says; fixed clock times that are neither are `other`.
`workers`: only while people work there. A permit, a vehicle's equipment, a rule for signs or an ordinance is not a condition. Nor is anything that
only says where or when an authority may act, that a use is banned in the dark or in bad weather, that children ride in a school bus, or that the lights of a stopped vehicle or of a sign are on.
`other`: any further thing that must be so on the day, and that situation, vehicle and weight do not say already: the kind of trip, a motor in use, a posted limit of at least X, a period of reduced loads.

## applies

- `without_sign`: holds with no sign and no order for that road. A place-name sign, a motorway sign or a sign for another limit does not count as "a sign".
- `needs_sign`: the law fixes the number, but it holds only where a sign or beacon stands, or where an authority has adopted that very number for the road. Zones that exist only by their own sign (30 zone, pedestrian zone,
  home zone, bicycle street, school zone marked by signs) belong here. So does "the department may set 70" when 70 is the only number.
- `cap_for_posting` and `floor_for_posting`: the authority has a choice, and this is the highest or the lowest number it may take. A list ("80, 90, 100 or 110") makes both codes.
- Words decide between them: "not more than", "not exceeding", "up to", "maximum of", "as high as" make a cap; "a limit of 70", "shall be 65 where posted", "may increase the limit to 65" name one number and are `needs_sign`.
- If the law gives no number and leaves it to the authority, `limit` is empty and `applies` is `needs_sign`. If it lifts a limit, `without_sign`.
- If one number binds without a sign in one part of a sentence (when passing a school building) and with a sign in another (in a school zone), it is `without_sign`.
- An order to put up signs, without a word that the number fails when they are missing, does not make `needs_sign`.
- If a law voids limits that are not posted, its numbers are `needs_sign`.

## The number

The number of the law, in its unit. If the section only refers to a number that stands elsewhere, `section` names both places. An allowance ("10 miles per hour over the limit while passing") is added to the law's own number for that road; if the law has no own number for it, `limit` is the allowance and `situation_law` says so.
Walking pace has no number.

## Points settled after the last test

The judges of the last test found these open. They were settled on 2026-12-22, before any row of the expansion was coded a second time; none changes a word above.

- If a law has no main number for the town and gives each kind of street its own (Brazil, Spain), each is `built_up_other`; streets with several lanes or a divider stay `built_up_divided`.
- A fallback that names no kind of road is `general`, also if the whole set of rules holds only on the land of one agency (state parks and forests); `situation_law` says whose.
- A country that is named (England) is not a road, county or city: no `named_place`.
- A class that the words define only by pointing to another section is coded from what that section says.

Settled on 2026-12-23, after the second coding of the expansion showed the gaps and before a judge ruled on it. They follow what the table did already.

- If the sentence itself (not a heading) says "outside built-up areas" and then lists motorways, the motorway is `motorway_rural` (Spain, Belgium, Poland).
- "On any other length of road" after a rule for built-up areas is a fallback: `general`.
- Paths for walkers or cyclists, play streets, speed humps, yards, ice roads and driving between lanes have no word: `other`. A yard or path that the words place in a town is `built_up_other`. A street closed for school hours is `school_zone`.
- "Motor vehicle up to X tons" is `all` with its weight, like "over X tons"; so is a heavy motor vehicle "except cars" or "except buses".
- A trailer for which no towing vehicle is named gets both trailer codes; a farm trailer is then `other`.
- Snow chains and studded tires are the one piece of equipment that is a condition: `chains`.
- A motorway and a road for motor vehicles only, named in one phrase, are one `motorway` rule. If the place has a number of its own for that second road, a row for `expressway` beside it is allowed (Austria, Switzerland, Poland, Kosovo, Bulgaria).
- A higher number that signs may allow on town roads fit for it is `built_up_other`. `solid_tires` goes before `tractor` if the words name the missing air tires.
- Classes named by driving-licence category are coded from the law's own definition: A `motorcycle`, AM `moped`, D `bus`; B, C1 and C are defined by weight and seats and not by goods, so they are `all` with their weight; B with a trailer `car_trailer`, C and C1 with a trailer `truck_trailer`.
- A ban ("forbidden on motorways") in a table of limits is not a limit and has no row.
- `named_place` goes before `children` and before a condition on the posted limit.
- A road or a zone that exists only by its own sign needs one: `needs_sign`, also a tunnel or a customs stop "signed as such". An order to put up signs, without more, still does not.
- "Less than X" as the most an authority may set is a cap with the number X; `notes` says that X itself is not allowed.
- A road listed by name in a regulation has its number by law: `without_sign`, unless the law says that it holds only once signs stand.

Settled on 2026-12-23, before the test of the expansion was drawn. An earlier judge had found these open; each follows what most of the table did already.

- Rank words alone (national, regional, secondary, local road), without an owner or a numbered system, are `rural` outside built-up areas. `state_highway` for a national road and `county_road` for a regional or local one are allowed (Ireland, Kosovo). If the words add one lane each way,
  it is `rural_undivided`.
- "Conditions set by the minister", without saying which, are `other`.
- A goods vehicle with a trailer is `truck_trailer`, also a light one.
- A class that the words give only by contrast ("in all other cases" after one for air tires) keeps its own word; `solid_tires` needs words on the tires.

Found open by the judges of that test and settled after it; no row changed.

- A motorway or expressway that is known by its own sign (Latvia's sign 552) is `without_sign`, by the first rule on `applies`. "Exists only by its own sign" is for zones and streets.
- A motor vehicle that the words describe by its low top speed is `other`.
- Trailers that stand beside motor vehicles in one phrase, without a towing vehicle, get both trailer codes too.

## What the codes cannot say

Some laws make finer classes than these words (seven kinds of tractor in Finland). `ambiguous = yes` is computed for every row whose codes are the same as those of another row of the place with a different number. Such a row can be used only
by somebody who reads `situation_law`.
