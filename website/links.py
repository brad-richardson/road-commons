"""Asks every address the page links to once, politely: one request per host at a time, robots.txt obeyed (rst/robots.py), and a host that answers 403 or 429 is not asked again.

uv run python website/links.py                prints what did not answer with 200; the page is not changed
uv run python website/links.py --agencies     only the links of license-request.html, use.html and the guides in repo/guides; keeps the result in agency_links.json, which check.py wants to be complete
uv run python website/links.py --downloads    tests the publishers' files and services that were not tested yet and keeps the result in downloads.json;
                                              build.py shows only those that answered. Delete an entry there to have it tested again

An ArcGIS item page answers 200 whatever the id, so there the item's record is asked for instead. Other pages built by scripts can hide a missing data set the same way."""
import collections, concurrent.futures as cf, datetime, html, json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from rst import hosting, robots  # noqa: E402


def asked(url):
    item = re.fullmatch(r"https://www\.arcgis\.com/home/item\.html\?id=(\w{32}).*", url)
    return f"https://www.arcgis.com/sharing/rest/content/items/{item[1]}?f=json" if item else urllib.parse.quote(url, safe=":/?&=#%+,;@!$'()*~[]").split("#")[0]


def host(urls):
    out, stop = {}, None
    for url in urls:
        if stop:
            out[url] = f"not asked, {stop}"
            continue
        try:
            with robots.opened(urllib.request.Request(asked(url), headers={"User-Agent": robots.USER_AGENT}), timeout=40, cookies=True) as r:
                body = r.read(200_000)
                out[url] = f"{r.status}" + (f", now at {r.url}" if r.url != asked(url) else "")
                if "/sharing/rest/" in asked(url) and "error" in json.loads(body):
                    out[url] = f"item is gone or private: {json.loads(body)['error'].get('message')}"
        except urllib.error.HTTPError as e:
            out[url] = str(e.code)
            if e.code in (403, 429):
                stop = f"the host answered {e.code}"
        except robots.Closed as e:  # 429, or refused before
            out[url] = str(e).splitlines()[0][:230]
            stop = "the host answered 429" if "429" in out[url] else None
        except SystemExit as e:  # closed by robots.txt, or sent on to a host that was not looked at before
            out[url] = f"robots: {str(e).splitlines()[0][:230]}"
        except Exception as e:
            out[url] = f"no answer: {type(e).__name__} {str(e)[:120]}"
        time.sleep(1.5)
    return out


def first_bytes(url):
    """(answers, what was said) for one file or service, as a person would open it. Reads at most 20 kB; a query for a whole layer is cut to one record."""
    ask = asked(url)
    if re.search(r"(?i)request=GetFeature", ask):
        ask += "&count=1&maxFeatures=1"
    elif re.search(r"/resource/\w{4}-\w{4}\.", ask):
        ask += "?$limit=1"
    elif re.search(r"/datastore/dump/|/collections/\w+/items$", ask):
        ask += "?limit=1"
    with robots.opened(urllib.request.Request(ask, headers={"User-Agent": robots.USER_AGENT, "Range": "bytes=0-19999"}), timeout=60, cookies=True) as r:
        body = r.read(20_000)
        kind = (r.headers.get("Content-Type") or "").split(";")[0]
        size = f", {body[:4]!r}" if not kind.startswith("text/") else ""
        words = re.sub(r"<(script|style).*?</\1>|<[^>]+>|\s+", " ", body.decode("utf-8", "replace"), flags=re.S)
        wrong = re.search(r"(?i)token required|services directory has been disabled|ExceptionReport|exceptionText|invalid url|service [\w/]+ not (found|started)|sign in|page not found", words + body[:400].decode("utf-8", "replace"))
        file = not re.search(r"/(Feature|Map)Server(/\d+)?$|/$", url)  # the page of a layer, or a folder
        if wrong or not body or file and kind == "text/html":
            return False, f"{r.status} {kind}, {'reads ' + wrong[0] if wrong else 'empty' if not body else 'a web page, not the data'}"
        return True, f"{r.status} {kind}{size}"


