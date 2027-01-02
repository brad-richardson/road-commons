-- Speed limits around one place, here Beacon Street in Boston
INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;
SET VARIABLE lon = -71.0806; SET VARIABLE lat = 42.35328;
SET VARIABLE files = (  -- those that reach the place
  SELECT list(f.url) FROM (SELECT unnest(t.files) AS f FROM (SELECT unnest(tables) AS t FROM '{{combined}}'))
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
