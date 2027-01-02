"""One table of a large zip, read by its place in it: fetch.zip_member."""
import contextlib, gzip, io, types, zipfile

import pytest

from rst import fetch


@pytest.fixture
def server(monkeypatch):
    """A zip with a small and a large file, and what was asked of it."""
    buffer, rows = io.BytesIO(), "rec;1;ä\n" * 5000
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("small.txt", rows)
        z.writestr("stored.txt", "plain", compress_type=zipfile.ZIP_STORED)
        z.writestr("large.bin", bytes(range(256)) * 4000, compress_type=zipfile.ZIP_STORED)
    s = types.SimpleNamespace(body=buffer.getvalue(), asked=[], etag=['"1"'], rows=rows)

    @contextlib.contextmanager
    def opened(req, timeout, cookies=False):
        first, _, last = req.get_header("Range").removeprefix("bytes=").rpartition("-")
        size = len(s.body)
        at, end = (max(size - int(last), 0), size) if first == "" else (int(first), int(last) + 1)
        s.asked.append(end - at)
        part = s.body[at:end]
        yield types.SimpleNamespace(status=206, read=lambda: part, headers={"Content-Length": str(len(part)), "Content-Range": f"bytes {at}-{end - 1}/{size}", "ETag": s.etag.pop(0) if len(s.etag) > 1 else s.etag[0], "Last-Modified": "then"})
    monkeypatch.setattr(fetch, "opened", opened)
    return s


def test_one_table_comes_without_the_rest(tmp_path, server):
    state = {"done": False, "files": {}, "source_modified": None, "seconds": 0, "bytes": 0}
    cfg = {"fetch": {"files": {"small.txt.gz": "https://example.org/all.zip#small.txt", "stored.txt": "https://example.org/all.zip#stored.txt"}}, "areas": {"XX": None}}
    fetch.plain_files(cfg, "XX", tmp_path / "state.json", state)
    assert gzip.decompress((tmp_path / "small.txt.gz").read_bytes()).decode() == server.rows and (tmp_path / "stored.txt").read_text() == "plain"
    assert state["files"]["small.txt.gz"]["url"].endswith("#small.txt") and state["files"]["small.txt.gz"]["modified"] == "then"
    assert sum(server.asked) < len(server.body) / 4


def test_what_stops_it(tmp_path, server):
    with pytest.raises(KeyError):
        fetch.zip_member(tmp_path, "a", "https://example.org/all.zip#missing.txt")
    server.etag[:] = ['"1"', '"1"', '"2"']
    with pytest.raises(fetch.SourceChanged):
        fetch.zip_member(tmp_path, "a", "https://example.org/all.zip#small.txt")
    server.etag[:] = ['"1"']
    at = server.body.index(b"small.txt") + 60
    server.body = server.body[:at] + b"\0\0\0" + server.body[at + 3:]
    with pytest.raises((OSError, fetch.zlib.error)):
        fetch.zip_member(tmp_path, "a", "https://example.org/all.zip#small.txt")
    assert not (tmp_path / "a").exists()
