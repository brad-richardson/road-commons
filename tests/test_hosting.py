"""Our addresses stand in rst/hosting.yaml and nowhere else; the ones of before only where they are history."""
import json, pathlib, re, shutil, subprocess, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "website")]
from rst import hosting, provenance, public_names, release  # noqa: E402
from tests.test_provenance import con, done  # noqa: E402, F401  (fixtures)
from tests.test_release import released  # noqa: E402, F401

import private_text  # noqa: E402

BEFORE = hosting.BEFORE
# made by build.py from the setting, or a record of what was
WRITTEN = ("website/public/", "website/repo/README.md", "website/repo/COLUMNS.md", "website/screenshots/", "website/l10n/pt/")
HISTORY = {"rst/hosting.yaml", "AUDIT-origin.md", "BACKLOG.md", "handback/archive/first_release_files.csv", "handback/quietmap.md", "website/README.md"}


def test_the_addresses_stand_in_one_place():
    files = [f for f in subprocess.run(["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n") if f and not f.startswith(WRITTEN) and (REPO / f).is_file()]
    texts = {f: (REPO / f).read_text(encoding="utf-8", errors="ignore") for f in files if not f.startswith(("docs/", "checks/", "guides/")) and pathlib.Path(f).suffix in (".py", ".yaml", ".md", ".html", ".js", ".mjs", ".sql", ".csv", ".json", ".zone", "")}
    assert len(texts) > 300
    old = {f for f, t in texts.items() if hosting.old_in(t) and f not in HISTORY}
    if json.loads(texts["website/our_files.json"])["checked_at"] == BEFORE["base"]:  # until they are asked for at the new address
        old -= {"website/our_files.json"}
    assert old == {"website/roadcommons.org.zone"}  # www points to GitHub's own name for it
    assert f"$ORIGIN {hosting.SITE.removeprefix('https://')}." in texts["website/roadcommons.org.zone"]
    names = re.compile("|".join(re.escape(x) for x in (hosting.SITE, hosting.BASE)))
    assert {f for f, t in texts.items() if f.endswith((".py", ".html", ".sql", ".template.md")) and names.search(t)} == set()


def test_reading_the_setting(tmp_path):
    path = tmp_path / "hosting.yaml"
    assert hosting.read(path)["base"] == hosting.NOT_SET
    path.write_text("base: https://a.example/\n")
    assert hosting.read(path) == {"site": hosting.NOT_SET, "base": "https://a.example", "before": {"site": hosting.NOT_SET, "base": hosting.NOT_SET, "editions": []}}
    assert hosting.read()["before"]["editions"] == ["2026-12", "2026-12-22"] and hosting.today(BEFORE["base"] + "/2026-12/x") == hosting.BASE + "/2026-12/x"
    assert hosting.today(BEFORE["base"] + ".example/x") == BEFORE["base"] + ".example/x"


def test_old_addresses_only_in_old_editions_and_in_the_history():
    for old in (BEFORE["base"] + "/latest/index.csv", BEFORE["site"] + "/"):
        assert hosting.old_in(f"see {old}.") and hosting.old_in(old, "2027-01") and not hosting.old_in(old, "2026-12-22")
        assert private_text.find("index.html", old) and not private_text.find("docs/index.html in the history (abc)", old) and not private_text.find("message of abc", old)
    new = f"{hosting.BASE}/2027-01/open/europe/no/03/no_x/a.parquet {hosting.SITE}/"
    assert not hosting.old_in(new) and private_text.find("index.html", new, ["no_x"]) == []


@pytest.fixture
def released_twice(released, monkeypatch):  # noqa: F811
    """One edition as it was made before the move, and the next one with today's address."""
    home, data = released
    rel, repo = home.parent, home.parent.parent / "repo"
    shutil.rmtree(rel)
    read = lambda: {r["id"]: r for r in public_names.read(rel / "latest/index.csv")}["aa"]
    with monkeypatch.context() as m:
        m.setattr(release, "CHANGES", release.CHANGES.replace(hosting.SITE, BEFORE["site"]))
        m.setattr(hosting, "SITE", BEFORE["site"])
        release.build(rel, "2026-12", repo, data)
        first = read()
    assert BEFORE["site"] in (rel / first["path"]).with_name("metadata.json").read_text()
    release.build(rel, "2027-01", repo, data, previous=rel / "2026-12/index.csv")
    checked = {n: f for n, _, f in release.check(rel / "2027-01")}
    assert checked["no address from before the move"] == []
    monkeypatch.setitem(BEFORE, "editions", [])
    assert {n: f for n, _, f in release.check(rel / "2026-12")}["no address from before the move"]
    return first, read()


def test_a_move_changes_no_fingerprint(released_twice):
    first, second = released_twice
    assert first["fingerprint"] == second["fingerprint"] and (second["edition"], second["last_changed_in"]) == ("2027-01", "2026-12")
