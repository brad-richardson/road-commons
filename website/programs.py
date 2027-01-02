"""Downloads like the people who use the data do: with programs as they come, under their own names and with no setting of ours. For after an upload, because a rule at the host can turn away one program and let another through.

uv run --with pandas --with pyarrow --with requests --with pyogrio python website/programs.py

Python's own client, requests, pandas, DuckDB, curl and GDAL each read the list of all files; those that read Parquet also read one small table and have to find as many rows as the list says. Changes nothing. Exit code 1 if one fails.
A program that this computer does not have is named and not counted as fine."""
import concurrent.futures as cf, csv, io, os, pathlib, subprocess, sys, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from rst import hosting  # noqa: E402

INDEX = f"{hosting.BASE}/latest/index.csv"


def rows(text):
    return len(list(csv.reader(io.StringIO(text)))) - 1


def smallest(text):
    """(address, rows) of the smallest open table with lines."""
    r = min((r for r in csv.DictReader(io.StringIO(text)) if r["shape"] != "none" and int(r["rows"]) > 9), key=lambda r: int(r["bytes"]))
    return r["url"], int(r["rows"])


def python(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read().decode("utf-8-sig")


def with_requests():
    import requests
    r = requests.get(INDEX, timeout=60)
    r.raise_for_status()
    return rows(r.content.decode("utf-8-sig")), None


def with_pandas():
    import pandas
    return len(pandas.read_csv(INDEX)), len(pandas.read_parquet(TABLE))


def with_duckdb():
    import duckdb
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs; install spatial; load spatial")
    return tuple(con.execute(q).fetchone()[0] for q in (f"select count(*) from '{INDEX}'", f"select count(*) from '{TABLE}'"))


def with_curl():
    done = subprocess.run(["curl", "-sSf", "-m", "60", INDEX], capture_output=True, check=True)
    return rows(done.stdout.decode("utf-8-sig")), None


def with_gdal():
    """GDAL as it comes with pyogrio, which geopandas uses, in a process of its own: importing rst holds GDAL back from the network. Not every build of GDAL reads Parquet, so the table is not asked for."""
    code = "import pyogrio, sys; print(pyogrio.read_info('/vsicurl/' + sys.argv[1], force_feature_count=True)['features'])"
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", code, INDEX], capture_output=True, text=True, timeout=90, env={k: v for k, v in os.environ.items() if not k.startswith(("GDAL_", "CPL_"))})
    if "ModuleNotFoundError" in done.stderr: raise ImportError("no pyogrio")
    if done.returncode: raise RuntimeError(done.stderr.strip().splitlines()[-1])
    return int(done.stdout), None


if __name__ == "__main__":
    listed = python(INDEX)
    N, (TABLE, M) = rows(listed), smallest(listed)
    print(f"ok     Python's own client: {N} files in the list; the table is {TABLE}")
    bad = missing = 0
    programs = {"requests": with_requests, "pandas": with_pandas, "DuckDB": with_duckdb, "curl": with_curl, "GDAL": with_gdal}
    with cf.ThreadPoolExecutor(len(programs)) as pool:
        asked = {name: pool.submit(f) for name, f in programs.items()}
    for name, f in asked.items():
        try:
            n, m = f.result()
            wrong = "" if n == N and m in (None, M) else f"{n} files and {m} rows, not {N} and {M}"
        except (ImportError, FileNotFoundError) as e:
            missing += 1
            print(f"NOT HERE {name}: {e}")
            continue
        except Exception as e:
            wrong = f"{type(e).__name__}: {str(e)[:300]}"
        bad += bool(wrong)
        print(f"{'FAILED' if wrong else 'ok':6} {name}: {wrong or f'{n} files' + (f', {m} rows' if m is not None else '')}")
    sys.exit(f"{bad} failed" if bad else f"{missing} not here, the rest fine" if missing else None)
