# Road Commons

Road data anyone can reuse: speed limits, traffic volumes, surface, lanes and road width, published by public agencies, collected in one place, each with its agency's credit line and license.

**See the page: <https://roadcommons.org/>.** 362 tables can be downloaded, in Parquet: [how to use them](https://data.roadcommons.org/2026-12-25.0/README.md), [list of all files](https://data.roadcommons.org/2026-12-25.0/index.csv).

For any question, correction or suggestion, please [file an issue](https://github.com/brad-richardson/road-commons/issues).

What you may do with the data, and how to give credit: [Using the data](https://roadcommons.org/use.html).

For road agencies: [what a data set needs to be listed](https://roadcommons.org/license-request.html).

`docs/` holds the page, and `docs/sources.csv` has its list. A program writes both, so please file an issue instead of sending changes.

## The list, `docs/sources.csv`

One row for each data set that we converted. On the page, data sets of one source are one entry: the same agency, license and credit line, and the same file, or the same info page with values up to the same year. The column `entry` says which rows belong together, so the page has fewer sources than this list has rows. Each `id` leads to its entry: `https://roadcommons.org/#<id>`.

| Column | Meaning |
|---|---|
| `id` | our stable name for the data set |
| `publisher`, `title`, `place`, `country_codes` | the publisher, its data set and where it applies |
| `speed_limits_km`, `traffic_volumes_km`, `observed_speeds_km`, `road_attributes_km` | length of road with a value. Files overlap, so do not add these up |
| `speed_limits_points`, `traffic_volumes_points`, `observed_speeds_points`, `road_attributes_points` | number of points or records, where the source has no lengths |
| `kind_of_values` | what the publisher says: share of the length (or of the points) that is posted, a general rule, counted, estimated, or not stated |
| `origin` | who made the values and how, where it is worth knowing; empty for most sources |
| `our_check` | what our own check found, and whether the values count as covered on the page |
| `data_year` | year the values are for, or the year of the publisher's date if only that is known |
| `last_pulled` | day we last fetched the data, in US Central time |
| `source_updated` | date the publisher gives for the data or its record; empty if unknown |
| `update_frequency` | how often the publisher renews it: `continuous`, `daily`, `weekly`, `monthly`, `quarterly`, `several times a year`, `yearly`, `every two years`, `every four years`, `every five years`, `on request`, `one-off`, `ended` or `unknown` |
| `format` | formats the publisher offers |
| `license`, `license_link`, `terms_checked` | the terms, and the day we last read them |
| `share_alike` | `yes` if what you make from the data and pass on has to carry the same license |
| `osm_import` | whether the license lets the data into OpenStreetMap: `yes`; `yes, permission on file`, where the publisher gave OpenStreetMap a permission; `needs permission`; `not settled`, where we found no clear answer; or `no`. For the French Licence Ouverte it is `not settled`: the French OpenStreetMap community accepts it ([wiki page, in French](https://wiki.openstreetmap.org/wiki/FR:OpenData)), but the Foundation's page does not name it. Not legal advice |
| `credit`, `credit_required` | the credit line to show, and whether the license requires one |
| `info_page` | the publisher's page about the data |
| `download_page` | the publisher's own file or service, which may show only a part of the data at a time; empty if it is the info page, or no single address worked when we tested it |
| `our_file` | our converted tables, Parquet; several addresses have a space between them |
| `entry` | the `id` under which the page lists this data set, alone or together with others of the same source |

## Licenses

- **The page and its code:** [MIT](LICENSE).
- **The data of each source:** its own license, given in the list. The MIT license does not cover it. A listing does not mean that an agency endorses this project.
- **Maps, road lengths and the comparison with OpenStreetMap:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [Overture Maps Foundation](https://docs.overturemaps.org/attribution/). [All credits](https://roadcommons.org/credits.html), also for borders, names, software and font.
