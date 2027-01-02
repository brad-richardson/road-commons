"""Where things lie on this computer. The only file of the pipeline that names folders of the Mac; every other file asks here, and the environment goes before what stands here.

    RST_DATA      raw/, out/, borders/ and tmp/       RST_MAP       products of map/                 RST_QUIET   while this file is there, long jobs wait
    RST_HELD      the project road-attributes         COVERAGE_MAP  products of coverage_map/        RST_LIB     the map's JavaScript
    RST_OUT       out/, if it is not in RST_DATA      OSM_COPIES    work of osm_copies.py            RST_FONT    a font file for map/pictures.py
    RST_PIECES    Overture's pieces for osm_copies.py
    RST_TMP       what DuckDB puts aside, $RST_DATA/tmp    RST_HOSTS     the notes of hosts.py        LAW_STORE   texts of laws

On another computer than the Mac there are no usual folders: a name that is not set gives a folder that cannot be there and that says what is missing.

**One place counts.** `writer.yaml` names the computer and the folder where raw/ and out/ are made at present, and the folders in which nothing may be written. safely.py asks allowed() before it writes any table,
download or paper, and so does every step of `rst` that writes, so that two computers never make the same table and a backup stays as it is. Trials in other folders are free. See README.md, "Two computers"."""
import os, pathlib, sys

import yaml

MAC = {"RST_DATA": "/Volumes/Closed SSD/road-data-build", "RST_HELD": "/Volumes/Closed SSD/road-attributes", "RST_MAP": "/Volumes/external-disk/road-data-build-map",
       "COVERAGE_MAP": "/Volumes/external-disk/road-commons-coverage", "RST_QUIET": "/private/tmp/claude-501/s/650975030702/scratchpad/QUIET", "RST_FONT": "/System/Library/Fonts/HelveticaNeue.ttc", "RST_PIECES": "/Volumes/external-disk"}
WITHIN = {"RST_OUT": ("RST_DATA", "out"), "OSM_COPIES": ("RST_DATA", "tmp/osm-copies"), "RST_LIB": ("RST_MAP", "page/lib"), "RST_NATURALEARTH": ("RST_MAP", "naturalearth"), "LAW_STORE": ("RST_DATA", "raw/_laws"), "RST_TMP": ("RST_DATA", "tmp")}
FILE = pathlib.Path(__file__).with_name("writer.yaml")


class NotHere(SystemExit):
    """This folder is not to be written on this computer."""


def folder(name):
    """The folder, or file, of one of the names above."""
    if value := os.environ.get(name):
        return pathlib.Path(value)
    if name in WITHIN:
        return folder(WITHIN[name][0]) / WITHIN[name][1]
    return pathlib.Path(MAC[name] if sys.platform == "darwin" else f"/{name} is not set")


def writer():
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


def inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")


CLOSED = None


def allowed(path):
    """Stops with NotHere if nothing may be written at this path, also when a link leads there."""
    global CLOSED
    if CLOSED is None:
        CLOSED = writer()["closed"]
    for c in CLOSED:
        if inside(path, c["folder"]):
            w = writer()["counts"]
            raise NotHere(f"{path}: nothing is written in {c['folder']}: {c['why']}. What counts is {w['folder']} on {w['computer']}, since {w['since']} (rst/writer.yaml). "
                          "For a trial set RST_DATA and RST_TMP to folders of your own")


def counts(data):
    """Whether this computer and this folder are the ones that count."""
    w = writer()["counts"]
    return os.uname().nodename.split(".")[0].lower() == w["computer"] and os.path.realpath(data) == os.path.realpath(w["folder"])
