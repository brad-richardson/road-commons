"""Texts that stand where a road has no name or no number, from no_name.yaml, as SQL for the released form.

    uv run python -m rst.no_name <folder of an edition>     what each word takes away, with rows, and lines of the table that fit nothing"""
import functools, pathlib, re, sys

import yaml

from . import public_names
from .convert import connect, lit

FILE = pathlib.Path(__file__).with_name("no_name.yaml")
KEPT = {"names": "road_name_original", "refs": "road_ref_original"}  # where the publisher's text stays, in `extra`


@functools.cache
def table():
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


def expression(source, what, rules=None):
    """One regular expression for all words of a source. One, and not a list: with more than one thread DuckDB 2.0.1 makes a join of a long list, and the rows come out in another order."""
    rules = rules or table()
    of = [rules["everywhere"].get(what) or {}, (rules["only_in"].get(source) or {}).get(what) or {}]
    words = [re.sub(r"([^\w\s])", r"\\\1", w.lower()) for r in of for w in map(str, r.get("is", []))]
    return "|".join([*words, *(f"(?:{p})" for r in of for p in r.get("like", []))])


def is_none(source, what, column, rules=None):
    """SQL: the text of this column says that there is no name or number."""
    return f"coalesce(regexp_full_match(trim({column}), {lit(expression(source, what, rules))}, 'i'), false)"


def name(source, column="road_name", area="area", rules=None):
    """SQL: the name without what is none in it, and null if nothing is left. Spaces around it go too."""
    sql = f"trim({column})"
    for rule in (rules or table()).get("cut") or []:
        if source in rule["sources"]:
            done = sql
            for old, new in rule["steps"]:
                done = f"regexp_replace({done}, {lit(old)}, {lit(new)}, 'g')"
            sql = f"case when {area} = {lit(rule['area'])} then trim({done}) else {sql} end" if rule.get("area") else f"trim({done})"
    return f"case when not {is_none(source, 'names', column, rules)} then nullif({sql}, '') end"


def ref(source, column="road_ref", area="area", rules=None):
    """SQL: the road number, with the right sign, or null, where a rule of `refs` says so."""
    sql = column
    for rule in (rules or table()).get("refs") or []:
        if source in rule["sources"]:
            done = sql
            for old, new in rule["steps"]:
                done = f"regexp_replace({done}, {lit(old)}, {lit(new)})"
            sql = f"case when {area} = {lit(rule['area'])} and ({rule['rows']}) then nullif({done}, '') else {sql} end"
    return sql


def left_over(con, files):
    """[(what, text, rows)] of released tables of one source where the text was taken away."""
    src = f"read_parquet({files!r}, union_by_name = true)"
    return [(what, *r) for what, key in KEPT.items() for r in con.execute(f"select extra->>'{key}' t, count(*) from {src} where t is not null group by 1 order by 2 desc, 1").fetchall()]


def main(folder):
    con, by, seen = connect(), {}, {}
    for r in public_names.read(folder / "index.csv"):
        if (file := folder.parent / r["path"]).exists():
            by.setdefault(r["id"], []).append(str(file))
    for source, files in by.items():
        for what, text, n in left_over(con, files):
            seen.setdefault((source, what), []).append(text)
            print(f"{source}\t{what}\t{text}\t{n}")
    for source, rules in table()["only_in"].items():
        for what, rule in rules.items():
            for word in rule.get("is", []):
                if source in by and not any(str(word).lower() in t.lower().split(";") + [t.lower()] for t in seen.get((source, what), [])):
                    print(f"fits nothing: {source}, {what}: {word}")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
