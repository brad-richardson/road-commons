"""Several jobs at once, each in a process of its own: rst/side_by_side.py. The jobs stand here at the top, because another process has to find them by name."""
import multiprocessing, os, pathlib, signal, subprocess, sys, time

import duckdb, pytest

from rst import convert, safely, side_by_side

REPO = pathlib.Path(__file__).resolve().parent.parent


def begin(folder):
    return pathlib.Path(folder)


def note(folder, name, seconds=0.0):
    (folder / f"{name}.txt").write_text(f"{time.time()} {os.getpid()}")
    time.sleep(seconds)
    return name.upper()


def fails(folder, how):
    time.sleep(0.2)
    if how == "exit":
        raise SystemExit("mend the rule")
    if how == "fault":
        raise ValueError("no such column")
    if how == "killed":
        os.kill(os.getpid(), signal.SIGKILL)
    return lambda: "cannot go through a pipe"


def held(folder):
    safely.CACHED.append("x")


def spill_folders(folder):
    ask = lambda con: con.execute("select current_setting('temp_directory')").fetchone()[0]
    return ask(convert.connect()), ask(convert.connect())


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def pids(folder):
    return {int(f.read_text().split()[1]) for f in folder.glob("*.txt")}


@pytest.mark.parametrize("n", [1, 3])
def test_results_come_by_job_and_not_by_time(tmp_path, n):
    with side_by_side.Workers(begin, (tmp_path,), n) as work:
        jobs = [work.add(name, note, name, seconds) for name, seconds in (("a", 0.5), ("b", 0.0), ("c", 0.1), ("d", 0.0))]
        assert work.values(jobs) == ["A", "B", "C", "D"] and all(j.seconds >= 0 for j in jobs)
        seen = []
        work.add("e", note, "e")
        for job in work.as_done():  # jobs can bring others
            seen.append(job.name)
            if job.name == "e":
                work.add("f", note, "f")
        assert seen == ["e", "f"]
    assert (pids(tmp_path) == {os.getpid()}) == (n == 1) and len(pids(tmp_path)) <= n
    assert not multiprocessing.active_children() and not any(alive(p) for p in pids(tmp_path) - {os.getpid()})


def test_the_largest_goes_first(tmp_path):
    with side_by_side.Workers(begin, (tmp_path,), 2) as work:
        for name, size in (("small", 1), ("large", 9), ("middle", 5), ("least", 0)):
            work.add(name, note, name, 0.4, size=size)
        list(work.as_done())
    at = {f.stem: float(f.read_text().split()[0]) for f in tmp_path.glob("*.txt")}
    assert max(at["large"], at["middle"]) < min(at["small"], at["least"])


@pytest.mark.parametrize("how, says", [("exit", "^b: mend the rule$"), ("fault", "^b: ValueError: no such column$"), ("killed", "^b: its process ended without a word .exit code -9"), ("pipe", "^b: .*(pickle|local object)")])
def test_an_error_names_the_job_and_leaves_no_process(tmp_path, how, says):
    t = time.time()
    with pytest.raises(SystemExit, match=says):
        with side_by_side.Workers(begin, (tmp_path,), 3) as work:
            jobs = [work.add("a", note, "a", 60), work.add("b", fails, how), work.add("c", note, "c", 60)]
            work.values(jobs)
    assert time.time() - t < 30 and not multiprocessing.active_children() and not any(alive(p) for p in pids(tmp_path))


def test_one_worker_stops_with_the_error_itself(tmp_path, capsys):
    with pytest.raises(ValueError, match="no such column"), side_by_side.Workers(begin, (tmp_path,), 1) as work:
        work.values([work.add("b", fails, "fault")])
    assert "stopped at b" in capsys.readouterr().err


def test_no_process_outlives_the_one_that_started_it(tmp_path):
    """Also when that is killed and can tell nobody."""
    p = subprocess.Popen([sys.executable, "-c", f"""if __name__ == "__main__":
        from rst import side_by_side
        from tests.test_side_by_side import begin, note
        with side_by_side.Workers(begin, ({str(tmp_path)!r},), 2) as work:
            work.values([work.add(n, note, n, 120) for n in "ab"])"""], cwd=REPO, env=os.environ | {"PYTHONPATH": str(REPO), "TMPDIR": str(tmp_path)})
    until = time.time() + 60
    while len(list(tmp_path.glob("*.txt"))) < 2 and time.time() < until:
        time.sleep(0.1)
    time.sleep(0.3)
    theirs = pids(tmp_path)
    assert len(theirs) == 2
    p.kill(), p.wait()
    while any(map(alive, theirs)) and time.time() < until:
        time.sleep(0.1)
    assert not any(map(alive, theirs))


def test_every_connection_puts_its_rows_aside_elsewhere(tmp_path):
    with side_by_side.Workers(begin, (tmp_path,), 2) as work:
        got = work.values([work.add(str(i), spill_folders, size=0) for i in range(4)])
        folders = [f for pair in got for f in pair]
        assert len(set(folders)) == 8 and all(f.startswith(work.aside) for f in folders)
    assert not pathlib.Path(work.aside).exists()
    assert convert.ASIDE is None


def test_what_a_process_noted_comes_back(tmp_path, monkeypatch):
    monkeypatch.setattr(safely, "CACHED", [])
    with side_by_side.Workers(begin, (tmp_path,), 2) as work:
        work.values([work.add(str(i), held) for i in range(3)])
    assert safely.CACHED == ["x"] * 3


def test_the_number_is_a_number(monkeypatch):
    for text, n in (("", 1), ("4", 4)):
        monkeypatch.setenv("RST_WORKERS", text)
        assert side_by_side.wanted() == n
    for text in ("0", "four", "-1"):
        monkeypatch.setenv("RST_WORKERS", text)
        with pytest.raises(SystemExit, match="RST_WORKERS"):
            side_by_side.wanted()
