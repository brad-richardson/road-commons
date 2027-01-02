#!/bin/sh
# Every test, with the packages that some of them need. Plain `uv run pytest` skips those tests without failing.
cd "$(dirname "$0")" && exec uv run -q --with pytest-xdist --with numpy --with numba --with shapely --with pyshp --with pyproj --with pmtiles --with pyarrow --with pillow --with scipy --with matplotlib --with mapbox-vector-tile --with playwright \
  --with jsonschema --with opening-hours-py --with overture-schema-theme-transportation==2.1.0 pytest -q -n "${JOBS:-4}" -rs "$@"
