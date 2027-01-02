"""uv run python -m rst <step> <source id> [--areas US-RI,US-DE]

evidence, fetch, convert, validate, sample, describe, or all of them; stamp renews the metadata in converted files without
touching the rows; publish-check says whether a source may be published, and publishes nothing; verify-raw, also without a
source id, compares the downloads on the disk with the hashes that fetch wrote down (see verify_raw.py)"""
import argparse, pathlib, sys, time

from . import convert, editions, fetch, places, provenance, safely, validate, verify_raw

REPO = pathlib.Path(__file__).resolve().parent.parent
DATA = places.folder("RST_DATA")

STEPS = ["evidence", "fetch", "convert", "validate", "sample", "describe"]

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("step", choices=[*STEPS, "all", "stamp", "publish-check", "verify-raw"])
p.add_argument("source", nargs="?")
p.add_argument("--areas", help="comma separated; default is every area in the config")
p.add_argument("--seed", type=int, help="for sample: repeat an earlier draw")
p.add_argument("--out", type=pathlib.Path, help="for verify-raw: write the list of all files here")
a = p.parse_args()

if a.step == "verify-raw":
    if not (DATA / "raw").is_dir():
        p.error(f"{DATA / 'raw'} does not exist; is the disk mounted?")
    safely.warn(DATA)
    raise SystemExit(0 if verify_raw.verify(DATA / "raw", a.source, a.areas and a.areas.split(","), a.out) else 1)
if not a.source:
    p.error("which source?")

cfg = provenance.config(REPO / "pipelines" / f"{a.source}.yaml")
areas = a.areas.split(",") if a.areas else list(cfg["areas"])
if unknown := set(areas) - set(cfg["areas"]):
    p.error(f"not in the config: {sorted(unknown)}")
if not DATA.is_dir():
    p.error(f"{DATA} does not exist; is the disk mounted?")
raw, out, tmp = provenance.raw_folder(cfg, DATA), DATA / "out" / cfg["id"], places.folder("RST_TMP")
if a.step != "publish-check":  # which only reads
    for d in (out, tmp):
        places.allowed(d)
        d.mkdir(parents=True, exist_ok=True)
    if not places.counts(DATA):
        print(f"note: a trial. What counts is made on {places.writer()['counts']['computer']} (rst/writer.yaml), so nothing from {DATA} goes into a release", file=sys.stderr, flush=True)

catalogue = provenance.catalogue(REPO)
record, records = provenance.records_of(cfg, catalogue)
record_of = (lambda area: catalogue[provenance.area_id(cfg, area)]) if cfg.get("collection") else lambda area: record
steps = STEPS if a.step == "all" else [a.step]
safely.warn(DATA, tmp)
for step in steps:
    t0 = time.time()
    if step == "fetch": fetch.fetch(cfg, raw, areas)
    if step == "fetch" and a.step == "all" and any(e.get("in_raw") for _, e, _ in provenance.evidence_of(cfg)): provenance.save_evidence(cfg, raw, "download")
    if step == "convert": convert.convert(
        cfg, raw, out, areas, tmp, lambda area: provenance.file_metadata(cfg, record_of(area), REPO, raw, area))
    if step == "evidence": provenance.save_evidence(cfg, raw, "pages" if a.step == "all" else None)
    if step == "stamp": provenance.stamp(cfg, record_of, REPO, raw, out, areas, tmp)
    if step == "describe": provenance.describe(cfg, record, records, REPO, raw, out)
    if step == "validate": validate.validate(cfg, raw, out, areas, tmp, REPO)
    if step == "sample" and cfg["fetch"].get("totals"): validate.check_sample(cfg, raw, out, areas, tmp, seed=a.seed)
    elif step == "sample": validate.check_file_sample(cfg, raw, out, areas, tmp, seed=a.seed)
    if step == "publish-check":
        bad, notes = provenance.publish_problems(cfg, record_of, records, raw, out)
        notes += editions.remarks(cfg, record_of, editions.skipped(REPO))
        print("\n".join([*(f"NOT READY: {b}" for b in bad), *(f"note: {n}" for n in notes)]))
        raise SystemExit(1 if bad else print(f"{cfg['id']}: ready to publish; nothing was uploaded"))
    print(f"{step} took {time.time() - t0:.0f}s", flush=True)
