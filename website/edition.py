"""Brings a new edition into the site, before its upload: snapshot, map menu, links of new sources, downloads, pages and checks in one go.

uv run python website/edition.py <folder of the edition> --dry-run     does all of it in a copy, says what would change, and changes nothing here
uv run python website/edition.py <folder of the edition>               the same, and then takes the files over if nothing is wrong

<folder>: what `rst.release build` made, such as .../2026-12-29, with latest/ and <edition>.checks.csv beside it. It is only read. Everything is worked out from the last commit, so commit first.
--accept <id>       this source may go or shrink (website/snapshot.py); one for each source
--same-snapshot     keeps snapshot.json as it is: to try the rest again without waiting for the data disk
--ask-nobody        does not test the addresses of new sources; one that was never tested is not on the page, which then has the info page
--tiles <name>      the tiles of the map in $COVERAGE_MAP/page; without it those that map_files.json names
--results <folder>  what handback/on-linux/site.sh packed on the server, unpacked: snapshot, km and the list of our files come from there, with the ledger of the commit that the edition was built from; the comparison with OpenStreetMap is made
                    from the squares in $COVERAGE_MAP. <folder of the edition> may then be the one in it, which has no tables. Start it with the packages of website/osm_comparison.py; website/new_edition.sh does
--copy <folder>     works in this new folder and leaves it there, to look at with its website/serve.py

A dry run asks nobody but our own address; the other one also tests the addresses of new sources once (website/links.py --downloads) and keeps the answers, also if a later step stops.
What is left for the day itself stands at the end of the output. It never uploads, commits or pushes."""
import argparse, csv, json, pathlib, re, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import figures as F  # noqa: E402
from rst import public_names  # noqa: E402

WAITS = "our_files.json was made with --try"  # the one finding of check.py that only the upload can settle


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout


def finished(folder):
    """Why this is not a finished edition; nothing if it is."""
    beside = lambda name: folder.parent / name
    needed = [folder / "index.csv", folder / "README.md", beside("latest/latest.json"), beside(f"{folder.name}.checks.csv")]
    if gone := [str(p) for p in needed if not p.is_file()]: return [f"{p} is missing" for p in gone]
    out = [] if (named := public_names.ours(json.loads(needed[2].read_text(encoding="utf-8")))["edition"]) == folder.name else [f"latest/ beside it belongs to {named}"]
    with open(needed[3], newline="", encoding="utf-8") as f:
        return out + [f"its own check failed: {r['check']}: {r['details'][:200]}" for r in csv.DictReader(f) if r["failures"] != "0"]


def state(site):
    """What a visitor finds, from the files of the site."""
    page = (site / "public/index.html").read_text(encoding="utf-8")
    ours = json.loads(p.read_text(encoding="utf-8")) if (p := site / "our_files.json").exists() else {"files": {}, "edition": "none"}
    with open(site / "public/sources.csv", newline="", encoding="utf-8-sig") as f:
        listed = {r["id"]: r for r in csv.DictReader(f)}
    figures = json.loads(re.search(r'<script id="figures"[^>]*>(.*?)</script>', page, re.S)[1])
    return {"listed": listed, "ours": ours, "world": {a["name"]: a["world"] for a in figures["attributes"].values()}, "places": figures["places"], "menu": re.findall(r'value="\w"[^>]*>(?:<span>)?([^<]*)', re.search(r' id="layer">(.*?)</(?:select|fieldset)>', page, re.S)[1]),
            "weight": sum(p.stat().st_size for p in (site / "public").rglob("*") if p.is_file())}


