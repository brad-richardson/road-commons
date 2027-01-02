"""Draws a test (MEASURE.md): 150 official speed rows and 20 with a planted error, for judges who see the row and the law. "draw" takes the rows of the pilot, "draw-expansion" those of the expansion.

uv run --with pypdf python defaults/last_sample.py draw <folder>     rows.md for the judges, key.json (not for them); or draw-expansion
uv run --with pypdf python defaults/last_sample.py differ <folder>   differ.md for the third judge, from verdicts_1.jsonl and verdicts_2.jsonl
uv run --with pypdf python defaults/last_sample.py score <folder>    the result, with verdicts_3.jsonl"""
import csv, json, pathlib, random, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read_law
from second_reading import spans

SEED, REAL, FALSE = 20261226, 150, 20
SEED_EXPANSION, MOST = 20261227, 8  # no place has more than 8 of the 150
PILOT = {"US", "DE", "GB", "ES", "IT", "SE", "FI", "JP", "IN", "BR", "ZA"}  # all other countries, and Northern Ireland, are the expansion
THREE, FIVE = ("number", "situation", "vehicle"), ("number", "situation", "vehicle", "conditions", "applies")
COLUMN = {"number": "limit", "situation": "situation", "vehicle": "vehicle", "conditions": "conditions", "applies": "applies"}
# a false word that a hurried reader could take for the right one
SWAP = {"situation": {"general": "rural", "rural": "general", "built_up": "residence_district", "residence_district": "built_up", "business_district": "built_up", "motorway": "expressway", "motorway_rural": "motorway_urban",
                      "motorway_urban": "motorway_rural", "expressway": "motorway", "divided_any": "rural_divided", "undivided_any": "rural_undivided", "rural_divided": "divided_any", "state_highway": "county_road",
                      "county_road": "state_highway", "school_zone": "playground_zone", "bridge": "tunnel", "unpaved": "rural"},
        "vehicle": {"truck": "truck_trailer", "truck_trailer": "truck", "car_trailer": "car", "car": "all", "bus": "school_bus", "school_bus": "bus", "tractor": "other", "moped": "motorcycle", "motorcycle": "moped", "all": "car"}}


def place(r):
    return r["division"] or r["country"]


def in_expansion(r):
    return r["country"] not in PILOT or r["division"] == "GB-NIR"


def draw_expansion(folder):
    table = list(csv.DictReader(open(HERE / "speed_limits.csv", encoding="utf-8")))
    rows = [r for r in table if r["status"] == "official" and in_expansion(r)]
    readable = [r for r in rows if r["url"] and (p := read_law.path_of(r["url"]).with_suffix(".json")).exists() and spans(json.loads(p.read_text())["text"], r["quote"])]
    print(len(rows), "official rows in the expansion;", len(rows) - len(readable), "left out because no text of the law is kept")
    rnd = random.Random(SEED_EXPANSION)
    rnd.shuffle(readable)
    chosen, rest, count = [], [], {}
    for r in readable:
        if len(chosen) < REAL and count.get(place(r), 0) < MOST:
            chosen.append(r)
            count[place(r)] = count.get(place(r), 0) + 1
        else:
            rest.append(r)
    print(len(count), "places:", dict(sorted(count.items())))
    # a planted error must not be another true rule of the place
    true = {(place(r), r["situation"], r["vehicle"], r["conditions"], r["limit"]) for r in table}
    key = [{"row": r, "planted": ""} for r in chosen]
    for r in rest:
        n = len(key) - REAL
        if n == FALSE:
            break
        what = ("situation", "vehicle", "number")[n % 3]
        if what == "number" and not r["limit"] or what != "number" and r[what] not in SWAP[what]:
            continue
        false = dict(r)
        false[COLUMN[what]] = f"{float(r['limit']) + rnd.choice((-10, -5, 5, 10)):g}" if what == "number" else SWAP[what][r[what]]
        if (place(r), false["situation"], false["vehicle"], false["conditions"], false["limit"]) not in true:
            key.append({"row": false, "planted": what, "true": r[COLUMN[what]]})
    rnd.shuffle(key)
    write(folder, {f"E{n:03}": k for n, k in enumerate(key, 1)})


def draw(folder):
    used = {(r["place"], r["city"], r["section"], r["limit"]) for r in csv.DictReader(open(HERE / "sampled.csv", encoding="utf-8"))}
    rows = [r for r in csv.DictReader(open(HERE / "speed_limits.csv", encoding="utf-8")) if r["status"] == "official" and (place(r), r["city"], r["section"], r["limit"]) not in used]
    rnd = random.Random(SEED)
    chosen = rnd.sample(rows, REAL + FALSE)
    key = [{"row": r, "planted": ""} for r in chosen[:REAL]]
    for n, r in enumerate(chosen[REAL:]):
        false = dict(r)
        what = ("situation", "vehicle", "number")[n % 3]
        if what != "number" and r[what] not in SWAP[what]:
            what = "number"
        if what == "number" and not r["limit"]:
            what = "vehicle"
        false[COLUMN[what]] = f"{float(r['limit']) + rnd.choice((-10, -5, 5, 10)):g}" if what == "number" else SWAP[what].get(r[what], "motorhome")
        key.append({"row": false, "planted": what, "true": r[COLUMN[what]]})
    rnd.shuffle(key)
    print(len(rows), "rows to draw from")
    write(folder, {f"L{n:03}": k for n, k in enumerate(key, 1)})


