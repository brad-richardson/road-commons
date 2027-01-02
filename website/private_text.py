"""The search for text that must not become public. check.py runs it over website/public/, release.py over the whole public repo with its history."""
import csv, io, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from rst import hosting, release  # noqa: E402

REPO_URL = "github.com/brad-richardson/road-commons"
# where the owner's GitHub name may stand; everywhere else it is a finding. The second is the site's old address, which only the history may have
FINE = (REPO_URL, hosting.BEFORE["site"].removeprefix("https://"))
# who runs the site, with the name's owner's yes (2026-12-24): this sentence, once, on about.html and nowhere else; until December 2026 it stood on credits.html, which the history has
RUN_BY = "Brad Richardson runs it as an independent project."
# our own tables: the id of the source is part of the address. check.py makes sure that each belongs to a listed source
OURS = re.compile(rf"(?:{re.escape(hosting.BASE)}|{re.escape(hosting.BEFORE["base"])})" + r"/\d{4}-\d\d(?:-\d\d[a-z]?(?:\.\d+)?)?/open/[\w./%-]+(?:\.parquet|/metadata\.json)")
PRIVATE = {**release.PRIVATE, "internal word": release.INTERNAL,
           "server or person": r"(?i)buildhost|\bbrad\b|richardson|private-net|scratchpad|external-disk|Closed SSD|\bpipelines?/|road-data-build|claude\.ai|session_\w{12}",
           "note from the catalogue": r"(?i)first reading only|is on hold:|redistribute:|superseded",
           "placeholder": r"\[contact\]|\[name\]|working title|noindex"}


def without_ids(text):
    """sources.csv without its first column and the one called `entry`, where the ids of the listed sources belong; check.py makes sure that no other id stands there."""
    head, *rows = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    return "\n".join(",".join(x for name, x in zip(head, row) if name not in ("id", "entry")) for row in rows)


def find(where, text, ids=()):
    old = [] if "in the history" in where or where.startswith("message of ") else [f"{where}: address from before the move: {x}" for x in hosting.old_in(text)[:3]]
    for good in FINE:
        text = text.replace(good, "")
    text = text.replace("guides/FOR-AGENCIES.md", "")  # a guide of the public repo, not our own list AGENCIES.md
    if where.rpartition("/")[2] == "about.html" or re.search(r"(?:about|credits)\.html in the history", where):
        text = text.replace(RUN_BY, "", 1)
    if "maplibre-gl" in where:  # the map software of others; it knows this kind of address, but holds none
        text = text.replace("file:/", "")
    text = text.replace('"US-TX":"', '"US-TX":"|', 1).replace("|Richardson|", "|")  # the city in Texas, which the search knows
    out = old + [f"{where}: {name}: {m[0]!r}" for name, rx in PRIVATE.items() for m in re.finditer(rx, text)]
    text = OURS.sub("", text)
    if where.rpartition("/")[2] == "index.html" or "index.html in the history" in where:  # the ids of the listed sources are the addresses of their entries; check.py makes sure that no other id stands there
        text = re.sub(r'(<li id="|<span id="|href="#)[a-z0-9_]+"', "", text)
    if where.rpartition("/")[2] == "credits.html" or "credits.html in the history" in where:  # Map credits lead to the same entries; check.py makes sure that each is listed
        text = re.sub(r'<li><a href="index\.html#[a-z0-9_]+"', "", text)
    if where.rpartition("/")[2] == "coverage.json" or "coverage.json in the history" in where:  # the map's sources by place; check.py makes sure that each is listed
        text = re.sub(r'"[a-z0-9_]+":\[', "", text)
    if "datasets.json" in where:  # check.py makes sure that the only ids there are those of the listed sources and of the share-alike ones that it names
        text = re.sub(r'\{"id": "[a-z0-9_]+"', "", text)
    if "sources.csv" in where and text.lstrip("\ufeff").startswith("id,"):
        text = without_ids(text)
    return out + [f"{where}: id of a source: {i}" for i in ids if i in text and re.search(rf"\b{re.escape(i)}\b", text)]
