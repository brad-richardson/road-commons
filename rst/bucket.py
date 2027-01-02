"""The public bucket, for publish_r2.py, publish_combined.py and publish_map.py: what is in it, sending a file, copying one inside it, the list of what was sent, and reading back.

python3 rst/bucket.py > listing.csv     everything that is in it: key, bytes, modified (UTC), etag. Only reads. old_editions.py wants it

Stands alone like the three: Python 3.12 and `aws`, no packages. The storage key is two files that a person made in ~/.config/road-commons-r2: `credentials` with the profile road-commons, and `endpoint`. It is never printed or stored here; `aws` reads its file itself.
Nothing here deletes; there is no code for it."""
import argparse, collections, concurrent.futures, csv, datetime, hashlib, json, os, pathlib, random, subprocess, sys, threading, time, urllib.error, urllib.request

BUCKET, AT_ONCE = "road-commons", 4
FULL = 600_000_000_000  # bytes. Only a stop for the case that something goes wrong: the owner agreed to about 500 GB on 2026-12-25 (some $8 a month), which the editions that DECISIONS.md, 4, keeps should not reach
LARGEST = 500_000_000  # bytes of one table: the network in front of the bucket keeps copies of files up to 512 MB
PART = 8 * 1024 ** 2  # `aws` sends what is larger in parts of this size
LAST_PARTIAL = "2026-12-25.0"  # editions up to this one lack the tables that had not changed: their index points to the folder of an older one. Later ones are complete (DECISIONS.md, 4)
KEYS = pathlib.Path.home() / ".config/road-commons-r2"
TYPES = {"parquet": "application/vnd.apache.parquet", "csv": "text/csv; charset=utf-8", "json": "application/json; charset=utf-8", "md": "text/markdown; charset=utf-8", "txt": "text/plain; charset=utf-8",
         "xml": "text/plain; charset=utf-8", "html": "text/plain; charset=utf-8", "pdf": "application/pdf"}  # a publisher's page is shown as text, never run under our name
FOREVER, SHORT = "public, max-age=31536000, immutable", "public, max-age=300"
SENT = ("key", "bytes", "sha256", "state", "at")  # state: started, sent, wrong (it came with other bytes, and the next run sends it again)
Held = collections.namedtuple("Held", "bytes modified etag")


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


# ---- with the storage key

def ready(keys):
    """Stops if this computer cannot write to the bucket."""
    for part in ("credentials", "endpoint"):
        if not (keys / part).is_file():
            raise SystemExit(f"no storage key: {keys / part} is missing. A person makes it")


