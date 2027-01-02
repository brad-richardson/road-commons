-- Roads in Oslo by speed limit in km/h
SET VARIABLE files = (
  SELECT list(url) FROM '{{base}}/{{release}}/index.parquet'
  WHERE country = 'no' AND state = '03' AND {{type}} = 'speed_limits');
SELECT speed_limit, round(sum(length_m) / 1000) AS km
FROM read_parquet(getvariable('files'))
WHERE speed_limits IS NOT NULL  -- without values that look filled in. Leave this line out to see all that the agency gives
GROUP BY speed_limit ORDER BY speed_limit;
