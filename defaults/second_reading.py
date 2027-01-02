"""The second reading: makes question files that show the law but not our codes, and compares the answers.

uv run python defaults/second_reading.py questions <folder> <readers> [speed_limits.csv]   questions_1.md ... and key.json (not for readers)
uv run python defaults/second_reading.py compare <folder>                                 disputes.md for a judge, who is told neither whose codes are whose
uv run python defaults/second_reading.py verdicts <folder>                                writes the judges' codes into speed_limits.csv and lists what a person must look at

A question is one quoted passage of a law. All rows that rest on the same words are one question. Nobody rules on a passage that he has read as a reader."""
import collections, csv, hashlib, json, pathlib, random, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read_law

CODES = ("limit", "situation", "vehicle", "conditions", "applies")
BEFORE, AFTER = 1300, 900


def spans(text, quote):
    """Where the pieces of a quote stand in the text, however it is broken into lines."""
    out, at = [], 0
    for piece in re.split(r"\s*\[\.\.\.\]\s*", quote):
        letters = [re.escape(c) for c in re.sub(r"[\W_]+", "", piece)]
        if letters:
            pattern = re.compile(r"[\W_]*".join(letters), re.I)
            m = pattern.search(text, at) or pattern.search(text)
            if m:
                out.append((m.start(), m.end()))
                at = m.end()
    return out


def groups(rows):
    g = collections.defaultdict(list)
    for i, r in enumerate(rows):
        g[r["url"], r["section"], r["quote"]].append(i)
    return g


def questions(folder, readers, table):
    rows = list(csv.DictReader(open(table, encoding="utf-8")))
    by_url = collections.defaultdict(list)
    for n, ((url, section, quote), members) in enumerate(groups(rows).items(), 1):
        by_url[url].append((f"Q{n:04}", section, quote, members))
    key = {q: {"url": url, "section": s, "quote": t, "rows": m} for url, qs in by_url.items() for q, s, t, m in qs}
    (folder / "key.json").write_text(json.dumps({"rows": rows, "questions": key}, ensure_ascii=False))
    blocks, lost = [], []
    for url, qs in by_url.items():
        page = json.loads(read_law.path_of(url).with_suffix(".json").read_text())
        text, windows = page["text"], []
        for q, s, t, m in qs:
            found = spans(text, t)
            if not found:
                lost.append(q)
            for a, b in found:
                windows.append([max(0, a - BEFORE), min(len(text), b + AFTER)])
        joined = []
        for a, b in sorted(windows):
            if joined and a <= joined[-1][1] + 200:
                joined[-1][1] = max(b, joined[-1][1])
            else:
                joined.append([a, b])
        r = rows[qs[0][3][0]]
        out = [f"## {r['division'] or r['country']}{' ' + r['city'] if r['city'] else ''}: {r['statute']}", f"url: {url}", ""]
        out += [f"- **{q}** section {s}. Quoted words: \"{t}\"" for q, s, t, m in qs]
        out += [""] + [f"[text from character {a}]\n{text[a:b]}\n[end]\n" for a, b in joined]
        blocks.append(("\n".join(out), len(qs)))
    parts = [[[], 0] for _ in range(readers)]
    for block, n in sorted(blocks, key=lambda x: -len(x[0])):
        p = min(parts, key=lambda p: p[1])
        p[0].append((block, n))
        p[1] += len(block) + 400 * n
    for i, (p, size) in enumerate(parts, 1):
        (folder / f"questions_{i}.md").write_text("\n\n".join(b for b, _ in p))
        print(f"questions_{i}.md: {sum(n for _, n in p)} questions, {size} characters")
    if lost:
        print("quotes not found in the text:", lost)


def norm(c):
    limit = str(c.get("limit") if c.get("limit") is not None else "").strip()
    return (f"{float(limit):g}" if re.fullmatch(r"\d+(\.\d+)?", limit) else "",) + tuple(str(c.get(k) or "") for k in CODES[1:])


