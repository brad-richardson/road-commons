-- Everything about the roads around one place, here Beacon Street in Boston
INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;
SET VARIABLE lon = -71.0806; SET VARIABLE lat = 42.35328;
SET VARIABLE files = (  -- those that reach the place
  SELECT list(f.url) FROM (SELECT unnest(t.files) AS f FROM (SELECT unnest(tables) AS t FROM '{{combined}}'))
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
