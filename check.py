"""Validate sources/*.yaml, areas/*.yaml and the coverage figures, and print a summary table."""
import collections, csv, importlib.util, json, pathlib, re, sys
import yaml

from rst import attributes, places

THEMES = {"speed_limit", "traffic_volume", "observed_speed"}  # of an area plan
KINDS = THEMES | {"road_attribute", "restriction", "control"}  # of a source
REDIST = {"yes", "share_alike", "non_commercial", "no", "unclear"}
LICENCE = "spdx dataset_terms_url commercial_use derivatives attribution attribution_required share_alike other_conditions third_party read_on how".split()
STATUS = {"ready", "share_alike", "check_licence", "blocked", "none"}
NEED = "id name publisher region kind landing_url format license geometry size updated checked priority".split()
CLASSES = {"limits": {"set", "inferred", "mixed", "default", "modelled"}, "volumes": {"official", "modelled"}}  # areas/coverage.csv
BASIS = {"measured", "sampled", "extrapolated", "read", "reach", "guess"}
OVERLAP = {"none", "subtracted", "unknown"}
ORIGINS = ("own", "own with bought parts", "not stated", "bought")  # who made the values
FIRST_READING = "first reading only"  # how license.how starts when nobody has checked the reading
ROOT = pathlib.Path(__file__).parent
DATA = places.folder("RST_DATA")  # the converted tables; without the disk they are not looked at
SLACK = 0.15  # degrees, about 11 to 17 km: the boxes come from coarse borders, which lack small islands


def licence_errors(lic, complete):
    """Problems with the optional licence fields; with complete, also the ones that are missing."""
    out = [f"license.{k} is missing" for k in LICENCE if k not in lic] if complete else []
    out += [f"license.{k} is empty" for k in LICENCE if complete and k in lic and lic[k] is None and k not in ("other_conditions", "third_party")]
    out += [f"license.{k} must be yes, no or unclear" for k in ("commercial_use", "derivatives", "attribution_required", "share_alike")
            if lic.get(k) not in (None, "yes", "no", "unclear")]
    if lic.get("spdx") and not re.fullmatch(r"[A-Za-z0-9.-]+", str(lic["spdx"])): out.append("license.spdx is not an SPDX id")
    if lic.get("read_on") and not re.fullmatch(r"\d{4}-\d\d-\d\d", str(lic["read_on"])): out.append("license.read_on is not a date")
    if "hold" in lic and not (isinstance(lic["hold"], str) and lic["hold"].strip()): out.append("license.hold must give the reason in words; leave the field out when there is none")
    if str(lic.get("other_conditions") or "").startswith("HOLD"): out.append("license.other_conditions starts with HOLD, which nothing reads: use license.hold")
    if lic.get("redistribute") == "non_commercial" and lic.get("commercial_use") == "yes": out.append("license: non_commercial but commercial_use yes")
    return out


def origin_errors(rec):
    """Problems with `origin_of_values`, which a record may leave out."""
    o = rec.get("origin_of_values")
    if o is None: return []
    if not isinstance(o, dict) or not {"verdict", "said", "url", "read_on"} <= set(o) <= {"verdict", "said", "url", "read_on", "page"}: return ["origin_of_values: needs verdict, said, url and read_on, and may have page"]
    out = [] if o["verdict"] in ORIGINS else [f"origin_of_values.verdict must be one of {', '.join(ORIGINS)}"]
    out += [f"origin_of_values.{k} must be a sentence" for k in ("said", "page") if k in o and not (isinstance(o[k], str) and o[k].strip().endswith("."))]
    if not re.fullmatch(r"https?://\S+", str(o["url"])): out.append("origin_of_values.url is not one address")
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", str(o["read_on"])): out.append("origin_of_values.read_on is not a date")
    if o["verdict"] == "bought" and not (rec.get("license") or {}).get("hold"): out.append("origin_of_values: bought values need a license.hold")
    return out


