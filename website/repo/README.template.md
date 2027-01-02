# Road Commons

[![Road data anyone can reuse: speed limits, traffic volumes, surface, lanes and road width](docs/preview.png)]({{site}})

Speed limits, traffic volumes, surface, lanes and road width, published by public agencies and collected in one place. Each source keeps its agency's credit line and license.

**[See the map]({{site}})** · **[Use the data]({{site}}use.html)** · **[For road agencies]({{site}}license-request.html)**

## Get the data

{{readme_downloads}}

What you may do with it, and how to give credit: [Using the data]({{site}}use.html).

## What is in this repo

| | |
|---|---|
| [`docs/`](docs) | the website |
| [`docs/sources.csv`](docs/sources.csv) | every source, with license, credit line and links: [what the columns mean](COLUMNS.md) |
| [`docs/datasets.json`](docs/datasets.json) | the same data sets for programs, and some that we know of and leave out, with the reason: [the fields](COLUMNS.md#for-programs-docsdatasetsjson) |
| [`guides/`](guides) | [using the data](guides/REUSE.md), [for road agencies](guides/FOR-AGENCIES.md) and [how we count](guides/HOW-WE-COUNT.md), in detail |
| [`checks/`](checks) | the weekly check: does a source have newer data, and is its license still the same? |

## Questions and corrections

Please [file an issue](https://github.com/brad-richardson/road-commons/issues). A program writes `docs/`, so an issue helps more than a pull request.

## Licenses

- **The page and its code:** [MIT](LICENSE).
- **The data of each source:** its own license, given in the list. The MIT license does not cover it. A listing does not mean that an agency endorses this project.
- **Maps, road lengths and the comparison with OpenStreetMap:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [Overture Maps Foundation](https://docs.overturemaps.org/attribution/). [All credits]({{site}}credits.html), also for borders, names, software and font.
