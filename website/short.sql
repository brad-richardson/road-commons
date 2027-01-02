-- Roads in Oslo by speed limit in km/h
SELECT speed_limit, round(sum(length_m) / 1000) AS km
FROM '{{oslo}}'
WHERE speed_limits IS NOT NULL  -- without values that look filled in
GROUP BY ALL ORDER BY speed_limit;