def status_error(status, lic):
    """Why a source with this licence cannot have this status in an area plan, or None."""
    red = lic.get("redistribute")
    if status == "ready" and red != "yes": return "is ready but not redistribute yes"
    if status == "ready" and str(lic.get("how") or "").startswith(FIRST_READING): return "is ready but its licence was read only once"
    if status in ("ready", "share_alike") and lic.get("hold"): return f"is {status} but on hold"
    if status == "share_alike" and red != "share_alike": return "is share_alike but its licence is not"
    if status == "check_licence" and red in ("no", "non_commercial"): return "is check_licence but the answer is known: blocked"


def superseded_errors(rec, recs, used, lists=None):
    """Problems with `superseded_by` (rst/editions.py). used: {source: areas whose plan uses it}. lists: {(source, instead)} of rst/kept_rows/keys.csv."""
    rules, out = rec.get("superseded_by"), []
    if rules is None: return []
    if rules == []: return ["superseded_by is an empty list"]
    for r in rules if isinstance(rules, list) else [rules]:
        if not isinstance(r, dict) or not set(r) <= {"id", "why", "areas", "tables", "columns", "keep", "keep_rows", "kept"}:
            out.append("superseded_by: needs id and why, and may have areas, tables, columns, keep, keep_rows and kept"); continue
        newer = recs.get(r.get("id"))
        if newer is None or newer is rec: out.append(f"superseded_by: unknown source {r.get('id')}")
        elif newer.get("superseded_by"): out.append(f"superseded_by: {r['id']} is superseded itself; name the last one")
        if not r.get("why"): out.append("superseded_by.why is empty")
        if bool(r.get("keep") or r.get("keep_rows")) != bool(r.get("kept")): out.append("superseded_by: keep and kept go together")
        if r.get("keep_rows") not in (None, True): out.append("superseded_by: keep_rows is true or not there")
        if r.get("keep_rows") and (rec["id"], r.get("id")) not in (lists or ()): out.append(f"superseded_by: no list of rows beside {r.get('id')}; make it with areas/kept_rows.py")
        if "columns" in r and (not isinstance(r["columns"], list) or not r["columns"] or set(r["columns"]) - set(attributes.ATTRIBUTES)): out.append("superseded_by: columns is a list of names of rst/attributes.py")
        whole = not (r.get("tables") or r.get("keep") or r.get("keep_rows") or r.get("columns"))
        if both := sorted(a for a in used.get(rec["id"], ()) if a in (r.get("areas") or [a])) if whole else []: out.append(f"superseded_by: the plan still uses it in {', '.join(both)}")
    return out


def coverage_errors(rows, countries, recs):
    """Problems in areas/coverage.csv: every km needs a known source, a method and a road total, and a source we may hope to use."""
    out, seen = [], set()
    for n, r in enumerate(rows, 2):
        where, rec = f"coverage.csv line {n} {r['source']}", recs.get(r["source"])
        if rec is None: out.append(f"{where}: unknown source"); continue
        if r["country"] not in countries: out.append(f"{where}: no road total for {r['country']}")
        if r["class"] not in CLASSES.get(r["theme"], ()): out.append(f"{where}: bad theme or class")
        elif {"limits": "speed_limit", "volumes": "traffic_volume"}[r["theme"]] not in rec["kind"]: out.append(f"{where}: the source has no {r['theme']}")
        if rec["license"].get("redistribute") in ("no", "non_commercial"): out.append(f"{where}: may not be redistributed, so it does not count")
        if r["overlap"] not in OVERLAP: out.append(f"{where}: bad overlap")
        if r["km"] and not r["km"].isdigit(): out.append(f"{where}: km is not a whole number")
        if bool(r["km"]) != (r["basis"] in BASIS): out.append(f"{where}: km and a basis go together")
        key = tuple(r[k] for k in ("area", "theme", "class", "source"))
        if key in seen: out.append(f"{where}: listed twice")
        seen.add(key)
    return out


