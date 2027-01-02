"""Nothing gets its name before it was read back from the disk and found to be what was meant.

On 2026-12-23 a table of 1.79 GB on the exFAT disk had a foreign block of 1 MiB in it, though the run that wrote it ended without an error. A checksum of our own does not find that if it is
worked out from what the system still holds in memory, and a damaged column of numbers shows only when it is decoded. So table() and data() write to <name>.part, flush the disk's own cache too,
drop the file from memory, read it back, compare, and rename only then. When it does not compare, Damaged is raised: the old file stays, and so does the .part, to be looked at."""
import ctypes, fcntl, functools, hashlib, os, pathlib, re, subprocess, sys

from . import places
from .checked import lit

PAGE = os.sysconf("SC_PAGE_SIZE")
MAC = sys.platform == "darwin"


class Damaged(RuntimeError):
    """What the disk gives back is not what was written."""


def part_of(path):
    return path.with_name(path.name + ".part")


# ---- the disk

def flush(path):
    """Sends what the system holds of a file, or of a folder's list of names, to the disk, and on a Mac has the disk empty its own cache, which fsync alone does not."""
    fd = os.open(path, os.O_RDONLY)
    try:
        if MAC:
            try:
                return fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            except OSError:  # not every file system has it
                pass
        os.fsync(fd)
    finally:
        os.close(fd)


@functools.cache
def libc():
    c = ctypes.CDLL(None, use_errno=True)
    c.mmap.restype, c.mmap.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int64)
    c.msync.argtypes, c.munmap.argtypes, c.mincore.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int), (ctypes.c_void_p, ctypes.c_size_t), (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p)
    return c


