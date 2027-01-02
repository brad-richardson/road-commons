"""No test touches the note of hosts that the programs on this computer share."""
import sys

import pytest

from rst import fetch


@pytest.fixture(autouse=True)
def own_hosts(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("RST_HOSTS", str(tmp_path_factory.mktemp("hosts")))
    fetch.GONE.clear()


@pytest.fixture(autouse=True)
def no_look_at_osm_checks(monkeypatch):
    """publish-check asks rst/osm_checks.csv about every table with lines, and made-up tables are not in it. test_osm_check.py tests the question itself."""
    from rst import osm_checks
    monkeypatch.setattr(osm_checks, "problems", lambda *a, **k: ([], []))


GUARD = {"on": False}


def no_way_out(event, args):
    """Every connection that Python opens to another computer has to be made in the turn of a host (hosts.turn), whatever library asks for it."""
    if not GUARD["on"] or event not in ("socket.connect", "socket.getaddrinfo"):
        return
    to = args[1] if event == "socket.connect" else args[:2]
    if isinstance(to, tuple) and to[0] and not str(to[0]).startswith(("127.", "::1", "localhost")):
        from rst import hosts
        turns = {h.partition(":")[0] for h in hosts.MINE.__dict__.get("turns", {})}
        if not turns or event == "socket.getaddrinfo" and str(to[0]).lower() not in turns:
            raise SystemExit(f"{event} to {to[0]} without the turn of a host: go through robots.opened, look.page or fetch")


sys.addaudithook(no_way_out)


@pytest.fixture(autouse=True)
def guard():
    GUARD["on"] = True
    yield
    GUARD["on"] = False
