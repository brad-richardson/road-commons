# Using the data

Use it for anything, also in a product you sell. Give credit where the source asks for it.

**All {{all_sources}} sources** allow commercial use.

## Get the data

{{#files_index}}Each [region]({{site}}#regions) and [source]({{site}}#sources) has its downloads: {{downloads}}, in Parquet. See [how to use the files]({{files_readme}}) or the [list of all files]({{files_index}}). A release stays online for at least 30 days, the last one of a month for a year; keep your own copy if you need one for longer.
{{#no_combined}}
Or ask for a part without a download, for example in DuckDB:

```sql
{{example}}
```
{{/no_combined}}{{/files_index}}{{#no_files}}{{downloads}}
{{/no_files}}{{#combined}}
## Look up speed limits

This DuckDB query reads the limits around one place from our [table of all speed limits]({{combined}}).

```sql
{{look_up}}
```

- Two agencies can have the same road with different limits.
- No row or no number means we have no limit, not that there is none.
{{/combined}}{{#look_up_all}}
## Look up everything about a road

Limits, volumes, surface and lanes are one data set. This query puts what each agency says about the same line into one row.

```sql
{{look_up_all}}
```

- Most lines have only one kind of data.
- A line can have several values of a kind, for each direction or year.
{{/look_up_all}}
## What do you want to do?

### 1. Use it in products, maps, papers or inside a company

**Yes, with credit.**

[Credit each source](#how-to-give-credit), unless its entry says "not required". For nearly all sources, the duties start when you publish: a paper, or an app, map or data for customers.

### 2. Use it beside roads from OpenStreetMap or Overture

**Yes, if each kind of information has one origin per region. Credit both.**

For example, OpenStreetMap's roads and **all speed limits** of a region from agencies. The agency data keeps its own terms, following the OpenStreetMap Foundation's [guideline on combining data](https://osmfoundation.org/wiki/Licence/Community_Guidelines/Collective_Database_Guideline_Guideline), which does not mention speed limits by name.

### 3. Mix it into OpenStreetMap's data, or add it to OpenStreetMap

**It depends on the source.**

The mix falls under the [ODbL](https://opendatacommons.org/licenses/odbl/1-0/). If others see anything made from it, even only a map, you must offer them the mixed database, or a file with all your changes, under that license. The license is not clear on answers from an app or API; assume the same.

See the label ["Can go into OpenStreetMap"]({{site}}#sources) of each source: {{osm_yes}} yes, {{#osm_given}}{{osm_given}} yes with permission on file, {{/osm_given}}{{osm_ask}} needs permission, {{osm_open}} not settled{{#osm_no}}, {{osm_no}} no{{/osm_no}} (see the [Foundation's list](https://osmfoundation.org/wiki/Licence/Licence_Compatibility)). Without a plain "yes", ask the publisher first.

To add data, ask the community first too. The [rules for imports](https://wiki.openstreetmap.org/wiki/Import/Guidelines) apply even where the license fits.

## How to give credit

CC BY, the most common license here, asks you to show the publisher's credit line where people see it, link to the license and, where you can, to the data, say that the data was changed (our conversion to a table is a change), and not suggest that the publisher endorses you. Some licenses also want the data's date or a set sentence. Credit line and license stand with each [source]({{site}}#sources) and in [sources.csv]({{site}}sources.csv).

### One source

```text
Traffic counts: City of Sioux Falls, CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
Road Commons converted the data to a table. We calculated yearly averages.
```

### Many sources

```text
Road data from public agencies, converted to tables by Road Commons. Sources, licenses and changes: [link to your list]
```

CC BY 4.0 allows this line [where it is reasonable](https://creativecommons.org/licenses/by/4.0/legalcode.en#s3a2).

Our own work, collecting and converting, is under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): no conditions.

## No warranty

The data can be wrong, incomplete or out of date. Do not rely on it for driving, navigation or safety decisions ([full notice]({{site}}about.html#no-warranty)). This page is our reading of the licenses, not legal advice.
