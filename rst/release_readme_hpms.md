## Two years of HPMS

`us_fhwa_hpms_2025` and `us_fhwa_hpms_2024` are two years of one federal table of the USA. `hpms_years.csv` says for each type of data, state and road class which year goes first, which one fills the gaps, and why. `none` means that the
other year is not to be relied on there: do not use it. In every other state take 2025. The totals in `README.md` follow this rule, and the last query there does too.

- **Puerto Rico** is not in `us_fhwa_hpms_2025` or `us_fhwa_hpms_2025_attributes` here, with any value: the lines agree with OpenStreetMap's, 83% of the km that can be tested within 3 cm, and it is not clear which license holds.
- **Missouri and Maine** have no limits in `us_fhwa_hpms_2025` here. In Missouri the values do not seem to belong to their roads, and in Maine the state's own posted limits agree with 2024 where the years differ. Take 2024 for both.
- **Limits of Wisconsin's principal arterials and of its freeways other than Interstates** are not in `us_fhwa_hpms_2025` here, because where the years differ the state's own 911 road data mostly agree with 2024. Take 2024 for both.
- **Interstates without a number:** in Alaska and Hawaii none has one in `routes`, and in Minnesota 9% of their length has none; the name can have it (`H-1`, `35W`). On the other side of divided roads (`road_type` = `non_inventory_direction`) it is missing in Minnesota, Wyoming, the District of Columbia, Arizona and a few other states. In California some are `405` and not `I-405`. `functional_class` = `interstate` finds them all.
- All other tables have every row of the publisher that has a value, so apply the rule before you use both years.

The query leaves a row out if its middle lies in a row of the year that goes first, by route and milepoint. Some routes got another name between the years, which the query cannot see: {{renumbered}} km of limits then come from both years.
The totals count them once, because there the position was compared too.

