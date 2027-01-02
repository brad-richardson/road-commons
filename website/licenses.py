"""Which licenses the page may take a source with. The decisions stand in website/licenses.csv, one line for each license that is no standard one or has no version.

uv run python website/licenses.py     what each open question decides: which sources go with a no, and which as soon as RULE is on. Reads no disk, changes nothing

licenses.csv: license (the id in sources/*.yaml), decided (yes, no or open), by, on (who said yes or no, and the day), live (the day on which a source with it was seen on the live page, else empty), note.
A standard license is never touched. A license that the edition's list hands out (take=yes) is decided by that; one without a line is open.
no                      a source with it is not listed, whatever RULE says
open, and not live      not listed if RULE is on
yes, or open and live   listed
website/snapshot.py asks this module, so after a decision: the line in licenses.csv, then snapshot.py and what follows it (README.md)."""
import csv, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
FILE = HERE / "licenses.csv"
RULE = False  # the switch. Off: a source with an open license is listed, for the preview


def standard(license):
    return bool(license) and not license.startswith("LicenseRef-")


def decisions(path=None):
    """{license: its line}. Stops at a line that nobody can answer for."""
    out = {}
    with open(path or FILE, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            name, wrong = r["license"], ""
            if standard(name) or not name: wrong = "is a standard license or has no name; it needs no line"
            elif name in out: wrong = "stands there twice"
            elif r["decided"] not in ("yes", "no", "open"): wrong = f"decided is {r['decided']!r}, and not yes, no or open"
            elif r["decided"] != "open" and not (r["by"] and re.fullmatch(r"\d{4}-\d\d-\d\d", r["on"])): wrong = "a yes or no needs `by` and the day in `on`"
            if wrong: raise SystemExit(f"licenses.csv: {name or 'a line'}: {wrong}")
            out[name] = r
    return out


def out_for(names, said, handed_out=frozenset(), rule=None):
    """Why a source with these licenses is not listed: "no", "open", or "" if it is. handed_out: the licenses of what the edition hands out."""
    found = set()
    for name in names:
        if standard(name): continue
        line = said.get(name, {"decided": "yes" if name in handed_out else "open", "live": ""})
        if line["decided"] == "no": found.add("no")
        elif line["decided"] == "open" and not line["live"] and name not in handed_out: found.add("open")
    return "no" if "no" in found else "open" if "open" in found and (RULE if rule is None else rule) else ""


def of(records):
    return {r["license"].get("spdx") or "" for r in records}


def handed_out(names, taken, said):
    """The licenses of the sources that the edition hands out. names: {source: its licenses}. A no to one of them cannot stand beside its files."""
    if both := sorted(i for i in taken if any(said.get(n, {}).get("decided") == "no" for n in names.get(i, ()))):
        raise SystemExit(f"licenses.csv says no, but the edition's list hands out {', '.join(both)}: decide on the list first")
    return {n for i in taken for n in names.get(i, ())}


def main():
    import figures, snapshot
    cat, said = figures.provenance.catalogue(figures.REPO), decisions()
    listed = figures.included(figures.snapshot())[0]
    names = {p.stem: of(figures.provenance.records_of(figures.provenance.config(p), cat)[1]) for p in figures.REPO.glob("pipelines/*.yaml") if not p.name.startswith(".")}
    ours = handed_out(names, snapshot.taken(), said)
    print(f"RULE is {'on' if RULE else 'off'}")
    for name in sorted({n for i in listed for n in names[i] if not standard(n) and n not in ours} | {n for n in said if n not in ours}):
        line, mine = said.get(name, {"decided": "open", "live": "", "by": "", "on": ""}), sorted(i for i in listed if name in names[i])
        print(f"{name}: {line['decided']}{' by ' + line['by'] + ' on ' + line['on'] if line['by'] else ''}, {'live' if line['live'] else 'not live'}\n    a no takes away: {', '.join(mine) or 'nothing'}"
              + (f"\n    RULE takes away: {', '.join(mine)}" if mine and out_for([name], said, ours, True) == "open" else ""))


if __name__ == "__main__":
    sys.path[:0] = [str(HERE.parent), str(HERE)]
    main()