def box_errors(source, by_area, boxes, known=()):
    """Tables that reach beyond the box of their country or state, from the statistics of a converted source. It sees only
    what lies outside the outermost points; `rst.release check` looks along the whole border, with a slack of its own."""
    out = []
    for area, tables in by_area.items():
        box = boxes.get(area) or boxes.get(area[:2])
        if not box: out.append(f"{source} {area}: no box in areas/boxes.csv"); continue
        for table, t in tables.items():
            if not isinstance(t, dict) or t.get("xmin") is None or area in known: continue
            over = {"west": box["west"] - t["xmin"], "south": box["south"] - t["ymin"], "east": t["xmax"] - box["east"], "north": t["ymax"] - box["north"]}
            out += [f"{source} {table} {area}: reaches {by:.2f} degrees beyond its area in the {side}" for side, by in over.items() if by > SLACK]
    return out


def main():
    piped = set()  # sources that are converted, so their licence has to be complete
    for path in ROOT.glob("pipelines/*.yaml"):
        if not path.name.startswith("."):
            cfg = yaml.safe_load(path.read_text())
            own = {v["record"] for v in cfg["areas"].values() if isinstance(v, dict) and v.get("record")}
            piped |= set(cfg.get("catalogue_ids") or own or [cfg["id"]])
    errors, seen, rows, recs = [], {}, [], {}
    for path in sorted(ROOT.glob("sources/*.yaml")):
        for i, r in enumerate(yaml.safe_load(path.read_text()) or []):
            where = f"{path.name}[{i}] {r.get('id')}"
            errors += [f"{where}: missing {k}" for k in NEED if k not in r]
            if r.get("id") in seen: errors.append(f"{where}: duplicate id")
            if not set(r.get("kind") or []) <= KINDS or not r.get("kind"): errors.append(f"{where}: bad kind")
            lic = r.get("license") or {}
            seen[r.get("id")] = lic
            recs[r.get("id")] = r
            if lic.get("redistribute") not in REDIST: errors.append(f"{where}: bad license.redistribute")
            if lic.get("redistribute") == "yes" and not (lic.get("url") and lic.get("evidence")):
                errors.append(f"{where}: redistribute yes needs url and evidence")
            if not lic.get("how"): errors.append(f"{where}: license.how is missing: say how the terms were read")
            errors += [f"{where}: {e}" for e in licence_errors(lic, r.get("id") in piped)]
            errors += [f"{where}: {e}" for e in origin_errors(r)]
            rows.append((path.stem, ",".join(r.get("kind") or []), lic.get("redistribute"), (r.get("checked") or {}).get("how")))

    errors += [f"pipelines: {i} is not in the catalogue" for i in sorted(piped - seen.keys())]

    placed, areas, plan, in_use = set(), set(), [], collections.defaultdict(set)
    if (ROOT / "areas" / "agencies.py").exists():  # the notes by agency are not in every copy
        spec = importlib.util.spec_from_file_location("agencies", ROOT / "areas" / "agencies.py")
        agencies = importlib.util.module_from_spec(spec); spec.loader.exec_module(agencies); notes = agencies.load()
        errors += [f"agencies.yaml: {e}" for e in agencies.errors(notes)] + agencies.small_errors(agencies.small())
        errors += [f"{p.relative_to(ROOT)}: not current, run areas/agencies.py --write" for p, text in agencies.pages(notes).items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    for path in sorted(ROOT.glob("areas/*.yaml")):
        if path.name == "agencies.yaml": continue  # the notes by agency, checked above
        for a in yaml.safe_load(path.read_text()) or []:
            if "same_dataset" in a:
                errors += [f"{path.name}: unknown source {s}" for s in {a["keep"], *a["same_dataset"]} - seen.keys()]
                continue
            if a["area"] in areas: errors.append(f"{path.name} {a['area']}: duplicate area")
            areas.add(a["area"])
            if set(a["themes"]) != THEMES: errors.append(f"{path.name} {a['area']}: needs exactly the themes {sorted(THEMES)}")
            for theme, t in a["themes"].items():
                where, primary = f"{path.name} {a['area']} {theme}", t.get("primary")
                used = [dict(primary, status=t.get("status"), blocked_by=t.get("blocked_by"))] if primary else []
                used += t.get("fill") or []
                if (t.get("status") == "none") != (primary is None): errors.append(f"{where}: status none goes with an empty primary")
                for s in used:
                    in_use[s["id"]].add(a["area"])
                    if s.get("status") not in STATUS: errors.append(f"{where}: bad status on {s['id']}")
                    if s.get("status") == "blocked" and not s.get("blocked_by"): errors.append(f"{where}: {s['id']} needs blocked_by")
                    if s["id"] in seen and status_error(s.get("status"), seen[s["id"]]): errors.append(f"{where}: {s['id']} {status_error(s.get('status'), seen[s['id']])}")
                ids = [s["id"] for s in used + (t.get("skipped") or [])]
                errors += [f"{where}: unknown source {i}" for i in ids if i not in seen]
                errors += [f"{where}: {i} listed twice" for i, n in collections.Counter(ids).items() if n > 1]
                placed |= set(ids)
                plan.append((theme, t.get("status")))
    keys = ROOT / "rst/kept_rows/keys.csv"
    lists = {(k["source"], k["instead"]) for k in csv.DictReader(keys.read_text(encoding="utf-8").splitlines())} if keys.exists() else set()
    errors += [f"{i}: {e}" for i, r in recs.items() for e in superseded_errors(r, recs, in_use, lists)]
    if areas: errors += [f"areas: {i} is not placed in any area" for i in sorted(seen.keys() - placed) if not set(recs[i].get("kind") or []) <= {"road_attribute", "restriction", "control"}]  # the plans have no theme for those

    if (ROOT / "areas/coverage.csv").exists():
        table = lambda name: list(csv.DictReader((ROOT / "areas" / name).read_text(encoding="utf-8").splitlines()))
        errors += coverage_errors(table("coverage.csv"), {r["country"] for r in table("road_totals.csv")}, recs)
        spec = importlib.util.spec_from_file_location("coverage", ROOT / "areas" / "coverage.py")
        coverage = importlib.util.module_from_spec(spec); spec.loader.exec_module(coverage); text = (ROOT / "COVERAGE.md").read_text(encoding="utf-8")
        if coverage.page(text) != text: errors.append("COVERAGE.md: not current, run areas/coverage.py --write")
        errors += [] if coverage.general_limits.FILE.read_text(encoding="utf-8") == coverage.general_limits.text() else ["rst/us_general_limits.csv: not current, run python -m rst.general_limits --write"]

    boxes = {r["area"]: {k: float(v) for k, v in r.items() if k != "area"} for r in csv.DictReader((ROOT / "areas/boxes.csv").read_text().splitlines())}
    known = {(p["source"], p["area"]) for p in yaml.safe_load((ROOT / "rst/release_known.yaml").read_text())["places"]}
    looked = 0
    for path in sorted(ROOT.glob("pipelines/*.yaml")):
        stats = DATA / "out" / path.stem / "stats.json"
        if path.name.startswith(".") or not stats.exists(): continue
        cfg_areas = yaml.safe_load(path.read_text())["areas"]
        ids = {a: (v.get("record") if isinstance(v, dict) else None) or path.stem for a, v in cfg_areas.items()}
        by_area = {a: t for a, t in json.loads(stats.read_text()).get("by_area", {}).items() if a in ids}
        errors += box_errors(path.stem, by_area, boxes, {a for a in by_area if (ids[a], a) in known})
        looked += 1
    print(f"{looked} converted sources compared with the boxes of their areas" if looked else f"boxes not looked at: no converted tables under {DATA}")

    print(f"{len(rows)} sources")
    for key, n in sorted(collections.Counter(rows).items(), key=str): print(n, *key, sep="\t")
    print(f"{len(areas)} areas")
    for key, n in sorted(collections.Counter(plan).items(), key=str): print(n, *key, sep="\t")
    print("\n".join(errors) or "no errors"); sys.exit(bool(errors))


if __name__ == "__main__":
    main()
