"""Which publishers have words of their own on warranty or liability, and whether a release leads to them.

    python -m rst.disclaimers rst/release_seventh_batch.csv

Looks for such words in the newest saved copies of the terms of each source with take = yes, and compares with release_disclaimers.yaml. A source with the words that
stands neither under `pages` nor under `none` is a failure: read the copy, then add it. Saved copies that cannot be read are named. No request is made."""
import argparse
import csv
import functools
import html
import json
import pathlib
import re
import sys

import yaml

from . import places as on_disk
from . import provenance

REPO = pathlib.Path(__file__).parent.parent
WORDS = re.compile(r"\bas[ -]is\b|warrant|\bliab|disclaim|no responsib|no[t]? guarante|own risk|haftung|gewähr|haftet|garant|sorumlu|responsabili|aansprakelijk|ansvar|vastuu|odpovědnost|zodpovedn|odpowiedzialno|odgovornost"
                   r"|atsakomyb|免責|保証|責任|擔保|책임", re.I)


@functools.cache
def judged(repo):
    path = repo / "rst/release_disclaimers.yaml"
    return {"pages": {}, "none": {}} | (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {})


def page_of(repo, source):
    """The page with the publisher's own words on warranty or liability, or None."""
    return judged(repo)["pages"].get(source)


def text_of(path):
    """The words of a saved copy, or None if this program cannot read it."""
    data = path.read_bytes()
    if data[:4] == b"%PDF":
        try:
            import pypdf
            return " ".join(page.extract_text() or "" for page in pypdf.PdfReader(path).pages)
        except Exception:
            return None
    if b"\0" in data[:1000]:
        return None
    text = data.decode("utf-8", "replace")
    return provenance.words(html.unescape(text.replace("\\n", " ").replace('\\"', '"')))


def look(folder):
    """({name of a saved copy: the words found, with some around them}, [copies that cannot be read])"""
    found, unread = {}, []
    saved = json.loads((folder / "evidence.json").read_text()) if (folder / "evidence.json").exists() else []
    for name, path in {provenance.name_of(e): folder / e["file"] for e in saved}.items():
        text = text_of(path) if path.exists() else None
        if text is None:
            unread.append(name)
        elif m := WORDS.search(text):
            found[name] = re.sub(r"\s+", " ", text[max(0, m.start() - 60):m.end() + 100])
    return found, unread


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("list", type=pathlib.Path, help="CSV with source and take")
    a = a.parse_args()
    data, cat, known, bad = on_disk.folder("RST_DATA"), provenance.catalogue(REPO), judged(REPO), []
    with open(a.list, newline="", encoding="utf-8") as fh:
        sources = [r["source"] for r in csv.DictReader(fh) if r["take"] == "yes"]
    linked = there = 0
    for s in sources:
        cfg = provenance.config(REPO / f"pipelines/{s}.yaml")
        found, unread = look(provenance.raw_folder(cfg, data) / "licence")
        if unread:
            print(f"{s}: not read: {', '.join(unread)}")
        if page := page_of(REPO, s):
            lic = provenance.records_of(cfg, cat)[1][0]["license"]
            there, linked = there + 1, linked + (page in (lic["url"], lic["dataset_terms_url"]))
        elif found and s not in known["none"]:
            bad.append(s)
            print(f"{s}: not in release_disclaimers.yaml", *(f"\n    {n}: {t}" for n, t in found.items()))
    print(f"{len(sources)} sources: {there} with words of the publisher's own on warranty or liability; {linked} of these had the page as license or terms anyway, {there - linked} get it from release_disclaimers.yaml alone; "
          f"{len(bad)} to be judged")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
