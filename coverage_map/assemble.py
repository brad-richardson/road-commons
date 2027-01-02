"""Puts the page together: uv run python coverage_map/assemble.py [folder]. The page loads nothing from other servers.

Copies page/* and MapLibre with pmtiles.js ($RST_LIB) next to coverage.pmtiles and coverage.json. To look at it: RST_MAP=$COVERAGE_MAP python3 map/serve.py 8792, then http://127.0.0.1:8792/test.html
"""
import pathlib, shutil, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else places.folder("COVERAGE_MAP") / "page"
LIB = places.folder("RST_LIB")
OUT.mkdir(parents=True, exist_ok=True); shutil.copytree(LIB, OUT / "lib", dirs_exist_ok=True, ignore=shutil.ignore_patterns("._*"))
for f in (HERE / "page").iterdir(): shutil.copy(f, OUT / f.name)
for f in sorted(p for p in OUT.rglob("*") if p.is_file() and not p.name.startswith("._")): print(f"{f.stat().st_size / 1e6:8.2f} MB  {f.relative_to(OUT)}")
