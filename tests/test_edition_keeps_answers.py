"""website/edition.py asks the publishers once: the answers stay when a later step stops, as on 2026-12-23, when the folder of the edition was moved during the run."""
import argparse
import importlib.util
import json
import pathlib

import pytest

SITE = pathlib.Path(__file__).resolve().parents[1] / "website"


def run(tmp_path, monkeypatch, **more):
    spec = importlib.util.spec_from_file_location("edition_under_test", SITE / "edition.py")
    E = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(E)
    here, copy = tmp_path / "here", tmp_path / "copy"
    for d in (here, copy):
        (d / "website").mkdir(parents=True)
        (d / "website/downloads.json").write_text("{}")
    (copy / "website/map_files.py").write_text("")
    (copy / "website/links.py").write_text("import pathlib; pathlib.Path(__file__).with_name('downloads.json').write_text('{\"a\": 1}')")
    (copy / "website/our_files.py").write_text("raise SystemExit('the folder is gone')")
    monkeypatch.setattr(E, "REPO", here)
    args = argparse.Namespace(**{"tiles": "x", "same_snapshot": True, "accept": [], "dry_run": False, "ask_nobody": False, "results": None} | more)
    return E.work(copy, tmp_path / "edition", args), json.loads((here / "website/downloads.json").read_text())


def test_answers_stay_when_a_later_step_stops(tmp_path, monkeypatch):
    bad, kept = run(tmp_path, monkeypatch)
    assert bad == ["our_files.py stopped; its reason stands above"] and kept == {"a": 1}


@pytest.mark.parametrize("how", ["ask_nobody", "dry_run"])
def test_nobody_is_asked(tmp_path, monkeypatch, how):
    assert run(tmp_path, monkeypatch, **{how: True})[1] == {}
