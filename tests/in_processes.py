"""What the processes of test_build_faster.py begin with. In a module of its own: another process imports the module that a function stands in, and the tests and what they need are not all to be had there."""
import multiprocessing, time

from rst import hpms_years, osm_checks, release

BEGIN = release.at_work


def begin(shared):
    """at_work() in the processes of a test, without the question that conftest.py takes away in the tests' own."""
    osm_checks.problems = lambda *a, **k: ([], [])
    return BEGIN(shared)


def begin_with_years(file, shared):
    """As begin(), with another rule for the years of HPMS."""
    hpms_years.FILE = file
    return begin(shared)


def begin_badly(shared):
    """As begin(), and laying out `bb` fails after a while, when the others are at work too."""
    real = release.hold
    def hold(con, name, table, *more):
        if "/bb/" in str(table):
            time.sleep(0.5)
            raise ValueError("this went wrong")
        return real(con, name, table, *more)
    if multiprocessing.parent_process():  # in the processes only, or the tests after this one would have it too
        release.hold = hold
    return begin(shared)
