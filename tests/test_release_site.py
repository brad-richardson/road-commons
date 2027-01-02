"""website/release.py: which names of sources may stand in the public repo."""
import importlib.util, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load():
    before, path = dict(sys.modules), list(sys.path)
    spec = importlib.util.spec_from_file_location("release_of_the_site", ROOT / "website/release.py"); R = importlib.util.module_from_spec(spec)
    try: spec.loader.exec_module(R)
    finally:
        sys.path[:] = path
        for n in set(sys.modules) - set(before):
            if n in ("figures", "map_files", "private_text"): del sys.modules[n]
    return R


def test_the_code_of_the_build_may_name_sources_and_folders_but_no_person_and_no_key():
    """Since 2027-01-02 the build's code lives beside the site. The site's search knows words such as pipelines/ and every id of a source, which code is full of."""
    R = load()
    assert R.in_code("rst/x.py", "pipelines/us_ut_roads.py reads sources/us.yaml on the buildhost; write to someone@roads.test or noreply@anthropic.com") == []
    at, home, key = "someone" + "@" + "dot.state.gov", "/Users" + "/somebody/dev", "https://x.test/a?token" + "=abcdefgh12345678"
    assert [b.split(": ")[1] for b in R.in_code("rst/x.py", f"{at} {home} {key}")] == ["email address", "key or token", "folder of a person"]
    assert R.of_the_site("docs/index.html") and R.of_the_site("README.md") and R.of_the_site("checks/status.csv") and not R.of_the_site("rst/refresh.py")


def test_only_the_folders_of_the_site_are_held_to_the_list(tmp_path, monkeypatch):
    R = load()
    for f in ("docs/index.html", "docs/notes.txt", "rst/anything.py"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True); (tmp_path / f).write_text("x")
    monkeypatch.setattr(R, "git", lambda *a: "guides/OLD.md\nrst/old.py\n")
    assert R.strangers(tmp_path) == ["docs/notes.txt", "guides/OLD.md"]


def test_a_source_that_left_an_edition_and_is_named_in_the_public_list_is_no_secret(monkeypatch):
    """On 2026-12-25 the search for private text stopped at eight share-alike sources: they had left the edition, and the weekly check's list and its history still had them."""
    R = load()
    monkeypatch.setattr(R, "git", lambda *a: "")
    left = {x["id"] for x in json.loads((ROOT / "website/repo/datasets.json").read_text(encoding="utf-8")) if x["share_alike"]}
    out = R.in_an_edition("anywhere")
    assert left and left <= out
    a = sorted(left)[0]; unknown = next(i for i in R.ids() if i not in out and i.count("_") > 2)
    assert R.search("checks/sources.json", f'"{a}"', R.ids(), out) == [] and R.search("checks/sources.json", f'"{unknown}"', R.ids(), out)
