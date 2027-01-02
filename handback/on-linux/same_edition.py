"""python handback/on-linux/same_edition.py <old edition> <new edition>     two builds of one edition, such as release/2026-12-25 and faster/2026-12-25: is every file the same?

Compares by SHA-256 every file in the two folders, `latest/` beside them where it is this edition on both sides, and the lists beside them (<edition>.*.csv). What differs is named: of index.csv the table and the column, of other
papers the first lines, of a table whether its rows, their order or only its metadata differ. Both have to have the same name, because the name stands in every table and paper. Reads only. Exit code 1: something differs.

A build writes no time and no day of its own, so nothing may differ. The check does: the day in <edition>.checks.csv and in the column decoded_in_full of <edition>.files.csv, and how many files came from memory. These three are left out."""
import csv, difflib, io, pathlib, re, sys

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2])]
from rst import provenance, public_names  # noqa: E402
from rst.convert import connect  # noqa: E402

KEY = ("id", "country", "state", "theme")
MEANT = {".checks.csv": lambda t: re.sub(r"; \d+ files came partly from memory and not from the disk", "", re.sub(r", on \d{4}-\d\d-\d\d", "", t)),
         ".files.csv": lambda t: re.sub(r"(?m),\d{4}-\d\d-\d\d$", ",", t)}


def files_of(home):
    """{name for people: path}"""
    here = {p.relative_to(home).as_posix(): p for p in home.rglob("*") if p.is_file() and not p.name.startswith("._")}
    beside = {p.name: p for p in home.parent.glob(f"{home.name}.*.csv")}
    latest = home.parent / "latest"
    says = latest / "latest.json"
    return here | beside | ({f"latest/{p.name}": p for p in latest.iterdir() if p.is_file() and not p.name.startswith("._")} if says.exists() and f': "{home.name}"' in says.read_text() else {})


def rows(text):
    """({key: row}, [keys in their order]) of an index.csv"""
    found = {tuple(r[k] for k in KEY): r for r in public_names.rows(io.StringIO(text))}
    return found, list(found)


def of_index(a, b):
    (old, first), (new, second) = rows(a), rows(b)
    out = [f"only in the {side}: {' '.join(k)}" for side, x, y in (("old", first, new), ("new", second, old)) for k in x if k not in y]
    for k in first:
        if k in new and old[k] != new[k]:
            out += [f"{' '.join(k)}, {c}: {old[k].get(c)!r:.150} and {new[k].get(c)!r:.150}" for c in {**old[k], **new[k]} if old[k].get(c) != new[k].get(c)]
    return out or (["the same tables in another order"] if first != second else ["the same tables and values, written otherwise"])


def of_text(a, b, most=4):
    lines = [x[:200] for x in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0) if not x.startswith(("---", "+++", "@@"))]
    return [x for sign in "-+" for x in [y for y in lines if y[0] == sign][:most]] or ["only the ends of the lines"]


def of_table(con, a, b):
    ma, mb = (provenance.read_metadata(con, p) for p in (a, b))
    out = [f"metadata: {', '.join(k for k in {**ma, **mb} if ma.get(k) != mb.get(k))}"] if ma != mb else []
    (ca, na, ha), (cb, nb, hb) = (provenance.content(con, p, ()) for p in (a, b))
    if ca != cb:
        out.append(f"columns: {sorted(set(ca) ^ set(cb)) or 'in another order'}")
    if na != nb:
        out.append(f"{na:,} rows and {nb:,}")
    elif ha != hb:
        out.append("other values, or the same rows in another order")
    return out or ["the same rows in the same order, packed otherwise"]


def compare(old, new):
    """[(file, [what differs])]"""
    a, b, out, con = files_of(old), files_of(new), [], None
    for name in sorted(a.keys() | b.keys()):
        if name not in a or name not in b:
            out.append((name, [f"only in the {'old' if name in a else 'new'}"]))
        elif provenance.sha256(a[name]) != provenance.sha256(b[name]):
            if name.endswith(".parquet"):
                con = con or connect()
                out.append((name, of_table(con, a[name], b[name])))
                continue
            x, y = (p.read_bytes().decode("utf-8", "replace") for p in (a[name], b[name]))
            if meant := MEANT.get(name.removeprefix(old.name)):
                x, y = meant(x), meant(y)
            if x != y:
                out.append((name, of_index(x, y) if name.endswith("index.csv") else of_text(x, y)))
    return out, len(a.keys() | b.keys())


def main(old, new):
    if old.name != new.name:
        sys.exit(f"{old.name} and {new.name}: the name of the edition stands in every file, so build the second one under the same name, in another folder")
    for p in (old, new):
        if not (p / "index.csv").exists():
            sys.exit(f"{p} is no edition: it has no index.csv")
    found, n = compare(old, new)
    for name, what in found:
        print(f"DIFFERS {name}" + "".join(f"\n        {x}" for x in what[:40]) + (f"\n        and {len(what) - 40} more" if len(what) > 40 else ""))
    tables = len(csv_rows := public_names.read(new / "index.csv"))
    print(f"{n} files, {len(found)} differ; {tables} tables in the new index, {sum((r.get('last_changed_in') or r['edition']) == new.name for r in csv_rows)} of them written anew in this edition")
    return bool(found)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*(pathlib.Path(p.rstrip("/")) for p in sys.argv[1:])))
