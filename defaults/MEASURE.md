# How the table is measured

## The last test

Written and committed before the draw. The bar is the one of the earlier samples, 98%; it was not lowered after they missed it. This is the last sample, whatever comes out.

- **What it covers**: the pilot, the first 65 places. The other 41 have their own test (next section).
- **What is sampled**: 150 speed rows with `status = official`, drawn by `last_sample.py` with the seed 20261226. Left out are all rows that were in one of the four earlier samples, and all rows that share place, section and number with one (`sampled.csv`).
- **What the judges see**: the row (number, unit, situation, vehicle with weights, conditions, `applies`), the law's text around the quoted words, `CODING.md` and `vocabulary.csv`. They may read the whole page. They do not see `situation_law`, our notes, our name for the
  sample, or each other's rulings.
- **Planted errors**: 20 more rows, also official and never sampled, get one false code or number each and are mixed in. The judges know that some rows are false, not which or how many. These rows do not count for the bar; they show how many errors a judge finds.
- **Who rules**: two judges rule on every row, each alone. Where they differ on number, situation or vehicle, a third rules, who sees both rulings without knowing whose they are. None of the three has worked on the table before, as author, reader, reviser or judge.
- **A row is right** if by the law and by `CODING.md` three things are right: the number with its unit, `situation`, and the vehicle class with its weight. If a section names several classes or kinds of road, a row that has one of them is right.
  A judge may say `allowed` if the rules truly leave two words open.
- **Pass**: 147 of 150 or more, `allowed` counted as right. The number of `allowed` rows and the result with them counted as wrong are reported beside it.
- **What 150 rows can show** (95% interval, Clopper-Pearson): 147 right mean 94.3 to 99.6%; 150 right 97.6 to 100%.
- The ruling counts as first given. Faults found are corrected afterwards, and the score is not raised for that.

**Result, 2026-12-22**: 149 of 150 right, passed. `allowed`: 2 rows (both `situation`); with them as wrong 147. Number right in 150, situation in 147 and allowed in 2, vehicle in 150, conditions in 148 and allowed in 1, `applies` in 150. The two judges differed on
none of the 150 rows; on one planted row they did, and the third ruled. Each found 20 of 20 planted errors. The one wrong row: a fallback limit for state land in Wisconsin, filed as `other`, is `general`.

## The test of the expansion

Written and committed on 2026-12-23, before the draw. The expansion had been coded twice (next section), but the last test does not cover it. This one covers its `official` rows and nothing else.

- **What is sampled**: 150 speed rows with `status = official` from the expansion, drawn by `last_sample.py draw-expansion` with the seed 20261227: the rows in random order, each taken unless its place already has 8. So places with few rows weigh more than their share, and the result is not the
  share of right rows in the whole expansion. Rows whose law's text may not be kept would be left out and counted.
- **What it cannot cover**: 13 of the 41 places have only `secondary` rows: Albania, Alberta, Belgium's national rules, Bosnia's state act, Brussels, Bulgaria, Czechia, Hungary, the Netherlands, North Macedonia, Norway, Poland and Serbia.
- **What the judges see**: as in the last test. Where the table of a law is only a picture (Portugal, Greece), they get the picture of the page. They read kept pages only; nothing is asked of a law site.
- **Planted errors**: 20 more official rows of the expansion with one false code or number each. A false value that is true for another rule of the same place is not used.
- **Who rules, when a row is right, `allowed`, the first ruling counts**: as in the last test. The two judges and the third are new to the table.
- **Pass**: 147 of 150 or more for number, situation and vehicle together, `allowed` counted as right; the number with `allowed` as wrong stands beside it.
- **If it fails**: the causes go into a table and are mended in all rows. There is no second draw without a decision by the person who ordered this one.
- **What was done just before**: four open points of `CODING.md` were settled, all 791 official rows were read once more against the rules by the author, three quotes were corrected (Turkey, mopeds) and two rows added (Kosovo, the Netherlands). No number changed.

**Result, 2026-12-23**: 150 of 150 right, passed; no row `allowed` in the final ruling. All 792 official rows had a kept text, so none was left out. With 150 right, the 95% interval is 97.6 to 100%, for rows drawn this way.
`conditions` and `applies` were right in all 150 as well; there one judge found `applies` open in six rows of Latvia and called them allowed. The two judges differed on one row of the 150 (Austria, trailers with studded tires: `allowed` and right; the third said right) and on one planted row.
Both marked all 20 planted rows as wrong and no other row. In one planted row both, and in another the first judge, called the number wrong and not the vehicle, as one of the two had to be; a strict count by field is 18 and 19 of 20.
25 of the 28 places with official rows came into the draw. Ten of the planted rows were Turkish, by chance.
**What this does not prove**: judges, readers and author are language models of one family. The rules were completed by the author shortly before the draw; the test measures the table by those rules.

`tested_places.csv` has the test for each of the 106 places, `tested_rows.csv` the rows of this test and the last.

## The expansion: a second coding

Each new speed row went through these steps: a reader wrote it from the law; a second reader, who saw only the law and the quoted words, coded it again; where they differed, a judge who had done neither
ruled, not told whose codes were whose; `check.py` compared every quote with the kept text.

| | Rows |
|---|---|
| coded twice | 999 |
| same number | 997 |
| same situation / vehicle / conditions / applies | 949 / 946 / 978 / 983 |
| same five codes | 866 |
| table in a picture, compared by eye (Portugal 65, Greece 51) | 116, all numbers as in the picture |
| rows added because the second reader or a judge found a further class in the same sentence | 45 |

The table includes the 11 speed rows from Ireland's statute book, which were added last; its 15 other rows (sizes, weights, signals) were also read twice, with the same value in all 15. The judges ruled on 154 passages. They found 99 of the first reader's rows wrong in a code (most often the situation or the vehicle), 13 allowed, and no number wrong. One row (Norway) was dropped, because its quote states no limit. Points that CODING.md left open were settled after the second coding and before the judges ruled, except one: whether an expressway named together
with a motorway may have its own row. Two judges had ruled differently; it is allowed now, and three rows of Kosovo went back to `expressway`.

## The fourth sample

Written before that sample was drawn. Result: 57 of 60, not passed (see `README.md`).

- **What is sampled**: 60 speed rows with `status = official`, by a random draw with a fixed seed (20261225) from the rows that were in none of the three samples of the pilot. Apart from them, 30 rows with
  `status = secondary`, drawn the same way and reported apart; they do not count for the bar.
- **Who reads**: agents that have not worked on the table. They get the place, the statute, the section and the address, `CODING.md` and `vocabulary.csv`; not our number, codes or quote.
- **Who rules**: one more agent, who is neither the author nor a reader. It gets the law, our row and the reader's answer as A and B, without being told which is which, and rules on every row, also on those where A and B agree.
- **A row is right** if three things are right by the law and by `CODING.md`: the number with its unit, `situation`, and the vehicle class. A row whose cited section does not show the number is wrong. If the rules
  truly allow two words, the row is right; those rows are counted and named.
- **The bar**: 98%, so at least 59 of 60 rows. `conditions` and `applies` are reported beside it.
- **What 60 rows can show** (95% interval, Clopper-Pearson): 60 right mean 94.0 to 100%; 59 right 91.1 to 100.0%; 58 right 88.5 to 99.6%; 57 right 86.1 to 99.0%. So a pass shows that the table is
  probably above 91%, not that it is at 98%.
- The first ruling counts. Faults found are corrected afterwards, and the score is not raised for that.
