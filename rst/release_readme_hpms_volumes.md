**Volumes.** HPMS 2025 has no volumes on whole classes of road that had them the year before, in some states on nearly all local roads. There `us_fhwa_hpms_2024_traffic` fills the gaps; `year` says which year a volume is for.
Many volumes of both years, most of them on local roads, were most likely given to a group of roads: they have the flag `given_to_group`. That is inferred from the values; the files do not say how a volume was made, so `basis` is `unknown`. Leave them out if you want counts. For Georgia:

```sql
{{query}}
```

{{renumbered}} km of rows lie on a road that 2025 has under another route name, or are the second carriageway of a road that 2025 draws once. The query cannot see that; the totals leave them out.

