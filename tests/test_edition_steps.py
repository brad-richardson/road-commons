"""The two scripts that make an edition, handback/on-linux/edition.sh and website/new_edition.sh, with stand-ins for all that they start: the order, the stop at a fault, going on from there, and that nothing is sent without a yes."""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tarfile

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "website"))
ED, SITE = "2027-01-02.0", ["prepare", "snapshot", "ledger", "strokes", "match", "osm-strokes", "osm-match", "edition", "pack"]
STAND_IN = '#!/bin/bash\necho "{name} $*${{RULES:+ RULES=$RULES}}" >> "$CALLS"\n{more}\nif [ -e "$FAIL/{name}-$1" ]; then echo "fault of {name} $1"; exit 3; fi\n'


class Place:
    def __init__(self, tmp):
        self.repo, self.bin, self.work, self.calls, self.fail = tmp / "repo", tmp / "bin", tmp / "work", tmp / "calls", tmp / "fail"
        for d in (self.repo, self.bin, self.work, self.fail): d.mkdir()
        self.calls.touch()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("RST_", "GIT_"))} | {"PATH": f"{self.bin}:{os.environ['PATH']}", "CALLS": str(self.calls), "FAIL": str(self.fail), "ED": ED, "WORK": str(self.work), "PYTHONDONTWRITEBYTECODE": "1"}
        self.program("uv", "")

    def program(self, name, more, at=None):
        p = at or self.bin / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(STAND_IN.format(name=name, more=more)), p.chmod(0o755)

    def copy(self, *files):
        for f in files:
            (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / f, self.repo / f)

    def git(self, *a, at=None):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.org", "-C", str(at or self.repo), *a], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name="x"):
        with open(self.repo / name, "a") as f: f.write("x\n")
        self.git("add", "-A"), self.git("commit", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def run(self, script, *flags, bash="bash", **env):
        self.calls.write_text("")
        r = subprocess.run([bash, script, *flags], cwd=self.repo, env=self.env | env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr, self.calls.read_text().splitlines()


@pytest.fixture
def server(tmp_path):
    p = Place(tmp_path)
    p.copy("handback/on-linux/edition.sh", "handback/on-linux/steps.sh")
    p.program("run.sh", "", p.repo / "handback/on-linux/run.sh"), p.program("site.sh", "", p.repo / "handback/on-linux/site.sh")
    (p.repo / "rst").mkdir()
    (p.repo / "rst/publish_r2.py").write_text('import os, sys\nopen(os.environ["CALLS"], "a").write("publish " + " ".join(sys.argv[1:]) + "\\n")\nprint("3 files\\nNOTHING WAS SENT")\n')
    p.env |= {"BEFORE": "2026-12-25.0", "LIST": "new.csv", "EARLIER": "old.csv"}
    for f in ("coverage/points/world", "site/map/overture_limits/world"): (p.work / f).mkdir(parents=True)
    p.git("init", "-q"), p.commit()
    return p


EDITION, NEW = "handback/on-linux/edition.sh", "website/new_edition.sh"


def test_the_server_s_steps_in_order_and_nothing_is_sent(server):
    head = server.git("rev-parse", "HEAD")
    code, said, calls = server.run(EDITION)
    assert code == 0 and calls[0] == "uv run -q --frozen python check.py" and set(calls[1:3]) == {"run.sh ready", "run.sh tests"}
    assert calls[3:6] == ["run.sh build", "run.sh check", "run.sh compare"] and calls[6:-1] == [f"site.sh {s} RULES={head}" for s in SITE] and calls[-1] == f"publish {server.work}/release --edition {ED}"
    assert "NOT SENT" in said and "log in" not in said
    code, _, calls = server.run(EDITION)
    assert code == 0 and calls == [f"publish {server.work}/release --edition {ED}"]
    code, said, calls = server.run(EDITION, "--upload")
    assert code == 0 and calls == [f"publish {server.work}/release --edition {ED} --upload"] and "raw_copy.sh copy" in said
    assert "sent before" in server.run(EDITION)[1] and server.run(EDITION, "--upload")[2] == []


def test_it_stops_at_a_fault_and_goes_on_from_there(server):
    (server.fail / "run.sh-check").touch()
    code, said, calls = server.run(EDITION, "--upload")
    assert code == 3 and "fault of run.sh check" in said and "STOPPED at: check" in said and calls[-1] == "run.sh check"
    built = server.git("rev-parse", "HEAD")
    server.commit("a reason")  # after the build: no step before it is asked again, and the site takes the rules of the build
    (server.fail / "run.sh-check").unlink(), (server.fail / "site.sh-match").touch()
    code, _, calls = server.run(EDITION)
    assert code == 3 and calls == ["run.sh check", "run.sh compare", *(f"site.sh {s} RULES={built}" for s in SITE[:5])]
    code, said, calls = server.run(EDITION, "--list")
    assert code == 0 and calls == [] and "done  site-strokes: " in said and "      site-match\n" in said
    (server.fail / "site.sh-match").unlink()
    code, _, calls = server.run(EDITION, "--from", "site-snapshot")
    assert code == 0 and calls[0].startswith("site.sh snapshot") and len(calls) == len(SITE)


def test_a_fault_of_ready_and_one_of_the_tests_come_in_one_run(server):
    for f in ("run.sh-ready", "run.sh-tests"): (server.fail / f).touch()
    code, said, calls = server.run(EDITION)
    assert code == 1 and "fault of run.sh ready" in said and "fault of run.sh tests" in said and "run.sh build" not in calls
    for f in server.fail.iterdir(): f.unlink()
    (server.fail / "run.sh-build").touch()
    code, _, calls = server.run(EDITION)
    assert code == 3 and len(calls) == 3 and calls[-1] == "run.sh build"  # the same commit: the pages were looked at before
    server.commit("another rule")
    code, said, calls = server.run(EDITION)
    assert "before was done with another commit: again" in said and len(calls) == 4 and calls[0].startswith("uv ")


def test_lists_measured_again_are_committed_first(server):
    server.program("run.sh", 'if [ "$1" = ready ]; then echo new > lists; fi', server.repo / "handback/on-linux/run.sh"), server.commit()
    code, said, calls = server.run(EDITION)
    assert code == 1 and "commit them" in said and "run.sh build" not in calls
    code, said, calls = server.run(EDITION)  # not without the commit
    assert code == 1 and "commit them" in said and "run.sh build" not in calls


def test_what_the_site_needs_is_looked_for_before_the_build(server):
    """On 2026-12-25 the tables were built for 44 minutes before a missing folder of the map stopped the site's first step."""
    (server.work / "site/map/overture_limits/world").rmdir()
    code, said, calls = server.run("handback/on-linux/edition.sh")
    assert code != 0 and "missing for the site" in said and not [c for c in calls if c.startswith("run.sh")]


def test_what_cannot_be_is_refused(server):
    assert server.run(EDITION, "--publish")[0] == 2 and server.run(EDITION, "--from", "nothing")[0] == 2 and server.run(EDITION, "--upload", OUT="faster")[0] == 2 and server.run(EDITION, "--send")[0] == 2
    assert server.run(EDITION, LIST="")[0] != 0 and server.run(EDITION, "--publish")[2] == []


def test_ready_and_build_are_two_steps_of_run_sh_and_trial_is_both(tmp_path):
    p = Place(tmp_path)
    p.copy("handback/on-linux/run.sh")
    p.git("init", "-q"), p.commit()
    script, asked = "handback/on-linux/run.sh", lambda calls: [c.split("rst.release ")[1].split()[0] for c in calls]
    code, said, calls = p.run(script, "ready", BEFORE="2026-12-25.0", LIST="new.csv")
    assert code == 0 and asked(calls) == ["ready"] and f"--previous {p.work}/release/2026-12-25.0/index.csv" in calls[0], said
    code, said, calls = p.run(script, "trial", BEFORE="none")
    assert code == 0 and asked(calls) == ["ready", "build"] and "--previous none" in calls[1], said
    p.program("uv", 'case "$*" in *" ready "*) exit 1 ;; esac')
    code, said, calls = p.run(script, "trial")
    assert code == 1 and asked(calls) == ["ready"]
    (p.work / "release" / ED).mkdir(parents=True)
    code, said, calls = p.run(script, "build")
    assert code == 1 and calls == [] and "is there already" in said
    (p.repo / "y").touch()
    assert "not committed" in p.run(script, "ready")[1]


@pytest.fixture
def mac(tmp_path):
    p = Place(tmp_path)
    p.copy(NEW, "handback/on-linux/steps.sh", "rst/publish_map.py", "rst/bucket.py")
    shared, out, public = tmp_path / "shared", tmp_path / "out", tmp_path / "public"
    for f in ("points/a", "borders.parquet", "overture_limits/a", "overture_outlines/a", "tmp/outlines-overture.pmtiles"): (shared / f).parent.mkdir(parents=True, exist_ok=True), (shared / f).write_text("x")
    for f in ("snapshot.json", "strokes.json", "public_ids.json", "public_records.json", "tiles14/world/a.parquet", "osm_figures/tiles14/a", "osm_figures/pairs/a", "osm_figures/sources.json", f"edition/{ED}/index.csv"):
        (out / f).parent.mkdir(parents=True, exist_ok=True), (out / f).write_text("x")
    with tarfile.open(tmp_path / "r.tar.gz", "w:gz") as t: t.add(out, ".")
    p.program("again.sh", f'echo "SKIP=$SKIP" >> "$CALLS"; mkdir -p "$COVERAGE_MAP/page"; echo tiles > "$COVERAGE_MAP/page/coverage-1.pmtiles"', p.repo / "coverage_map/again.sh")
    sha = hashlib.sha256(b"tiles\n").hexdigest()
    (p.repo / "website/map_files.json").write_text(json.dumps({"name": f"coverage-{sha[:12]}.pmtiles", "bytes": 6, "sha256": sha})), (p.repo / "website/our_files.json").write_text(json.dumps({"edition": ED}))
    p.program("uv", """case "$*" in
*edition.py*) echo new >> website/page ;;
*our_files.py*) echo new >> website/page ;;
*latest.json*) cat "$FAIL/../online" ;;
*map_files.py*--check*) [ -e "$FAIL/../tiles-sent" ] || exit 1 ;;
esac""")
    (tmp_path / "online").write_text("2026-12-25.0\n")
    p.git("init", "-q"), p.commit()
    p.git("init", "-q", "--bare", str(tmp_path / "far")), p.git("init", "-q", str(public)), (public / "a").write_text("x"), p.git("add", "-A", at=public), p.git("commit", "-qm", "x", at=public)
    p.git("remote", "add", "origin", str(tmp_path / "far"), at=public), p.git("push", "-qu", "origin", "HEAD", at=public)
    p.env |= {"RESULTS": str(tmp_path / "r.tar.gz"), "SHA256": hashlib.sha256((tmp_path / "r.tar.gz").read_bytes()).hexdigest(), "COVERAGE_MAP": str(shared), "PUBLIC": str(public)}
    return p


@pytest.mark.skipif(not shutil.which("shasum"), reason="shasum is a program of the Mac")
def test_the_site_s_steps_and_each_yes(mac):
    code, said, calls = mac.run(NEW)
    assert code == 1 and "Look at the change" in said and [c.split()[0] for c in calls] == ["again.sh", "SKIP=osm-strokes", "uv"] and calls[0] == "again.sh pyramid"
    assert "website/edition.py" in calls[2] and f"--results {mac.work}/results --tiles coverage-1.pmtiles" in calls[2]
    assert (mac.work / "map/points").is_symlink() and (mac.work / "map/tiles14/world/a.parquet").is_file() and not list((mac.work.parent / "shared").glob("page"))
    mac.commit("the pages")
    code, said, calls = mac.run(NEW, "--publish")  # a yes to the page is none to the upload
    assert code == 0 and "NOT DONE: the upload" in said and calls == []
    code, said, calls = mac.run(NEW, "--upload")
    assert code == 1 and "map/coverage-" in said and "NOTHING WAS SENT" in said and "publish_map.py <folder>/map_files.json <folder> --lists" in said and "online is" not in said  # the server sends them
    (mac.work.parent / "tiles-sent").touch()
    code, said, calls = mac.run(NEW, "--upload")
    assert code == 1 and "online is 2026-12-25.0" in said and not any("our_files" in c for c in calls)
    (mac.work.parent / "online").write_text(ED + "\n")
    code, said, calls = mac.run(NEW, "--upload")
    assert code == 1 and "STOPPED at: look-again" in said and any("our_files.py --show" in c for c in calls)
    mac.commit("the list of our files")
    code, said, calls = mac.run(NEW)
    assert code == 0 and "NOT DONE: the copy" in said and calls == [f"uv run -q python website/release.py --dry-run {mac.env['PUBLIC']}"]
    public = pathlib.Path(mac.env["PUBLIC"])
    (public / "b").write_text("x")
    code, said, calls = mac.run(NEW, "--publish")
    assert code == 1 and calls == [f"uv run -q python website/release.py {public}"] and "commit and push in" in said
    mac.git("add", "-A", at=public), mac.git("commit", "-qm", "y", at=public)
    assert mac.run(NEW)[0] == 1  # committed, not pushed
    mac.git("push", "-q", at=public)
    code, said, calls = mac.run(NEW)
    assert code == 0 and said.endswith(f"{ED} is online\n") and [c for c in calls if "programs.py" in c or "addresses.py" in c] == calls[1:] and len(calls) == 3


@pytest.mark.skipif(not shutil.which("shasum"), reason="shasum is a program of the Mac")
def test_another_file_than_the_server_s_is_not_unpacked(mac):
    code, said, calls = mac.run(NEW, SHA256="0" * 64)
    assert code == 1 and calls == [] and not (mac.work / "results").exists() and "has the SHA-256" in said
    assert "this is not the edition" in mac.run(NEW, ED="2027-01-03.0")[1]


def test_what_comes_from_the_server_goes_into_the_copy(tmp_path):
    import edition
    p = Place(tmp_path)
    for d in ("areas", "website"): (p.repo / d).mkdir()
    (p.repo / "areas/coverage.csv").write_text("of the edition\n")
    p.git("init", "-q"); built = p.commit()
    (p.repo / "areas/coverage.csv").write_text("of the next one\n"), p.commit()
    r = tmp_path / "results"
    r.mkdir()
    assert "our_files.json" in edition.from_server(p.repo, r, [])[0]
    for name, text in {"snapshot.json": json.dumps({"commit": built}), "attributes.csv": "a\n", "losses.txt": "aa: gone\nbb: fewer km\n", "our_files.json": "{}"}.items(): (r / name).write_text(text)
    assert [x.partition(" (")[0] for x in edition.from_server(p.repo, r, ["aa"])] == ["bb: fewer km"] and p.git("status", "--porcelain") == ""
    assert edition.from_server(p.repo, r, ["aa", "bb"]) == [] and (p.repo / "website/coverage.csv").read_text() == "of the edition\n" and (p.repo / "website/our_files.json").read_text() == "{}"
    (r / "snapshot.json").write_text(json.dumps({"commit": "0" * 40}))
    assert "which is not here" in edition.from_server(p.repo, r, ["aa", "bb"])[0]


def test_what_reads_our_settings_has_the_library_for_it():
    """rst/places.py reads YAML. again.sh gives each script its libraries by hand, and one without this library stopped the site of an edition at its first step."""
    calls = re.findall(r"^py \S+ (\S+) (\S+)", (REPO / "coverage_map/again.sh").read_text(encoding="utf-8"), re.M)
    assert len(calls) > 5 and [script for libraries, script in calls if "pyyaml" not in libraries.split(",")] == []


def test_the_map_leaves_out_what_the_server_made(tmp_path):
    p = Place(tmp_path)
    p.copy("coverage_map/again.sh")
    (tmp_path / "map/page").mkdir(parents=True), (tmp_path / "map/page/coverage-1.pmtiles").touch()
    code, said, calls = p.run("coverage_map/again.sh", "pyramid", COVERAGE_MAP=str(tmp_path / "map"), SKIP="osm-strokes osm-match comparison")
    assert code == 0 and [c.split(".py")[0].rpartition("/")[2] for c in calls] == ["pyramid", "assemble", "outlines"], said