def forget(path):
    """Drops a flushed file from the memory of the system, so that the next one to read it, DuckDB too, gets it from the disk. Returns the share that is still in memory: 0.0 if it worked."""
    size = os.path.getsize(path)
    if not size:
        return 0.0
    fd = os.open(path, os.O_RDONLY)
    try:
        if not MAC:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        at = libc().mmap(None, size, 1, 1, fd, 0)  # PROT_READ, MAP_SHARED
        if at in (None, ctypes.c_void_p(-1).value):
            return 1.0
        try:
            if MAC:
                libc().msync(at, size, 2)  # MS_INVALIDATE
            held = ctypes.create_string_buffer(pages := -(-size // PAGE))
            return sum(b & 1 for b in held.raw[:pages]) / pages if libc().mincore(at, size, held) == 0 else 1.0
        finally:
            libc().munmap(at, size)
    finally:
        os.close(fd)


CACHED = []  # files that stayed in memory, so that reading them back proved less


def fresh(path):
    """Makes the next reading of the file come from the disk; says so once if that cannot be had."""
    if (share := forget(path)) > 0.01:
        if not CACHED:
            print(f"  note: {share:.0%} of {path} stays in memory, so what is read back is not all from the disk", file=sys.stderr, flush=True)
        CACHED.append(str(path))


def sha256(path, cached=False):
    """Of the file as the disk gives it. cached: as the system has it, for a file that was just read back."""
    if not cached:
        fresh(path)
    with open(path, "rb") as fh:
        if MAC and not cached:
            fcntl.fcntl(fh, fcntl.F_NOCACHE, 1)
        return hashlib.file_digest(fh, "sha256").hexdigest()


def place(part, path):
    os.replace(part, path)
    try:
        flush(path.parent)
    except OSError:  # a folder cannot be flushed on every file system
        pass


# ---- plain files

def data(path, body):
    """Writes bytes."""
    places.allowed(path)
    part = part_of(path)
    part.write_bytes(body)
    kept(part, path, len(body), hashlib.sha256(body).hexdigest())


def kept(part, path, size, digest):
    """Gives a written file its name if the disk gives back the bytes that were meant."""
    flush(part)
    if (n := part.stat().st_size) != size or sha256(part) != digest:
        raise Damaged(f"{path}: the disk gives back other bytes than were written ({n} of {size}); look at {part}, and do not trust this disk")
    place(part, path)


def copy(src, dst):
    """Copies a file; returns the SHA-256 of what was read."""
    places.allowed(dst)
    part, digest, size = part_of(dst), hashlib.sha256(), 0
    with open(src, "rb") as a, open(part, "wb") as b:
        while piece := a.read(1 << 20):
            digest.update(piece)
            size += b.write(piece)
    kept(part, dst, size, digest.hexdigest())
    return digest.hexdigest()


# ---- tables

def columns(con, sql):
    return [(c, t) for c, t, *_ in con.execute(f"describe {sql}").fetchall()]


def summed(con, sql, cols, types=None, more=None):
    """[rows, a number for each column] of a query, whatever the order of its rows: every value is read, so every page is decoded. Each row's hash holds the row's own hash of all columns too,
    so that values which changed places between rows are seen. types: what to turn the columns into first. more: SQL for a number of each row; the sum of these stands at the end, as text."""
    def one(c, t):
        name = '"' + c.replace('"', '""') + '"'
        if types and types[c] != t:
            name, t = f"{name}::{types[c]}", types[c]
        return f"hash(ST_AsWKB({name}))" if t.startswith("GEOMETRY") else f"hash({name}::varchar)" if t == "JSON" else f"hash({name})"
    hashes = ", ".join(f"{one(c, t)} as h{i}" for i, (c, t) in enumerate(cols))
    sums = ", ".join(f"sum(h{i}::hugeint)" for i in range(len(cols)))
    return list(con.execute(f"select count(*), sum(hash({', '.join(f'h{i}' for i in range(len(cols)))})::hugeint), {sums}{', coalesce(sum(more::hugeint), 0)::varchar' if more else ''} from (select {hashes}{f', {more} as more' if more else ''} from ({sql}))").fetchone())


def read_in_full(con, path):
    """{rows, bytes, sha256, error} of a Parquet file: every value of every column is decoded, from the disk and not from memory, and the hash is that of the same bytes. error: None, or why it cannot be read."""
    import duckdb
    fresh(path)
    out = {"rows": None, "error": None}
    try:
        out["rows"] = summed(con, sql := f"select * from read_parquet({lit(path)})", columns(con, sql))[0]
    except duckdb.Error as e:
        out["error"] = str(e).splitlines()[0][:300]
    return out | {"bytes": path.stat().st_size, "sha256": sha256(path, cached=True)}


def table(con, sql, dst, options, meant=None, also=None, once=False):
    """Writes a query as a Parquet file, and returns {rows, bytes, sha256}. The file is read back in full and compared with the query, which is run a second time for that, without its order.
    meant: (columns, summed() of them) of the query, where they are known already and running it again is dear.
    also: called with the path of the new file before it gets its name; it raises if something else is wrong.
    once: the query reads from the network, or need not give the same twice; its rows are then kept in a temp table until they are compared."""
    import duckdb
    dst = pathlib.Path(dst)
    places.allowed(dst)
    part = part_of(dst)
    if once:
        con.execute(f"create or replace temp table safely_once as {sql}")
        sql = "select * from safely_once"
    try:
        con.execute(f"copy ({sql}) to {lit(part)} ({options})")
        flush(part)
        fresh(part)
        back = f"select * from read_parquet({lit(part)}, hive_partitioning=false)"  # a folder named type=speed_limits is no column of the file
        def damaged(why):
            return Damaged(f"{dst}: {why}. The table was not put in place; look at {part}, and do not trust this disk")
        try:
            there = columns(con, back)
            got = summed(con, back, there)
        except duckdb.Error as e:
            raise damaged(f"what was written cannot be read: {str(e).splitlines()[0][:300]}") from e
        cols, want = meant or (columns(con, sql), None)
        if [c for c, _ in cols] != [c for c, _ in there] or meant and cols != there:  # hashes of two types say nothing about each other
            raise damaged(f"the columns differ: {sorted({*cols} ^ {*there}) if meant else sorted({c for c, _ in cols} ^ {c for c, _ in there})}")
        want = want or summed(con, sql, cols, dict(there))
        if got != want:
            raise damaged(f"{got[0]} rows read back, {want[0]} meant; other values in {', '.join(c for (c, _), a, b in zip(there, got[2:], want[2:]) if a != b) or 'none of the columns alone'}")
        if also:
            also(part)
        found = {"rows": got[0], "bytes": part.stat().st_size, "sha256": sha256(part, cached=True)}
        place(part, dst)
        return found
    finally:
        if once:
            con.execute("drop table if exists safely_once")


# ---- which file system

def file_system(path):
    """(name of the file system, where it is mounted) for a path, or (None, None). Asks `mount`, which answers from memory: `diskutil` waits for the disk."""
    try:
        said = subprocess.run(["mount"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    return of_mounts(said, os.path.realpath(path))


def of_mounts(said, path):
    found = []
    for line in said.splitlines():
        if m := re.match(r".*? on (/.*?) type (\S+) \(", line) or re.match(r".*? on (/.*) \(([^,)]+)", line):  # Linux, macOS
            if path == m[1] or path.startswith(m[1].rstrip("/") + "/"):
                found.append((len(m[1]), m[2].strip().lower(), m[1]))
    return max(found)[1:] if found else (None, None)


def warn(data, tmp=None):
    """Prints a warning if the data, or what DuckDB puts aside, is on exFAT; returns its lines."""
    out, (kind, at) = [], file_system(data)
    if kind == "exfat":
        out.append(f"WARNING: the data is on an exFAT disk ({at}). It keeps no journal and no checksums; on 2026-12-23 a table written to such a disk had a foreign block of 1 MiB in it, without any error. "
                   "Tables and downloads are read back before they get their names, but later damage shows only with `rst verify-raw` and `rst.release check`. APFS is safer.")
    if tmp and (kind := file_system(tmp))[0] == "exfat":
        out.append(f"WARNING: DuckDB puts its rows aside on an exFAT disk ({kind[1]}), and nothing compares those: set RST_TMP to a folder on another disk.")
    for line in out:
        print(line, file=sys.stderr, flush=True)
    return out
