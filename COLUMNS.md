# What the lists hold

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
| `share_alike` | always `no`: the list has no data under a share-alike license. The column stays for programs that read it |
| `osm_import` | whether the license lets the data into OpenStreetMap: `yes`; `yes, permission on file`, where the publisher gave OpenStreetMap a permission; `needs permission`; `not settled`, where we found no clear answer; or `no`. For the French Licence Ouverte it is `not settled`: the French OpenStreetMap community accepts it ([wiki page, in French](https://wiki.openstreetmap.org/wiki/FR:OpenData)), but the Foundation's page does not name it. Not legal advice |
| `credit`, `credit_required` | the credit line to show, and whether the license requires one |
| `conditions` | what the terms ask beyond a credit line, in our words, such as a link to the license or a note that the data was changed; empty where they ask nothing more |
| `publisher_on_warranty` | the page with the publisher's own words on warranty or liability, where it has some |
| `info_page` | the publisher's page about the data |
| `download_page` | the publisher's own file or service, which may show only a part of the data at a time; empty if it is the info page, or no single address worked when we tested it |
| `our_file` | our converted tables, Parquet; several addresses have a space between them |
| `entry` | the `id` under which the page lists this data set, alone or together with others of the same source |

## For programs, `docs/datasets.json`

One entry for each data set: `id`, `place`, `publisher`, `title`, `kinds` (of data, named as the columns above begin), `license` (`name`, `link`), `share_alike` and `page`, the publisher's page about the data.
`status` is `included` if the data set is in `sources.csv` or in the files of the newest release, and else `not_included`, with a `reason`. The page and the figures have only what is `included`.

| `reason` | Meaning |
|---|---|
| `share_alike` | the license asks others to publish what they build from the data under the same license, so we do not republish it |
| `terms_unclear` | we are not sure that the terms we read allow us to republish all of it |
| `data_unclear` | we have an open question about the values or where they come from |
| `newer_exists` | the publisher has a newer one |

A reason says how far we have come, not that something is wrong with the data. The file does not have everything that we know of and leave out.
