# Road Commons

[![Road data anyone can reuse: speed limits, traffic volumes, surface, lanes and road width](docs/preview.png)](https://roadcommons.org/)

Speed limits, traffic volumes, surface, lanes and road width, published by public agencies and collected in one place. Each source keeps its agency's credit line and license.

**[See the map](https://roadcommons.org/)** · **[Use the data](https://roadcommons.org/use.html)** · **[For road agencies](https://roadcommons.org/license-request.html)**

## Get the data

1,134 tables can be downloaded, in Parquet: [how to use them](https://data.roadcommons.org/2026-12-26.0/README.md), [list of all files](https://data.roadcommons.org/2026-12-26.0/index.csv).

What you may do with it, and how to give credit: [Using the data](https://roadcommons.org/use.html).

## What is in this repo

| | |
|---|---|
| [`docs/`](docs) | the website |
| [`docs/sources.csv`](docs/sources.csv) | every source, with license, credit line and links: [what the columns mean](COLUMNS.md) |
| [`docs/datasets.json`](docs/datasets.json) | the same data sets for programs, and those we leave out because their license is share-alike: [the fields](COLUMNS.md#for-programs-docsdatasetsjson) |
| [`guides/`](guides) | [using the data](guides/REUSE.md), [for road agencies](guides/FOR-AGENCIES.md) and [how we count](guides/HOW-WE-COUNT.md), in detail |
| [`checks/`](checks) | the weekly check: does a source have newer data, and is its license still the same? |

## Questions and corrections

Please [file an issue](https://github.com/brad-richardson/road-commons/issues). A program writes `docs/`, so an issue helps more than a pull request.

## Licenses

- **The page and its code:** [MIT](LICENSE).
- **The data of each source:** its own license, given in the list. The MIT license does not cover it. A listing does not mean that an agency endorses this project.
- **Maps, road lengths and the comparison with OpenStreetMap:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [Overture Maps Foundation](https://docs.overturemaps.org/attribution/). [All credits](https://roadcommons.org/credits.html), also for borders, names, software and font.
