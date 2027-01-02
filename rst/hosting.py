"""Our addresses: of the site, of the files, and those of before. hosting.yaml is the one place where they stand."""
import pathlib, re, urllib.parse

import yaml

PATH = pathlib.Path(__file__).resolve().parent / "hosting.yaml"
NOT_SET = "https://ADDRESS-NOT-SET"


def read(path=PATH):
    said = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
    two = lambda d: {k: (d.get(k) or NOT_SET).rstrip("/") for k in ("site", "base")}
    return two(said) | {"before": two(said.get("before") or {}) | {"editions": [str(x) for x in (said.get("before") or {}).get("editions") or []]}}


NOW = read()
GEOCODER = yaml.safe_load(PATH.read_text(encoding="utf-8"))["geocoder"]
SITE, BASE, BEFORE = NOW["site"], NOW["base"], NOW["before"]
OLD = re.compile("|".join(re.escape(urllib.parse.urlsplit(BEFORE[k]).netloc) + r"[\w./%-]*" for k in ("site", "base")))


def today(url):
    """The address of the same file at BASE, for one that an old edition gives."""
    return BASE + url.removeprefix(BEFORE["base"]) if url.startswith(BEFORE["base"] + "/") else url


def old_in(text, edition=None):
    """The old addresses in a text that should have none. An edition from before the move may hold them."""
    return [] if edition in BEFORE["editions"] else sorted(set(OLD.findall(text)))
