"""For shapefiles in an encoding that DuckDB's GDAL does not know, such as Korea's CP949. For a config with `converter: rst.recode` and
recode: {encoding: cp949, columns: [ROAD_NAME]}, whose `read` opens the file with open_options=['ENCODING=ISO-8859-1'], which keeps every byte."""
import json

from . import checked


def decoded(text, encoding):
    """The text behind the bytes; a last character that the field's width cut in half is dropped."""
    data = text.encode("latin-1")
    try:
        return data.decode(encoding)
    except UnicodeDecodeError as e:
        if e.start < len(data) - 1:
            raise
        return data[:e.start].decode(encoding)


def prepare(con, cfg, area, folder):
    r = cfg["recode"]
    names = [checked.quoted(c, f"{cfg.get('id')}: a column of recode") for c in r["columns"]]
    con.execute("create or replace temp table as_read as select * from raw")
    for n, column in enumerate(names):
        found = [v for v, in con.execute(f"select distinct {column} from as_read where {column} is not null").fetchall()]
        con.execute(f"create or replace temp table text_{n} as select unnest(from_json(?, '[[\"varchar\"]]')) pair", [json.dumps([[v, decoded(v, r["encoding"])] for v in found])])
    con.execute("create or replace temp view raw as select as_read.* replace (" + ", ".join(f"text_{n}.pair[2] as {c}" for n, c in enumerate(names)) + ") from as_read "
                + " ".join(f"left join text_{n} on text_{n}.pair[1] = as_read.{c}" for n, c in enumerate(names)))