def aws(keys, *args):
    """What `aws` answers. No checksums of the newer kind, which R2 does not take in every case: we compare by ourselves."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")} | {  # another key in the environment would go before the file
        "AWS_SHARED_CREDENTIALS_FILE": str(keys / "credentials"), "AWS_CONFIG_FILE": os.devnull, "AWS_PROFILE": "road-commons", "AWS_DEFAULT_REGION": "auto", "AWS_PAGER": "",
        "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required", "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required"}
    try:
        done = subprocess.run(["aws", *args, "--endpoint-url", (keys / "endpoint").read_text().strip()], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3600)
    except FileNotFoundError:
        raise SystemExit("`aws` is not installed on this computer") from None
    if done.returncode:
        raise RuntimeError(f"aws {' '.join(args[:2])}: {done.stderr.strip()[-300:]}")
    return done.stdout


def listing(keys, prefix=""):
    """{key: Held(bytes, modified, etag)} of all that is in the bucket, or of what begins with prefix"""
    said = json.loads(aws(keys, "s3api", "list-objects-v2", "--bucket", BUCKET, "--output", "json", *(["--prefix", prefix] if prefix else [])).strip() or "{}")
    return {f["Key"]: Held(f["Size"], f["LastModified"], f["ETag"].strip('"')) for f in said.get("Contents") or []}


def send(f, keys):
    aws(keys, "s3", "cp", "--only-show-errors", "--no-progress", "--content-type", f["type"], "--cache-control", f["cache"], str(f["path"]), f"s3://{BUCKET}/{f['key']}")


def copy(old, f, keys):
    """The file f from what lies at the key `old`, inside the bucket."""
    aws(keys, "s3api", "copy-object", "--bucket", BUCKET, "--copy-source", f"{BUCKET}/{old}", "--key", f["key"], "--metadata-directive", "REPLACE", "--content-type", f["type"], "--cache-control", f["cache"], "--output", "json")


def etags(path):
    """What the bucket can say of these bytes in `etag`: their MD5, or for a file that came in parts the MD5 of the MD5s of these."""
    whole, parts = hashlib.md5(), []
    with open(path, "rb") as fh:
        while piece := fh.read(PART):
            whole.update(piece), parts.append(hashlib.md5(piece).digest())
    return {whole.hexdigest(), f"{hashlib.md5(b''.join(parts)).hexdigest()}-{len(parts)}"}


# ---- the lists of what was sent

def sent(folder, name):
    """{key: last row of <name>.uploaded.csv}. name: that of an edition, or <edition>.combined."""
    path = folder / f"{name}.uploaded.csv"
    return {r["key"]: r for r in read(path)} if path.exists() else {}


def all_sent(folder):
    return {k: r for p in sorted(folder.glob("*.uploaded.csv")) if not p.name.startswith("._") for k, r in sent(folder, p.name.removesuffix(".uploaded.csv")).items()}


def total(folder, files):
    """Bytes in the bucket with these files, by the lists alone: what was deleted since still counts. upload() asks the bucket."""
    return sum(({k: int(r["bytes"]) for k, r in all_sent(folder).items()} | {f["key"]: f["bytes"] for f in files}).values())


# ---- the public address

def ask(url, method="HEAD", headers=(), fresh=True):
    """(status, headers, answer). fresh: past the copies in the network, which may be older than the bucket."""
    if fresh:
        url += f"?check={random.getrandbits(48):x}"
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "road-commons-check/1", "Accept-Encoding": "identity", **dict(headers)})
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        r = e
    if method != "GET" or r.status >= 400:  # nothing to read: 2,250 open connections are more than a system allows
        r.close()
    return r.status, r.headers, r


def read_whole(r):
    """(SHA-256, bytes) of an answer"""
    digest, size = hashlib.sha256(), 0
    with r:
        while piece := r.read(1 << 20):
            digest.update(piece)
            size += len(piece)
    return digest.hexdigest(), size


def tries(what, n=3, wait=5):
    for i in range(n):
        try:
            return what()
        except Exception as e:  # noqa: BLE001  an upload tool can fail in any way
            if i == n - 1:
                raise
            print(f"  again in {wait * (i + 1)} s: {str(e)[-200:]}", flush=True)
            time.sleep(wait * (i + 1))


def in_parallel(work, files):
    """What work() gives for each file, in their order. Stops handing out work after the first failure; what runs is finished."""
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        running = [pool.submit(work, f) for f in files]
        try:
            for done in concurrent.futures.as_completed(running):
                done.result()
        except BaseException:
            for r in running:
                r.cancel()
            raise
    return [r.result() for r in running]


# ---- an upload

def upload(turns, lists, name, base, keys, limit=None, prefix=None, whole=True):
    """turns: lists of files {key, path, bytes, sha256, type, cache}. One turn begins only when the bucket has every file of the one before with the right size and checksum. Files below latest/ are sent in every run, all others once.
    lists: the folder of all <name>.uploaded.csv. limit: only so many files of the first turn, as a trial.
    prefix: what all keys begin with, if it is not the edition. whole: the files here are all that this list ever had; else others that it names are left alone."""
    before, path, lock, files = sent(lists, name), lists / f"{name}.uploaded.csv", threading.Lock(), [f for t in turns for f in t]
    again = lambda key: key.startswith("latest/")
    never = "An edition never changes; make a new one"
    if whole and (gone := {k for k in before if not again(k)} - {f["key"] for f in files}):
        raise SystemExit(f"already sent and no longer here: {', '.join(sorted(gone)[:5])}. {never}")
    if other := [f["key"] for f in files if not again(f["key"]) and f["key"] in before and before[f["key"]]["sha256"] != f["sha256"]]:
        raise SystemExit(f"already sent with other content: {', '.join(other[:5])}. {never}")
    ready(keys)
    there = tries(lambda: listing(keys))
    if (known := {k for k, r in all_sent(lists).items() if r["state"] == "sent"}) and not known & there.keys():
        raise SystemExit("the bucket has none of the files that the lists here name: is it the right one? If it was made anew, move the lists *.uploaded.csv away. Nothing was sent")
    if deleted := [f["key"] for f in files if before.get(f["key"], {}).get("state") == "sent" and not again(f["key"]) and f["key"] not in there]:
        raise SystemExit(f"{', '.join(deleted[:5])}: was sent and is no longer in the bucket. Somebody deleted it, and nothing sends it again by itself. Nothing was sent")
    if (size := sum(({k: h.bytes for k, h in there.items()} | {f["key"]: f["bytes"] for f in files}).values())) > FULL:
        raise SystemExit(f"the bucket would hold {size / 1e9:.2f} GB, more than {FULL / 1e9:.0f}")
    if limit is not None:
        turns = [[f for f in turns[0] if before.get(f["key"], {}).get("state") != "sent"][:limit]]
    todo = lambda turn: [f for f in turn if again(f["key"]) or before.get(f["key"], {}).get("state") != "sent"]
    new = [f for t in turns for f in todo(t) if not again(f["key"]) and f["key"] not in before]
    if strange := [f["key"] for f in new if f["key"] in there]:
        raise SystemExit(f"{', '.join(strange[:5])}: in the bucket already, and this tool did not send it, so nothing was sent")
    if new and (status := tries(lambda: ask(f"{base}/{new[0]['key']}"))[0]) != 404:
        raise SystemExit(f"{base}/{new[0]['key']} answers {status} and not 404; is the address connected to the bucket? Nothing was sent")
    twin = {}  # {SHA-256: the newest file of another edition with this content}, of those that are still in the bucket
    for k, r in sorted(all_sent(lists).items()):
        if r["state"] == "sent" and k not in before and not again(k) and k in there and there[k].bytes == int(r["bytes"]):
            twin[r["sha256"]] = k
    def note(f, state):
        with lock:
            first = not path.exists()
            with open(path, "a", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh, lineterminator="\n")
                if first:
                    w.writerow(SENT)
                w.writerow([f["key"], f["bytes"], f["sha256"], state, datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")])
    count = collections.Counter()
    def put(f):
        old = twin.get(f["sha256"])
        note(f, "started")
        tries(lambda: copy(old, f, keys) if old else send(f, keys))
        note(f, "sent")
        with lock:
            count[bool(old)] += 1
            print(f"  {count.total():5} {f['key']} {f['bytes'] / 1e6:.1f} MB" + (f", copied from {old.partition('/')[0]}" if old else ""), flush=True)
    def fault(f, held):
        if not held or held.bytes != f["bytes"]:
            return f"{held.bytes if held else 'no'} bytes, not {f['bytes']}"
        if held.etag not in etags(f["path"]):  # then only the bytes themselves can say it
            status, _, r = ask(f"{base}/{f['key']}", "GET")
            if status != 200 or read_whole(r)[0] != f["sha256"]:
                return "other content"
    print(f"{sum(len(todo(t)) for t in turns)} files to send, {sum(f['sha256'] in twin for t in turns for f in todo(t))} of them by a copy inside the bucket; {sum(r['state'] == 'sent' for r in before.values())} were sent before; {size / 1e9:.1f} GB in the bucket afterwards", flush=True)
    for turn in turns:
        in_parallel(put, todo(turn))
        lasting = [f for f in turn if not again(f["key"])]
        held = tries(lambda: listing(keys, prefix or name.removesuffix(".combined") + "/")) if lasting else {}
        faults = in_parallel(lambda f: tries(lambda: fault(f, held.get(f["key"]))), lasting)
        if bad := [(f, x) for f, x in zip(lasting, faults) if x]:
            for f, _ in bad:
                note(f, "wrong")
            raise SystemExit("\n".join([f"{f['key']}: {x}" for f, x in bad[:20]] + [f"{len(bad)} files are not in the bucket as they are here, and nothing after them was sent. The same command sends them again"]))
    print(f"{count[False]} files sent, {count[True]} copied inside the bucket; size and checksum of all are right", flush=True)


def verify(files, lists, name, base, sample=10, largest=3):
    """What a reader gets: size, type and cache time of every file; SHA-256 of those that are not for good, the largest tables and a sample; reading a part, and from a page of another site. Writes <name>.verified.csv."""
    tables = sorted((f for f in files if f["key"].endswith(".parquet")), key=lambda f: -f["bytes"])
    rest = [f for f in files if f not in tables[:largest] and f["cache"] == FOREVER]
    whole = {f["key"] for f in [*tables[:largest], *random.sample(rest, min(sample, len(rest)))]} | {f["key"] for f in files if f["cache"] == SHORT}
    def look(f):
        def once():
            faults, url = [], f"{base}/{f['key']}"
            status, h, r = ask(url, "GET" if f["key"] in whole else "HEAD")
            if status != 200:
                return [f"answers {status}"]
            size = int(h["Content-Length"]) if h["Content-Length"] else None
            if f["key"] in whole:
                digest, size = read_whole(r)
                if digest != f["sha256"]:
                    faults.append("other SHA-256")
            elif size is None:  # packed on the way
                size = read_whole(ask(url, "GET")[2])[1]
            if size != f["bytes"]:
                faults.append(f"{size} bytes, not {f['bytes']}")
            if (h["Content-Type"] or "").replace(" ", "").lower() != f["type"].replace(" ", ""):
                faults.append(f"type {h['Content-Type']}")
            if (kept := h["Cache-Control"]) != f["cache"]:
                kept = ask(url, fresh=False)[1]["Cache-Control"]  # as a reader asks: behind an address with a query the network puts a time of its own
            if kept != f["cache"]:
                faults.append(f"cache {kept}")
            return faults
        return {"key": f["key"], "bytes": f["bytes"], "looked_at": "whole file" if f["key"] in whole else "size", "faults": "; ".join(tries(once))}
    rows, table = in_parallel(look, files), tables[-1]
    status, h, r = ask(f"{base}/{table['key']}", "GET", {"Range": "bytes=0-3", "Origin": "https://example.com"})
    faults = [] if status == 206 and r.read() == b"PAR1" else [f"a request for 4 bytes gives {status}"]
    if h["Access-Control-Allow-Origin"] not in ("*", "https://example.com"):
        faults.append("no Access-Control-Allow-Origin: the bucket's CORS rule is missing")
    rows.append({"key": table["key"], "bytes": 4, "looked_at": "a part, from a page of another site", "faults": "; ".join(faults)})
    status, h, _ = ask(f"{base}/{table['key']}", "OPTIONS", {"Origin": "https://example.com", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "range"})
    allowed = status in (200, 204) and "range" in (h["Access-Control-Allow-Headers"] or "").lower().replace("*", "range")
    rows.append({"key": table["key"], "bytes": 0, "looked_at": "whether a browser may ask for a part", "faults": "" if allowed else f"answers {status}, allowed headers {h['Access-Control-Allow-Headers']}"})
    with open(lists / f"{name}.verified.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ("key", "bytes", "looked_at", "faults"), lineterminator="\n")
        w.writeheader(), w.writerows(sorted(rows, key=lambda r: r["key"]))
    bad = [r for r in rows if r["faults"]]
    print(f"verified {len(files)} files at {base}: {len(files) - len({r['key'] for r in bad})} without fault, {len(whole)} of them read whole ({sum(f['bytes'] for f in files if f['key'] in whole) / 1e6:.0f} MB)")
    for r in bad[:20]:
        print(f"  FAILED {r['key']} ({r['looked_at']}): {r['faults']}")
    return not bad


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--keys", type=pathlib.Path, default=KEYS)
    a = a.parse_args(argv)
    ready(a.keys)
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(("key", *Held._fields)), w.writerows((k, *h) for k, h in sorted(listing(a.keys).items()))


if __name__ == "__main__":
    main()