def changes(old, new):
    """Lines on what a visitor would find changed."""
    files = lambda s: [f for fs in s["ours"]["files"].values() for f in fs]
    gb = lambda s: f"{len(s['ours']['files'])} data sets, {len(files(s))} files, {sum(f['bytes'] for f in files(s)) / 1e9:.1f} GB"
    minus = lambda a, b: ", ".join(sorted(set(a) - set(b))) or "none"
    yield "edition", old["ours"]["edition"], new["ours"]["edition"]
    yield "data sets in the list", len(old["listed"]), len(new["listed"])
    yield "sources on the page", *(len({r.get("entry") or i for i, r in s["listed"].items()}) for s in (old, new))
    yield "  new", "", minus(new["listed"], old["listed"])
    yield "  gone", "", minus(old["listed"], new["listed"])
    yield "downloads", gb(old), gb(new)
    yield "  new", "", minus(new["ours"]["files"], old["ours"]["files"])
    yield "  gone", "", minus(old["ours"]["files"], new["ours"]["files"])
    yield "known problems shown on the page", ", ".join(old["ours"].get("faults", {})) or "none", ", ".join(new["ours"].get("faults", {})) or "none"
    for name in new["world"]:
        yield name, *(f"{w[0]:,} km, {w[1]}" if (w := s["world"].get(name)) else "not shown" for s in (old, new))
    for k in sorted(new["places"]):
        for a, name in ((a, name) for a, (name, *_) in F.ATTRIBUTES.items()):
            was, now = (x if isinstance(x := s["places"].get(k, {}).get(a), list) and x[3] else None for s in (old, new))  # on pages before 2027 the letter n was the name
            if was != now: yield f"  {new['places'][k]['name']}, {name}", *("nothing" if not x else f"{x[0]:,} km, {x[1] or 'no share'}" for x in (was, now))
    yield "map menu", ", ".join(old["menu"]), ", ".join(new["menu"])
    yield "all files of the site", *(f"{s['weight'] / 1e3:,.0f} KB" for s in (old, new))