def answers(folder):
    out = {}
    for p in sorted(folder.glob("answers_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                out[a["q"]] = a | {"reader": p.stem.split("_")[1]}
    return out


def compare(folder):
    key, said = json.loads((folder / "key.json").read_text()), answers(folder)
    rows, tally, disputes, secret = key["rows"], collections.Counter(), collections.defaultdict(list), {}
    for q, k in key["questions"].items():
        ours = {}
        for i in k["rows"]:
            ours.setdefault(norm(rows[i]), []).append(i)
        if q not in said:
            tally["questions without an answer"] += 1
            continue
        theirs = {norm(c): c for c in said[q]["codes"]}
        for c, members in ours.items():
            tally["rows"] += len(members)
            tally["rows with the same five codes"] += len(members) * (c in theirs)
            for j, name in enumerate(CODES):
                tally[f"rows with a code that agrees on {name}"] += len(members) * any(t[j] == c[j] for t in theirs)
        if set(ours) == set(theirs):
            continue
        tally["questions in dispute"] += 1
        flip = random.Random(q).random() < 0.5
        x, y = (theirs, ours) if flip else (ours, theirs)
        law = lambda c: "; ".join(rows[i]["situation_law"] for i in ours[c]) if c in ours else ""
        lines = [f"### {q} section {k['section']}. Quoted words: \"{k['quote']}\""]
        labels = {}
        for name, side in (("A", x), ("B", y)):
            for n, c in enumerate(sorted(side), 1):
                labels[f"{name}{n}"] = {"codes": c, "ours": side is ours, "rows": ours[c] if side is ours else []}
                lines.append(f"- {name}{n}: " + " | ".join(v or "(none)" for v in c))
        secret[q] = labels
        disputes[said[q]["reader"]].append((k["url"], q, "\n".join(lines)))
    (folder / "labels.json").write_text(json.dumps(secret, ensure_ascii=False))
    for reader, items in disputes.items():
        (folder / f"disputes_{reader}.md").write_text("\n\n".join(t for _, _, t in items))
        print(f"disputes_{reader}.md: {len(items)} questions read by reader {reader}")
    for name, n in tally.items():
        print(f"{n:5} {name}")


def verdicts(folder):
    key, labels = json.loads((folder / "key.json").read_text()), json.loads((folder / "labels.json").read_text())
    said, tally, look = {}, collections.Counter(), []
    for p in sorted(folder.glob("verdicts_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                v = json.loads(line)
                said[v["q"]] = v
    table = list(csv.DictReader(open(HERE / "speed_limits.csv", encoding="utf-8")))
    id_of = lambda r: tuple(r[k] for k in ("country", "division", "city", "section", "url", "quote", "situation_law", "situation", "vehicle", "weight_over_t", "conditions", "applies", "limit"))
    place = {id_of(r): n for n, r in enumerate(table)}
    for q, items in labels.items():
        if q not in said:
            look.append(f"{q}: no verdict")
            continue
        v = said[q]
        for name, item in items.items():
            one = v["items"].get(name)
            side = "ours" if item["ours"] else "theirs"
            if not one:
                look.append(f"{q} {name}: no verdict for this item")
                continue
            tally[side, one["verdict"]] += len(item["rows"]) if item["ours"] else 1
            if item["ours"] and one["verdict"] == "wrong":
                for i in item["rows"]:
                    row = key["rows"][i]
                    if not one.get("should_be"):
                        look.append(f"{q} {name}: no such rule? {row['division'] or row['country']} {row['situation_law'][:80]} {row['limit']} | {v['why']}")
                        continue
                    want = one["should_be"]
                    if norm(want)[0] != norm(row)[0]:
                        look.append(f"{q} {name}: number {row['limit'] or '-'} -> {norm(want)[0] or '-'} {row['division'] or row['country']} {row['situation_law'][:80]} | {v['why']}")
                    if id_of(row) not in place:
                        look.append(f"{q} {name}: the row is not in the table any more")
                        continue
                    target = table[place[id_of(row)]]
                    for k in CODES[1:]:
                        if target[k] != want[k]:
                            tally["changed", k] += 1
                            target[k] = want[k]
        for m in v.get("missing") or []:
            look.append(f"{q}: missing {m} | {v['why']}")
    with open(HERE / "speed_limits.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, table[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(table)
    for k, n in tally.items():
        print(n, *k)
    print("\n".join(look))


def main():
    folder = pathlib.Path(sys.argv[2])
    if sys.argv[1] == "questions":
        questions(folder, int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else HERE / "speed_limits.csv")
    elif sys.argv[1] == "compare":
        compare(folder)
    elif sys.argv[1] == "verdicts":
        verdicts(folder)


if __name__ == "__main__":
    main()
