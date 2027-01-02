"""website/release.py: which names of sources may stand in the public repo."""
import importlib.util, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_a_source_that_left_an_edition_and_is_named_in_the_public_list_is_no_secret(monkeypatch):
    """On 2026-12-25 the search for private text stopped at eight share-alike sources: they had left the edition, and the weekly check's list and its history still had them."""
    before, path = dict(sys.modules), list(sys.path)
    spec = importlib.util.spec_from_file_location("release_of_the_site", ROOT / "website/release.py"); R = importlib.util.module_from_spec(spec)
    try: spec.loader.exec_module(R)
    finally:
        sys.path[:] = path
        for n in set(sys.modules) - set(before):
            if n in ("figures", "map_files", "private_text"): del sys.modules[n]
    monkeypatch.setattr(R, "git", lambda *a: "")
    left = {x["id"] for x in json.loads((ROOT / "website/repo/datasets.json").read_text(encoding="utf-8")) if x["share_alike"]}
    out = R.in_an_edition("anywhere")
    assert left and left <= out
    a = sorted(left)[0]; unknown = next(i for i in R.ids() if i not in out and i.count("_") > 2)
    assert R.search("checks/sources.json", f'"{a}"', R.ids(), out) == [] and R.search("checks/sources.json", f'"{unknown}"', R.ids(), out)