def from_server(copy, results, accept):
    """Puts the results of the server into the copy. Returns what is wrong with them."""
    needed = [results / f for f in ("snapshot.json", "attributes.csv", "losses.txt", "our_files.json")]
    if gone := [f.name for f in needed if not f.is_file()]:
        return [f"{', '.join(gone)}: not in {results}" + ("; the reason why the server made no our_files.json is in log/edition.log" if "our_files.json" in gone else "")]
    lost = [x for x in needed[2].read_text(encoding="utf-8").splitlines() if x.strip() and x.partition(":")[0] not in accept]
    if lost: return [f"{x} (losses.txt; if a source is meant to go or shrink: --accept <id>)" for x in lost]
    commit = json.loads(needed[0].read_text(encoding="utf-8"))["commit"]
    if subprocess.run(["git", "-C", str(copy), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True).returncode: return [f"the edition was built from the commit {commit}, which is not here: fetch it first"]
    for f in (needed[0], needed[1], needed[3]): shutil.copyfile(f, copy / "website" / f.name)
    (copy / "website/coverage.csv").write_text(git(copy, "show", f"{commit}:areas/coverage.csv"), encoding="utf-8")
    return []


def work(copy, folder, args):
    """Every step in the copy. Returns what is wrong."""
    site, bad = copy / "website", []

    def step(*command, show=False):
        print(f"\n== {' '.join(command)}", flush=True)
        done = subprocess.run([sys.executable, str(site / command[0]), *command[1:]], capture_output=True, text=True, cwd=copy)
        said = done.stdout.strip().splitlines()
        print("\n".join(said if show or done.returncode else said[-4:]))
        if done.returncode: print(done.stderr.strip()[-3000:])
        return done
    if args.results and (lost := from_server(copy, args.results.expanduser().resolve(), args.accept)): return lost
    tiles = args.tiles or json.loads((site / "map_files.json").read_text(encoding="utf-8"))["name"]
    steps = [("snapshot.py", *(x for i in args.accept for x in ("--accept", i)))] if not args.same_snapshot and not args.results else []
    steps += [("osm_comparison.py",)] if args.results else []
    steps += [("map_files.py", tiles)]
    steps += [("links.py", "--downloads")] if not args.dry_run and not args.ask_nobody else []
    steps += [("our_files.py", "--try", str(folder.parent))] if not args.results else []
    for command in steps:
        done = step(*command)
        if command[0] == "links.py":  # kept whatever happens later: nobody is to be asked twice because another step stopped
            shutil.copyfile(site / "downloads.json", REPO / "website/downloads.json")
        if done.returncode:
            return [f"{command[0]} stopped; its reason stands above"]
    if bad := asked(copy)["stops"]: return bad  # all at once; build.py would stop at the first
    if step("build.py").returncode: return ["build.py stopped; its reason stands above"]
    if step("preview.py").returncode: return ["preview.py stopped; its reason stands above"]
    done = step("check.py", show=True)
    if done.returncode and "WRONG" not in done.stdout: return ["check.py stopped; its reason stands above"]
    bad += [x.removeprefix("WRONG ") for x in done.stdout.splitlines() if x.startswith("WRONG") and WAITS not in x]
    changed = [x[3:] for x in git(copy, "status", "--porcelain", "-uall").splitlines()]
    return bad + [f"changed outside website/: {x}" for x in changed if not x.startswith("website/")]


ASKED = """import json, figures as F
stops, untested, (ok, _), cat, tested = [], [], F.included(F.snapshot()), F.provenance.catalogue(F.REPO), F.tested()
for i in ok:
    rec = F.provenance.records_of(F.provenance.config(F.REPO / "pipelines" / f"{i}.yaml"), cat)[0]
    for ask in (lambda: F.frequency(rec), lambda: F.candidate(i, rec)):
        try: said = ask()
        except SystemExit as e: stops.append(str(e))
    if not stops and said and tested.get(i, {}).get("url") != said: untested.append(i)
print(json.dumps({"stops": stops, "untested": untested}))"""


def asked(copy):
    """stops: what the build does not know yet about new sources, a wording or an address. untested: sources whose own address nobody has asked yet, so the page has only their info page."""
    return json.loads(subprocess.run([sys.executable, "-c", ASKED], capture_output=True, text=True, check=True, cwd=copy / "website").stdout)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=pathlib.Path)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--same-snapshot", action="store_true")
    p.add_argument("--ask-nobody", action="store_true")
    p.add_argument("--accept", action="append", default=[])
    p.add_argument("--tiles")
    p.add_argument("--results", type=pathlib.Path)
    p.add_argument("--copy", type=pathlib.Path)
    args = p.parse_args()
    folder = args.folder.expanduser().resolve()
    if bad := finished(folder): sys.exit("\n".join(["Not a finished edition:", *bad]))
    if dirty := git(REPO, "status", "--porcelain").strip():
        if not args.dry_run: sys.exit(f"Commit these first, because the work starts from the last commit:\n{dirty}")
        print(f"note: not committed, so not in this try:\n{dirty}")
    if args.copy and args.copy.exists(): sys.exit(f"{args.copy} exists already")
    with tempfile.TemporaryDirectory(prefix="edition-") as own:
        copy = args.copy.expanduser().resolve() if args.copy else pathlib.Path(own) / "repo"
        subprocess.run(["git", "clone", "-q", "--shared", str(REPO), str(copy)], check=True)
        if git(copy, "rev-parse", "HEAD") != git(REPO, "rev-parse", "HEAD"): sys.exit("the copy is not the commit that is checked out here")
        old, bad = state(copy / "website"), work(copy, folder, args)
        if "website/public/index.html" in git(copy, "status", "--porcelain"):  # else it did not get as far as the pages
            print("\n== what changes")
            for what, was, now in changes(old, state(copy / "website")): print(f"{what}: {was} -> {now}" if was != "" else f"{what}: {now}")
            if args.dry_run and (new := asked(copy)["untested"]): print(f"addresses to test, which the run without --dry-run does: {len(new)}: {', '.join(new)}")
        if bad: sys.exit("\n".join(["\nSTOPPED, nothing was changed here" + (", except website/downloads.json, which has the publishers' answers of this run:" if git(REPO, "status", "--porcelain", "website/downloads.json").strip() else ":"), *bad]))
        files = [x[3:] for x in git(copy, "status", "--porcelain", "-uall").splitlines()]
        if args.dry_run: print(f"\nDRY RUN, nothing was changed here. {len(files)} files would change: {', '.join(files)}")
        else:
            for f in files:
                if (copy / f).is_file():
                    (REPO / f).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(copy / f, REPO / f)
                else: (REPO / f).unlink()
            print(f"\n{len(files)} files changed: {', '.join(files)}")
        print(f"""
Left for the day:
1. look at the change and commit it
2. send the edition: rst/publish_r2.py, and the tiles of the map if they are new
3. uv run python website/our_files.py --show      asks for every file at its address; only then does check.py agree
4. uv run python website/release.py --dry-run     builds and checks again
5. uv run python website/release.py, then look, commit and push in the public repo""")


if __name__ == "__main__":
    main()
