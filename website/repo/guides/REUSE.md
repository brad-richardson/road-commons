# Using the data

Use it for anything, also in a product you sell. Give credit where the source asks for it.

**All 317 sources** allow commercial use.

## Get the data

Each [region](https://roadcommons.org/#regions) and [source](https://roadcommons.org/#sources) has its downloads: 1,134 tables, 21.3 GB, in Parquet. See [how to use the files](https://data.roadcommons.org/2026-12-28.0/README.md) or the [list of all files](https://data.roadcommons.org/2026-12-28.0/index.csv). A release stays online for at least 30 days, the last one of a month for a year; keep your own copy if you need one for longer.

## Look up speed limits

This DuckDB query reads the limits around one place from our [table of all speed limits](https://data.roadcommons.org/2026-12-28.0/combined.json).

```sql
-- Speed limits around one place, here Beacon Street in Boston
INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;
SET VARIABLE lon = -71.0806; SET VARIABLE lat = 42.35328;
SET VARIABLE files = (  -- those that reach the place
  SELECT list(f.url) FROM (SELECT unnest(t.files) AS f FROM (SELECT unnest(tables) AS t FROM 'https://data.roadcommons.org/2026-12-28.0/combined.json'))
  WHERE f.path LIKE 'type=speed_limits/%' AND getvariable('lon') BETWEEN f.box[1] AND f.box[3] AND getvariable('lat') BETWEEN f.box[2] AND f.box[4]);
SELECT round(ST_Length_Spheroid(ST_ShortestLine(geometry, ST_Point(getvariable('lon'), getvariable('lat'))))) AS meters_away,
       names.primary AS street,  -- many rows have none
       speed_limit, speed_limit_unit AS unit, direction,
       applies_when,  -- empty: at all times
       basis,  -- posted: set for this road; statutory_default: the general rule; unknown: the agency does not say
       quality_flags,  -- our warnings about the value; FIELDS.md explains each
       publisher, license
FROM read_parquet(getvariable('files'))
WHERE bbox.xmin < getvariable('lon') + 0.001 AND bbox.xmax > getvariable('lon') - 0.001
  AND bbox.ymin < getvariable('lat') + 0.001 AND bbox.ymax > getvariable('lat') - 0.001
ORDER BY meters_away LIMIT 20;
```

- Two agencies can have the same road with different limits.
- No row or no number means we have no limit, not that there is none.

## Look up everything about a road

Limits, volumes, surface and lanes are one data set. This query puts what each agency says about the same line into one row.

```sql
-- Everything about the roads around one place, here Beacon Street in Boston
INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;
SET VARIABLE lon = -71.0806; SET VARIABLE lat = 42.35328;
SET VARIABLE files = (  -- those that reach the place
  SELECT list(f.url) FROM (SELECT unnest(t.files) AS f FROM (SELECT unnest(tables) AS t FROM 'https://data.roadcommons.org/2026-12-28.0/combined.json'))
  WHERE getvariable('lon') BETWEEN f.box[1] AND f.box[3] AND getvariable('lat') BETWEEN f.box[2] AND f.box[4]);
SELECT round(ST_Length_Spheroid(ST_ShortestLine(any_value(geometry), ST_Point(getvariable('lon'), getvariable('lat'))))) AS meters_away,
       any_value(names.primary) AS street,
       list(DISTINCT speed_limit || ' ' || speed_limit_unit) FILTER (speed_limit IS NOT NULL) AS limits,
       list(DISTINCT aadt) FILTER (aadt IS NOT NULL) AS vehicles_a_day,
       list(DISTINCT surface) FILTER (surface IS NOT NULL) AS surface,
       list(DISTINCT lane_count) FILTER (lane_count IS NOT NULL) AS lanes,
       max(year) AS year,  -- of the newest value
       list_distinct(flatten(list(quality_flags))) AS warnings,  -- about any of the values; FIELDS.md explains each
       publisher, any_value(license) AS license
FROM read_parquet(getvariable('files'), hive_partitioning = true)
WHERE bbox.xmin < getvariable('lon') + 0.001 AND bbox.xmax > getvariable('lon') - 0.001
  AND bbox.ymin < getvariable('lat') + 0.001 AND bbox.ymax > getvariable('lat') - 0.001
GROUP BY publisher, geometry_hash ORDER BY meters_away LIMIT 20;
```

- Most lines have only one kind of data.
- A line can have several values of a kind, for each direction or year.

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

See the label ["Can go into OpenStreetMap"](https://roadcommons.org/#sources) of each source: 77 yes, 18 yes with permission on file, 119 needs permission, 103 not settled (see the [Foundation's list](https://osmfoundation.org/wiki/Licence/Licence_Compatibility)). Without a plain "yes", ask the publisher first.

To add data, ask the community first too. The [rules for imports](https://wiki.openstreetmap.org/wiki/Import/Guidelines) apply even where the license fits.

## How to give credit

CC BY, the most common license here, asks you to show the publisher's credit line where people see it, link to the license and, where you can, to the data, say that the data was changed (our conversion to a table is a change), and not suggest that the publisher endorses you. Some licenses also want the data's date or a set sentence. Credit line and license stand with each [source](https://roadcommons.org/#sources) and in [sources.csv](https://roadcommons.org/sources.csv).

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

The data can be wrong, incomplete or out of date. Do not rely on it for driving, navigation or safety decisions ([full notice](https://roadcommons.org/about.html#no-warranty)). This page is our reading of the licenses, not legal advice.
