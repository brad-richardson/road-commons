"""Two facts for every source: is its license share-alike, and may its data go into OpenStreetMap? Both come from lists made by hand: license_use.yaml by license, osm_permissions.yaml by source.
Data under a share-alike license is not republished since 2026-12-25 (DECISIONS.md, 3): share_alike() is what publish-check, the release and the site ask."""
import functools, pathlib, re

import yaml

HERE = pathlib.Path(__file__).resolve().parent
YES, ASK, OPEN, NO = "yes", "needs permission", "not settled", "no"
ON_FILE = "yes, permission on file"
COLUMNS = ("share_alike", "osm_import")


@functools.cache
def licenses():
    return yaml.safe_load((HERE / "license_use.yaml").read_text(encoding="utf-8"))


@functools.cache
def permissions():
    return yaml.safe_load((HERE / "osm_permissions.yaml").read_text(encoding="utf-8"))


def share_alike(license, name=""):
    """Whether a license asks others to publish what they build from the data under the same license: by the list, or by its name if the list has it not."""
    of = licenses().get(license)
    return bool(of["share_alike"] if of else re.search(r"-SA\b|ODbL|GPL|share.?alike", f"{license or ''} {name or ''}", re.I))


def facts(source, license):
    """{"share_alike": "true" or "false", "osm_import": one of the four values, or ON_FILE}, as text for a CSV."""
    if license not in licenses():
        raise SystemExit(f"{source}: the license {license} is not in rst/license_use.yaml; read it and add it there")
    of = licenses()[license]
    given = source in permissions() and of["osm_import"] in (ASK, OPEN)
    return {"share_alike": str(of["share_alike"]).lower(), "osm_import": ON_FILE if given else of["osm_import"]}
