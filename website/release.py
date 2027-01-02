"""Rebuilds the page and copies the allowed files, and no others, into the site's part of the public repo road-commons: docs/, guides/ and the three texts at the top.

uv run python website/release.py [folder]          default: the repo this file is in
uv run python website/release.py [folder] --dry-run runs every step but the copying, says what would change in the folder, and goes on after a problem so that all of them are seen
uv run python website/release.py [folder] --look    copies nothing; searches the folder and its whole history for private text

It stops before copying if check.py finds something wrong, the snapshot is older than the catalogue, the tiles of the map do not answer at their address, our tables were not yet asked for at the address that the page gives, or docs/ or guides/ hold a file that is not on the list.
Afterwards it searches the site's part, every version of its files in the history, the commit messages and the authors for all that a reader of the site must not meet.
The rest of the repo is the build's code, which names every source and its own folders: there it looks for a person's address, a key, a person's folder and a working session only. It never commits and never pushes.
Run website/snapshot.py before it when converted data or licences changed."""
import csv, json, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figures, map_files, private_text  # noqa: E402
from rst import hosting  # noqa: E402
import yaml  # noqa: E402

FILES = {  # in the public repo: where it comes from. Nothing else is copied
    "README.md": "repo/README.md", "COLUMNS.md": "repo/COLUMNS.md", "LICENSE": "repo/LICENSE", **{f"guides/{f}.md": f"repo/guides/{f}.md" for f in ("REUSE", "FOR-AGENCIES", "HOW-WE-COUNT")},
    "docs/index.html": "public/index.html", "docs/404.html": "public/404.html", "docs/license-request.html": "public/license-request.html", "docs/about.html": "public/about.html", "docs/credits.html": "public/credits.html", "docs/use.html": "public/use.html", "docs/how-we-count.html": "public/how-we-count.html", "docs/style.css": "public/style.css", "docs/header.js": "public/header.js", "docs/page.js": "public/page.js", "docs/map.js": "public/map.js", "docs/outlines.js": "public/outlines.js",
    **{f"docs/fonts/{f}": f"public/fonts/{f}" for f in ("OFL-SofiaSans.txt", "sofia-sans-latin-wght-normal.woff2", "sofia-sans-latin-ext-wght-normal.woff2")},
    "docs/roads.js": "public/roads.js", **{f"docs/coverage/{f}": f"public/coverage/{f}" for f in ("coverage-map.js", "coverage.json", "lib/maplibre-gl.mjs", "lib/maplibre-gl-worker.mjs", "lib/maplibre-gl.css", "lib/maplibre-LICENSE.txt", "lib/pmtiles.js", "lib/pmtiles-LICENSE.txt")},
    "docs/sources.csv": "public/sources.csv", "docs/datasets.json": "repo/datasets.json", "docs/favicon.png": "public/favicon.png", "docs/preview.png": "public/preview.png",
    "docs/CNAME": "public/CNAME",  # the site's own domain; GitHub writes the same file when the domain is set there
    "docs/.nojekyll": None}  # empty; tells GitHub Pages to serve the files as they are
if "streets" in map_files.setting(): FILES |= {"docs/coverage/streets.js": "public/coverage/streets.js", "docs/view-download.js": "public/view-download.js", "docs/coverage/lib/parquet.mjs": "public/coverage/lib/parquet.mjs", "docs/coverage/lib/parquet-LICENSE.txt": "public/coverage/lib/parquet-LICENSE.txt"}  # only when single roads are part of the map; with them the download of what the map shows, and its reader of Parquet (hyparquet)
# These live in the public repo itself: a release does not copy them, and searches them for private text like the site. The weekly check writes status.csv and state.json
KEPT_THERE = {".gitignore", ".github/workflows/source-check.yml", *(f"checks/{f}" for f in ("README.md", "check.py", "test_check.py", "sources.json", "state.json", "status.csv"))}
SITE = ("docs/", "guides/")  # folders where nothing but the listed files may be, now or in the history
# What must not stand in the build's code either. Narrower than the site's search: code names sources, folders and patterns for addresses
CODE = {"email address": private_text.PRIVATE["email address"],
        "key or token": r"\b(?:ghp_|github_pat_|AKIA|sk-|xox[bp]-|MLY\|)\w{8}|(?i:bearer )[\w-]{16}|(?i:[?&](?:app_?)?(?:token|api_?key|key|secret|password|sig|signature)=)[\w%+/-]{12,}",
        "folder of a person": r"/Users/\w+", "working session": r"claude\.ai/code|\bsession_\w{12}"}
