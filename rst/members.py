"""Converter for tables inside a zip inside a zip, in an old encoding or in a script, which DuckDB cannot open where they lie.

`members: {name: {path: [file.zip, inner.zip, table.csv], encoding: cp1250}}` makes each a temp table `name` of text columns (separator `;`);
with `geojson: true` it is the features, one struct `f` a row, of a GeoJSON file or of a script that sets a variable to one; `compression: br` unpacks Brotli first;
`from_members` is the SQL that makes the rows of them. `expected` and `sample` can read the same tables. `read` is only a stand-in: `select 1`.
"""
import io, pathlib, tempfile, zipfile

import brotli

from . import checked
from .convert import lit, place


def load(con, cfg, folder):
    for name, m in cfg["members"].items():
        checked.name(name, f"{cfg.get('id')}: a name under members")
        first, *inside = m["path"]
        body = (pathlib.Path(folder) / first).read_bytes()
        for member in inside:
            body = zipfile.ZipFile(io.BytesIO(body)).read(member)
        if m.get("compression") == "br":
            body = brotli.decompress(body)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "table.csv"
            text = body.decode(m.get("encoding", "utf-8"))
            if m.get("geojson"):
                path.write_text(text[text.index("{"):text.rindex("}") + 1], encoding="utf-8")
                con.execute(f"create or replace temp table {name} as select unnest(features) as f from read_json('{path}', maximum_object_size={4 * len(body) + 1000})")
                continue
            path.write_text(text, encoding="utf-8", newline="")
            con.execute(f"create or replace temp table {name} as select * from read_csv('{path}', delim=';', header=true, all_varchar=true)")


def prepare(con, cfg, area, folder):
    load(con, cfg, folder)
    con.execute(f"create or replace temp view raw as select *, {lit(area)} as area from ({place(cfg['from_members'], cfg, area, folder)})")


def check_table(con, cfg, areas, raw, tmp):
    load(con, cfg, raw / areas[0])