def write(folder, key):
    (folder / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1))
    out, by_url, lost = [], {}, []
    for q, k in key.items():
        by_url.setdefault(k["row"]["url"], []).append(q)
    for url, qs in sorted(by_url.items()):
        text, windows = json.loads(read_law.path_of(url).with_suffix(".json").read_text())["text"], []
        r = key[qs[0]]["row"]
        out.append(f"## {place(r)}{' ' + r['city'] if r['city'] else ''}: {r['statute']}\nurl: {url}\n")
        for q in qs:
            r = key[q]["row"]
            weight = "".join(f", {a} {r[c]} t" for a, c in (("over", "weight_over_t"), ("to", "weight_to_t")) if r[c])
            out.append(f"- **{q}** section {r['section']}: {r['limit'] or '(no number)'} {r['unit']} | {r['situation']} | {r['vehicle']}{weight} | {r['conditions']} | {r['applies']}. Quoted words: \"{r['quote']}\"")
            found = spans(text, r["quote"])
            windows += [[max(0, a - 1300), min(len(text), b + 900)] for a, b in found]
            if not found:
                lost.append(q)
        joined = []
        for a, b in sorted(windows):
            if joined and a <= joined[-1][1] + 200:
                joined[-1][1] = max(b, joined[-1][1])
            else:
                joined.append([a, b])
        if any("picture" in key[q]["row"]["notes"] for q in qs):
            out.append(f"\nThe table of the cited section is only a picture in the law. Look at: {folder}/table_{place(r)}.png")
        out += [""] + [f"[text from character {a}]\n{text[a:b]}\n[end]\n" for a, b in joined]
    (folder / "rows.md").write_text("\n".join(out))
    print(len(key), "rows written;", len(by_url), "pages; not found in the text:", lost)


def said(folder, n):
    p = folder / f"verdicts_{n}.jsonl"
    return {v["q"]: v for v in (json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())} if p.exists() else {}


def differ(folder):
    one, two, out = said(folder, 1), said(folder, 2), []
    text = (folder / "rows.md").read_text().splitlines()
    for q in sorted(one):
        if any(one[q][k] != two[q][k] for k in THREE):
            line = next(t for t in text if t.startswith(f"- **{q}**"))
            pair = [one[q], two[q]]
            random.Random(q).shuffle(pair)
            show = lambda v: ", ".join(f"{k} {v[k]}" for k in FIVE) + f"; should be: {json.dumps(v.get('should_be'), ensure_ascii=False)}; why: {v['why']}"
            out.append(f"{line}\n  - X: {show(pair[0])}\n  - Y: {show(pair[1])}\n")
    (folder / "differ.md").write_text("\n".join(out))
    print(len(out), "rows for the third judge")


def score(folder):
    key, one, two, three = json.loads((folder / "key.json").read_text()), said(folder, 1), said(folder, 2), said(folder, 3)
    final = {q: three[q] if any(one[q][k] != two[q][k] for k in THREE) else one[q] for q in key}
    real, false = [q for q in key if not key[q]["planted"]], [q for q in key if key[q]["planted"]]
    ok = lambda v, words, names=THREE: all(v[k] in words for k in names)
    loose, strict = ("right", "allowed"), ("right",)
    print(f"{len(real)} rows. Number, situation and vehicle right: {sum(ok(final[q], loose) for q in real)}; with allowed as wrong: {sum(ok(final[q], strict) for q in real)}")
    for k in FIVE:
        print(f"  {k}: right {sum(final[q][k] == 'right' for q in real)}, allowed {sum(final[q][k] == 'allowed' for q in real)}, wrong {sum(final[q][k] == 'wrong' for q in real)}")
    for name, v in (("judge 1", one), ("judge 2", two), ("final", final)):
        print(f"  {name}: {sum(ok(v[q], loose) for q in real)} of {len(real)} right; planted errors found: {sum(v[q][key[q]['planted']] == 'wrong' for q in false)} of {len(false)}")
    print("rows on which the two judges differed:", sum(any(one[q][k] != two[q][k] for k in THREE) for q in real))
    for q in real:
        if not ok(final[q], strict, FIVE):
            r = key[q]["row"]
            print(q, place(r), r["section"][:40], "|", r["limit"], r["situation"], r["vehicle"], r["conditions"], r["applies"], "|", {k: final[q][k] for k in FIVE if final[q][k] != "right"}, "->", final[q].get("should_be"), "|", final[q]["why"])


if __name__ == "__main__":
    {"draw": draw, "draw-expansion": draw_expansion, "differ": differ, "score": score}[sys.argv[1]](pathlib.Path(sys.argv[2]))