MADE_UP = re.compile(r"(?i)@(?:[\w-]+\.)*(?:test|example|invalid)$|@example\.(?:org|com|net)$|^noreply@anthropic\.com$|@users\.noreply\.github\.com$")  # addresses of nobody: samples in tests, and the two that commits carry
CODE_FINE = {"DR.@MO.PAC.RR", "I93NB@S.ST", "I93@SO.STA",  # bridge inspectors write @ for "at": rst/release_known.yaml says so
             "&sig=abcdefghijklmnop"}  # a made-up signature in a test
NOREPLY = r"(?:(?:\d+\+)?[\w-]+(?:\[bot\])?@users\.noreply\.github\.com|noreply@github\.com)"   # the second one is the committer of changes made on github.com
# Made by GitHub itself when the site's domain was set (2026-12-22): they change docs/CNAME only, and show the name that is on the public GitHub profile
BY_GITHUB = {"657f6e9a12c2cd785658f59d07890a2f52b7166c", "001900fe4a388909e03e151345dd60d387fca939", "fa62d7e1dc88e138751126cf13a2291b5521bab3"}
BOT = "github-actions[bot]"   # commits the results of the weekly check
TRAILER = re.compile(r"Co-Authored-By: Claude (?:Opus|Fable|Sonnet) \d+(?:\.\d+)? <noreply@anthropic\.com>")  # the one address that may stand in a message: the line that says a model helped, whichever it was


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True, errors="replace").stdout


def ids():
    return [r["id"] for p in (HERE.parent / "sources").glob("*.yaml") for r in yaml.safe_load(p.read_text()) or []]


def strangers(folder):
    """Files in the site's folders, now or in the history, that are not on the list."""
    there = {p.relative_to(folder).as_posix() for d in SITE for p in (folder / d).rglob("*") if p.is_file() or p.is_symlink()}
    past = {x for x in git(folder, "log", "--all", "--name-only", "--format=").splitlines() if x.startswith(SITE)}
    return sorted((there | past) - set(FILES))


def of_the_site(name):
    return name in FILES or name in KEPT_THERE or name.startswith((*SITE, "checks/"))


def in_code(where, text):
    """What the build's code must not hold."""
    return [f"{where}: {kind}: {m[0]!r}" for kind, rx in CODE.items() for m in re.finditer(rx, text) if m[0] not in CODE_FINE and not (kind == "email address" and MADE_UP.search(m[0]))]


def search(where, text, known, out):
    """private_text.find, where the weekly check's files may name the sources of a published edition, and have two harmless texts that look like something private."""
    if where.startswith("checks/"):
        known, text = [i for i in known if i not in out], text.replace('"/private/x"', "").replace("[name]", "")
    return private_text.find(where, text, known)


def in_an_edition(folder):
    """The sources that are public: whose tables are or were out, by our record of the newest edition and by every version of the public list that gave an address for them; and those that datasets.json names, also the ones that
    left an edition because their license is share-alike. The weekly check still has these until its own list is made again."""
    ours = json.loads((HERE / "our_files.json").read_text(encoding="utf-8"))
    out = set(ours["papers"]) | set(ours["alike"]) | {r["id"] for r in json.loads((HERE / "repo/datasets.json").read_text(encoding="utf-8"))}
    for c in git(folder, "log", "--all", "--format=%H", "--", "docs/sources.csv").split():
        out |= {r["id"] for r in csv.DictReader(git(folder, "show", f"{c}:docs/sources.csv").lstrip("\ufeff").splitlines()) if r.get("our_file")}
    return out


