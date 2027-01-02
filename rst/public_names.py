"""The names of the columns in the lists that go out, where they differ from those in our own programs. Everything that writes or reads index.csv, SOURCES.csv, changes.csv, row_changes.parquet, attributes.csv,
metadata.json, latest.json or combined.json goes through here, so the programs keep one name for a thing whatever release they read. The columns of the tables are in overture_form.RENAMED.

`release`, `type` and `dataset` are Overture's words: its releases, the type of a feature, and `dataset` in the column `sources`. Releases up to 2026-12-26.0 have the names on the left in their files."""
import csv

PUBLIC = {"edition": "release", "theme": "type", "id": "dataset"}
OURS = {v: k for k, v in PUBLIC.items()}
GONE = {"share_alike": "false", "group": "open"}  # columns of the older lists that say the same in every row since there is no share-alike data


def out(columns):
    return [PUBLIC.get(c, c) for c in columns]


def going_out(d):
    """A dict of ours as it goes out."""
    return {PUBLIC.get(k, k): v for k, v in d.items() if k not in GONE}


def ours(d):
    """A row or a JSON object of any release, in the names of our programs."""
    return {OURS.get(k, k): v for k, v in d.items()}


def rows(fh):
    """The rows of index.csv of any release, from an open file or its lines."""
    return [GONE | ours(r) for r in csv.DictReader(fh)]


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return rows(fh)