def downloads():
    """Tests each address once, one at a time per host. A host that answers 403 or 429 is not asked again."""
    import figures as F
    # where opendatani.gov.uk and donnees.montreal.ca keep their files; both were looked at when the data was fetched
    robots.earlier("https://83025b28472d6aa2bf5ae59f3724aa78.eu.r2.cloudflarestorage.com", "https://montreal-prod.storage.googleapis.com")
    ok, _ = F.included(F.snapshot())
    cat, old = F.provenance.catalogue(F.REPO), F.tested()
    want = {i: F.candidate(i, F.provenance.records_of(F.provenance.config(F.REPO / "pipelines" / f"{i}.yaml"), cat)[0]) for i in ok}
    keep = {i: t for i, t in old.items() if want.get(i) == t["url"]}
    hosts = collections.defaultdict(list)
    for i, url in want.items():
        if url and i not in keep:
            hosts[urllib.parse.urlsplit(url).netloc.lower()].append(i)

    def one_host(names):
        out, stop, had = {}, None, {}
        for i in names:
            if want[i] in had:  # two entries of one file
                out[i] = {**had[want[i]]}
                continue
            try:
                answers, said = (False, f"not asked, {stop}") if stop else first_bytes(want[i])
            except urllib.error.HTTPError as e:
                answers, said = False, str(e.code)
                stop = f"the host answered {e.code}" if e.code in (403, 429) else None
            except SystemExit as e:
                answers, said = False, f"robots: {str(e).splitlines()[0][:230]}"
            except Exception as e:
                answers, said = False, f"no answer: {type(e).__name__} {str(e)[:120]}"
            out[i] = had[want[i]] = {"url": want[i], "answers": answers, "said": said, "tested_on": datetime.date.today().isoformat()}
            print(i, "ok" if answers else "NO", said, sep="  ", flush=True)
            time.sleep(1.5)
        return out

    with cf.ThreadPoolExecutor(3) as pool:
        for part in cf.as_completed([pool.submit(one_host, names) for names in hosts.values()]):  # a slow host does not hold back what the others said
            keep |= part.result()
            (HERE / "downloads.json").write_text(json.dumps(dict(sorted(keep.items())), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(sum(t["answers"] for t in keep.values()), "of", len(keep), "answer;", sum(not u for u in want.values()), "sources have no address of their own to show")


if __name__ == "__main__":
    if "--downloads" in sys.argv:
        sys.exit(downloads())
    agencies = "--agencies" in sys.argv
    page = "".join(p.read_text(encoding="utf-8") for p in sorted((HERE / "public").glob("*.html")) if not agencies or p.name in ("license-request.html", "use.html"))
    links, found, all_ = collections.defaultdict(list), {}, [html.unescape(x) for x in re.findall(r'href="(https?:[^"]*)"', page)]
    if agencies: all_ += [u for p in sorted((HERE / "repo/guides").glob("*.md")) if not p.name.endswith(".template.md") for u in re.findall(r"\]\((https?:[^)\s]*)\)", p.read_text(encoding="utf-8"))]
    for u in dict.fromkeys(all_):
        if agencies and (u.startswith((hosting.SITE + "/", hosting.BASE + "/")) or "/road-commons/blob/main/guides/" in u): continue
        links[urllib.parse.urlsplit(u).netloc.lower()].append(u)
    with cf.ThreadPoolExecutor(3) as pool:
        for part in pool.map(host, links.values()):
            found |= part
    if agencies:  # our own pages may not be online yet; check.py looks at them in the folder
        (HERE / "agency_links.json").write_text(json.dumps({u: {"said": found[u], "asked_on": datetime.date.today().isoformat()} for u in sorted(found)}, indent=1) + "\n", encoding="utf-8")
    for u, said in found.items():
        if said != "200":
            print(f"{said}  |  {u}")
    print(len(found), "links on", len(links), "hosts,", sum(s.startswith("200") for s in found.values()), "answered 200")