def look(folder):
    known = ids()
    out = in_an_edition(folder)
    bad = [f"not on the list of public files: {f}" for f in strangers(folder)]
    for f in (*FILES, *sorted(KEPT_THERE)):
        if (folder / f).exists():
            bad += search(f, (folder / f).read_text(encoding="utf-8", errors="replace"), known, out)
        else:
            bad.append(f"{f} is missing")
    code = [f for f in git(folder, "ls-files", "-co", "--exclude-standard").splitlines() if not of_the_site(f) and (folder / f).is_file()]  # also what is not committed yet
    for f in code:
        bad += in_code(f, (folder / f).read_text(encoding="utf-8", errors="replace"))
    commits = git(folder, "rev-list", "--all").split()
    for c in commits:
        author, mail, committer, mail2, message = git(folder, "show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", c).split("\0")
        bad += [f"commit {c[:8]}: {m} is not a noreply address" for m in {mail, mail2} if not re.fullmatch(NOREPLY, m)]
        login = private_text.REPO_URL.split("/")[1]
        bad += [f"commit {c[:8]}: the name {n!r} is not the GitHub name" for n in {author, committer} if n not in (login, BOT) and c not in BY_GITHUB]
        bad += private_text.find(f"message of {c[:8]}", TRAILER.sub("", message), [i for i in known if i not in out])
    seen = set()
    for line in git(folder, "rev-list", "--all", "--objects").splitlines():
        sha, _, name = line.partition(" ")
        if name and sha not in seen and git(folder, "cat-file", "-t", sha).strip() == "blob":
            seen.add(sha)
            bad += (search if of_the_site(name) else in_code)(*((f"{name} in the history ({sha[:8]})", git(folder, "cat-file", "-p", sha)) + ((known, out) if of_the_site(name) else ())))
    print(f"searched {len(FILES)} files of the site, {len(code)} of the build, {len(seen)} versions in the history, {len(commits)} commits")
    return bad


def stop(bad):
    if bad:
        sys.exit("\n".join(["NOT FOR THE PUBLIC:", *dict.fromkeys(bad)]))


if __name__ == "__main__":
    args, dry = [a for a in sys.argv[1:] if not a.startswith("--")], "--dry-run" in sys.argv
    found = []

    def halt(bad):
        """Stops at a problem; a dry run only keeps it for the end."""
        found.extend(bad)
        if not dry:
            stop(bad)

    folder = pathlib.Path(args[0]).expanduser().resolve() if args else HERE.parent
    if not (folder / ".git").is_dir():
        sys.exit(f"{folder} is not a git repository of its own")
    if "--look" not in sys.argv:
        halt([f"not on the list of public files: {f}" for f in strangers(folder)])
        for step in ("build.py", "check.py"):
            done = subprocess.run([sys.executable, str(HERE / step)], capture_output=True, text=True)
            print(done.stdout, end="")
            if done.returncode:
                halt([f"{step} is not content; nothing was copied\n{done.stderr[-2000:]}"])
            if "since the snapshot" in done.stdout:
                halt(["the catalogue changed since the snapshot: run website/snapshot.py; nothing was copied"])
        halt([f"the tiles of the map: {x}; nothing was copied" for x in map_files.faults()])
        ours = figures.our_files()
        if ours and ours["checked_at"] != hosting.BASE:
            halt([f"our tables were last asked for at {ours['checked_at']} and not at {hosting.BASE}: run website/our_files.py --show; nothing was copied"])
        known = ids()
        halt([b for to, source in FILES.items() if source for b in private_text.find(to, (HERE / source).read_text(encoding="utf-8", errors="replace"), known)])
        content = {to: (HERE / source).read_bytes() if source else b"" for to, source in FILES.items()}
        if dry:
            state = {to: "new" if not (folder / to).is_file() else "same" if (folder / to).read_bytes() == b else "changed" for to, b in content.items()}
            print("\n".join(f"{s:8} {to}" for to, s in sorted(state.items(), key=lambda x: (x[1], x[0]))))
            if found:
                sys.exit("\n".join(["DRY RUN, nothing was copied. A release would stop at:", *found]))
            print("DRY RUN, nothing was copied. All checks passed; a release would copy the new and changed files above")
            sys.exit()
        for to, b in content.items():
            (folder / to).parent.mkdir(parents=True, exist_ok=True)
            (folder / to).write_bytes(b)
    stop(look(folder))
    print("nothing private found\n" + (git(folder, "status", "--short") or "no change, nothing to commit"))
