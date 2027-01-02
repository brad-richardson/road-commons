"""The rules in YAML that a build asks for again and again, read once as long as the file stays the same. In a build of 190 small tables, reading them anew each time took more than half of the time."""
import functools, os

import yaml


def read(path):
    """What stands in the file. Everybody gets the same object, so nobody may change it."""
    s = os.stat(path)
    return _read(str(path), s.st_ino, s.st_mtime_ns, s.st_size)


@functools.lru_cache(maxsize=32)
def _read(path, *_):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)
