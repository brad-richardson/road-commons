"""DuckDB loads nothing by itself (rst/offline.py), so a source names the extensions it needs."""
import pathlib, re

import yaml

PIPELINES = pathlib.Path(__file__).resolve().parent.parent / "pipelines"
OWN = {"utf-8", "utf-16", "latin-1", "iso-8859-1", "iso8859-1"}  # encodings that DuckDB's CSV reader knows without help


def test_sources_name_their_extensions():
    missing = []
    for p in sorted(PIPELINES.glob("*.yaml")):
        text = p.read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        needs = {"excel"} if "read_xlsx(" in code else set()
        needs |= {"encodings"} if any(e.lower() not in OWN for call in re.findall(r"read_csv\((?:[^()]|\([^()]*\))*\)", code) for e in re.findall(r"\bencoding\s*=\s*'([^']+)'", call)) else set()
        lacks = needs - set((yaml.safe_load(text) or {}).get("extensions") or [])
        if lacks:
            missing.append((p.name, sorted(lacks)))
    assert missing == []
