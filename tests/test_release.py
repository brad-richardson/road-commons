import csv, hashlib, json, pathlib, re, shutil

import pytest, yaml

from rst import attributes, convert, overture_check, overture_form, provenance, public_names, release, safely
from tests.test_provenance import CFG, RECORD, REPO, con, done  # noqa: F401  (fixtures)
from tests.test_overture import table as made_table

TAKEN = {r["source"] for r in csv.DictReader((REPO / "rst/release_seventh_batch.csv").open()) if r["take"] == "yes"}
PIPELINES = [p for p in sorted((REPO / "pipelines").glob("*.yaml")) if not p.name.startswith(".")]


def test_a_finished_source_is_ready_and_a_prepared_one_never(done):
    raw, out = done
    assert provenance.publish_problems(CFG, lambda a: RECORD, [RECORD], raw, out)[0] == []
    for record in (RECORD, RECORD | {"license": RECORD["license"] | {"share_alike": "yes", "redistribute": "share_alike"}}):
        problems = provenance.publish_problems(CFG | {"prepared": True}, lambda a: record, [record], raw, out)[0]
        assert any(p.startswith("prepared, not run") for p in problems)


def test_a_file_from_this_computer_is_never_released(done):
    raw, out = done
    state = json.loads((raw / "XX/state.json").read_text())
    state["files"]["a.csv"]["url"] = "file:///Volumes/disk/a.csv"
    (raw / "XX/state.json").write_text(json.dumps(state))
    problems = provenance.publish_problems(CFG, lambda a: RECORD, [RECORD], raw, out)[0]
    assert len(problems) == 1


def test_the_mark_is_found_at_the_top_only(tmp_path):
    def marked(text):
        (tmp_path / "a.yaml").write_text(text)
        return provenance.config(tmp_path / "a.yaml")["prepared"]
    assert marked("# Sweden. PREPARED, NOT RUN: needs an account.\nid: a\n") and marked("# one\n# PREPARED\nconverter: x\nid: a\n")
    assert not marked("# done\nid: a  # was PREPARED\n") and not marked("id: a\n")


RUN_BY_HAND = {"fr_signalisation_vma", "fr_signalisation_vma_2024", "au_qld_traffic_census", "ca_qc_mtmd_aadt", "ca_qc_rqrr", "fr_tmja_rrn", "mx_sict_capacity_sections", "mx_sict_capacity_sections_attributes", "mx_sict_datos_viales", "se_nvdb_hastighetsgrans", "se_nvdb_slitlager", "se_nvdb_vagbredd", "se_trafikverket_adt",
               "se_trafikverket_korfalt", "si_dri_pldp", "us_ma_massdot_road_inventory_2025", "us_ma_massdot_road_inventory_2025_attributes",
               "tw_freeway_speed_limits", "tw_freeway_traffic_signs", "tw_provincial_highway_speed_signs", "tw_provincial_highway_traffic_survey", "nl_ov_verkeersintensiteit", "nl_ut_verkeersintensiteit_milieu", "fr_aveyron_vitesse",
               "fr_lozere_vitesse", "fr_cannes_vitesse", "fr_lille_comptages", "fr_rouen_comptages", "fr_bordeaux_comptages", "fr_toulouse_comptages", "it_bologna_citta30", "es_madrid_imd", "es_madrid_imd_2020", "es_cyl_anchura_carreteras",
               "br_sp_saopaulo_cet_camera_limits", "us_wake_county_nc_streets", "us_ma_aadt", "is_natt_is50v_roads", "be_ngi_top10vector_roads", "dk_vd_state_road_limits", "us_mn_open_centerlines"}  # run on files that a person downloaded, Denmark's and Minnesota's only for the proof of the license; Queensland's of 2026 came by script, before redirects were held against robots.txt


RUN_BY_HAND |= {"es_vitoria_red_viaria", "be_la_louviere_voiries", "ca_yt_whitehorse_ng911_roads", "ca_yt_road_network", "fr_rrn_nombre_voies", "pt_ip_rede_rodoviaria",
                "es_madrid_carriles", "fr_nantes_troncon_chaussee", "es_ic_eiel", "es_castellon_eiel_carreteras", "ch_bs_dtv_geschwindigkeitsmonitoring", "ch_sg_stgallen_miv",
                "pt_lisboa_trafego", "fr_nievre_trafic", "fr_pyrenees_orientales_comptages", "fr_lozere_comptages", "fr_aix_marseille_trafic_2020", "it_firenze_a1_traffico",
                "gb_tfwm_survey_counts_2025", "it_bologna_traffico_spire", "it_bari_flussi", "bg_toll_traffic_intensity",
                "fr_rennes_vitesse", "us_ma_massdot_speed_limit_signs", "de_mv_rostock_verkehrszeichen", "fr_doubs_comptages", "be_vlg_wegenregister"}  # batch 2, December 2026
RUN_BY_HAND |= {"fr_tours_limitation_vitesse", "de_bast_dauerzaehlstellen", "be_liege_vitesses", "re_rn_speed_limits", "re_rn_aadt", "fr_charente_maritime_vitesse", "at_umgebungslaerm_strassen_2025",
                "fr_finistere_vitesse", "fr_finistere_trafics"}  # part 3, December 2026

@pytest.mark.parametrize("path", [p for p in PIPELINES if "file://" in p.read_text() and p.stem not in RUN_BY_HAND], ids=lambda p: p.stem)
def test_sources_that_wait_for_a_file_are_marked(path):
    """Add a source to RUN_BY_HAND only when it was run on the publisher's file."""
    assert provenance.config(path)["prepared"]


def test_credit_lines_are_credit_lines():
    """A note such as "see the licence page" would be printed as the credit."""
    cat = provenance.catalogue(REPO)
    for path in PIPELINES:
        for r in provenance.records_of(provenance.config(path), cat)[1]:
            assert not re.match(r"(?i)(none|see |optional|not )", r["license"]["attribution"]), r["id"]


def test_folders():
    where = release.places(REPO)
    assert release.folder_of("US-RI", "a", where) == "north-america/us/ri/a" and release.folder_of("GB", "b", where) == "europe/gb/countrywide/b"
    areas = {a for p in PIPELINES for a in yaml.safe_load(p.read_text())["areas"]}
    assert all(release.folder_of(a, "x", where) for a in areas)


@pytest.fixture
def released(con, done, tmp_path, monkeypatch):
    """A release of three sources: two that may go out, under different licenses, and a prepared one, made from the same small table."""
    raw, out = done
    repo, data = tmp_path / "repo", tmp_path / "data"
    for d in ("pipelines", "sources", "areas", "rst"):
        (repo / d).mkdir(parents=True)
    (repo / "rst/hosting.yaml").write_text("base: https://data.roads.test/\n")
    (repo / "areas/road_totals.csv").write_text("country,name,continent\nXX,Exland,Europe\n")
    for n in ("README.md", "release_fields.md", "release_readme.md", "release_notes.md"):
        (repo / "rst" / n).write_text((REPO / "rst" / n).read_text())
    (repo / "website").mkdir()
    (repo / "website/regions.csv").write_text("code,name\nXX-01,First\nXX-02,Second\n")
    monkeypatch.setattr(provenance, "commit", lambda _: "abc")
    records = {"aa": RECORD, "bb": RECORD | {"license": RECORD["license"] | {"spdx": "CC0-1.0", "name": "CC0 1.0"}}, "cc": RECORD}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump([r | {"id": i} for i, r in records.items()]))
    for i, r in records.items():
        cfg, r = CFG | {"id": i}, r | {"id": i}
        (repo / f"pipelines/{i}.yaml").write_text(("# PREPARED\n" if i == "cc" else "") + yaml.safe_dump(cfg))
        for kind, src in (("raw", raw), ("out", out)):
            (data / kind).mkdir(exist_ok=True, parents=True)
            __import__("shutil").copytree(src, data / kind / i)
        convert.convert(cfg, data / "raw" / i, data / "out" / i, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, r, repo, data / "raw" / i, a))
        stats = {"total": {"speed_limits": {"rows_all": 2, "ok_rows": 2, "ok_km": 2.2, "ok_km_once": 2.2, "flags": {}}}, "problems": [], "by_area": {"XX": {"speed_limits": {"ok_km_once": 2.2}}}}
        (data / "out" / i / "stats.json").write_text(json.dumps(stats))
        provenance.describe(cfg, r, [r], repo, data / "raw" / i, data / "out" / i)
    release.build(tmp_path / "rel", "2026-12", repo, data, report="https://roads.test/report")
    return tmp_path / "rel/2026-12", data


def failed(home):
    return {name: f for name, _, f in release.check(home) if f and "their country" not in name}


def test_release(released):
    home, data = released
    index = list(public_names.read(home / "index.csv"))
    assert [r["path"] for r in index] == ["2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet", "2026-12/open/europe/xx/countrywide/bb/speed_limits.parquet"]
    assert json.loads(index[0]["basis"])["posted"]["rows"] == 2 and float(index[0]["km"]) > 0 and index[0]["shape"] == "lines"
    kept_out = list(csv.DictReader((home.parent / "2026-12.not_released.csv").open()))
    assert [r["source"] for r in kept_out] == ["cc"] and "prepared" in kept_out[0]["reasons"]
    assert index[0]["url"] == "https://data.roads.test/2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet"
    paper = json.loads((home / "open/europe/xx/countrywide/aa/metadata.json").read_text())
    assert paper["dataset"] == "aa" and not {"id", "group", "theme"} & {*paper, *paper["files"][0]} and all(paper[k] and paper[k] == index[0][k] for k in release.FACTS) and paper["source_fields"]["speed_limits"]["speed_limit"]["from"]
    assert json.loads((home.parent / "latest/latest.json").read_text())["release"] == "2026-12" and (home.parent / "latest/index.csv").read_bytes() == (home / "index.csv").read_bytes()
    assert failed(home) == {}


def test_check_finds_what_must_not_go_out(released):
    home, data = released
    folder = home / "open/europe/xx/countrywide/aa"
    (folder / "ATTRIBUTION.txt").write_text(f"see {pathlib.Path.home()}/dev and mail someone@roads.test, road-data-build")
    (home / "stray.txt").write_text("x")
    rows = list(public_names.read(home / "index.csv"))
    rows[1] |= {"license": "CC-BY-SA-4.0", "license_name": "CC BY-SA 4.0", "share_alike": "true"}
    (home / "index.csv").write_text(release.as_csv(rows, release.INDEX))
    found = " / ".join(failed(home))
    for part in ("in the index", "local path", "email address", "user or computer name", "internal name", "credit line present", "share-alike data only in its own tree"):
        assert part in found
    assert (data / "out/aa/speed_limits/XX.parquet").exists()


def test_the_notice_that_there_is_no_warranty_must_stand_where_people_look(released):
    home, _ = released
    folder, says, name = home / "open/europe/xx/countrywide/aa", release.NO_WARRANTY, "the notice that there is no warranty is in the README, in the notes and beside each table"
    readme = (home / "README.md").read_text()
    assert readme.index("## No warranty") < readme.index("## What leads to wrong answers") and release.NO_CONDITION in readme
    assert says in (home / "ATTRIBUTION.md").read_text() and says in (folder / "LICENSE.txt").read_text() and says in json.loads((folder / "metadata.json").read_text())["no_warranty"]
    assert says in json.loads((home.parent / "latest/latest.json").read_text())["no_warranty"]
    con = release.connect()
    assert says in provenance.read_metadata(con, folder / "speed_limits.parquet")["no_warranty"]
    assert con.execute(f"select decode(value) from parquet_kv_metadata('{home}/index.parquet') where decode(key) = 'no_warranty'").fetchone()[0].startswith(says)
    for text in (re.sub(r"## No warranty.*?(?=## )", "", readme, flags=re.S), readme.replace("## No warranty", "## More"), readme.replace("not liable", "liable"), readme.replace(release.NO_CONDITION, "")):
        (home / "README.md").write_text(text)
        assert failed(home) == {name: ["README.md: the section `No warranty` is missing or has other words"]}
    (home / "README.md").write_text(readme)
    (folder / "LICENSE.txt").write_text((folder / "LICENSE.txt").read_text().replace(says, ""))
    assert list(failed(home)) == [name]


def test_publishers_words_on_warranty_are_a_link_beside_the_table(released):
    """aa has none in this test; what a source with a page gets is read from the papers' own functions."""
    home, _ = released
    assert "publisher_on_warranty" not in json.loads((home / "open/europe/xx/countrywide/aa/metadata.json").read_text())
    known, cat = release.disclaimers.judged(REPO), provenance.catalogue(REPO)
    assert not set(known["pages"]) & set(known["none"]) and all(u.startswith("https://") for u in known["pages"].values()) and all(known["none"].values())
    assert {*known["pages"], *known["none"]} <= {p.stem for p in PIPELINES}
    source, page = "ca_ab_traffic_volumes", known["pages"]["ca_ab_traffic_volumes"]
    row = {"source": source, "group": "open", "country_name": "Canada", "attribution": "x", "license_name": "y", "license_url": "https://y.test", "title": "t", "publisher": "p", "info_page": "i", "last_pulled": "2026-12-23"}
    assert f"warranty or liability: <{page}>" in release.all_credits([row], cat, REPO)
    assert release.public_metadata({}, "x", None, None, {}, warranty=page)["publisher_on_warranty"] == page


def test_words_on_warranty_are_found_in_saved_copies(tmp_path):
    (tmp_path / "a.html").write_text("<p>The data is provided &quot;as is&quot;.</p>")
    (tmp_path / "b.html").write_text("<p>Traffic counts of the city.</p>")
    (tmp_path / "c.bin").write_bytes(b"\0\1")
    (tmp_path / "evidence.json").write_text(json.dumps([{"file": f"{n}", "name": n, "url": "https://roads.test/" + n} for n in ("a.html", "b.html", "c.bin")]))
    found, unread = release.disclaimers.look(tmp_path)
    assert list(found) == ["a.html"] and unread == ["c.bin"]


def test_known_findings_hide_nothing_else(released):
    home, _ = released
    (home / "open/europe/xx/countrywide/aa/ATTRIBUTION.txt").write_text((home / "open/europe/xx/countrywide/aa/ATTRIBUTION.txt").read_text() + "office@roads.test")
    known = {"texts": [{"source": "aa", "text": "office@roads[.]test", "reason": "x"}]}
    assert [n for n, _, f in release.check(home, known=known) if f and "country" not in n] == []
    (home / "open/europe/xx/countrywide/aa/LICENSE.txt").open("a").write("someone@roads.test")
    assert [n for n, _, f in release.check(home, known=known) if f and "country" not in n] == ["no email address in papers and table metadata"]


def test_each_flag_has_a_meaning_of_its_own():
    known = release.meanings(REPO)
    text = (REPO / "rst/README.md").read_text().split("| Flag | Meaning |")[1].split("\n\n")[0]
    assert len(set(known.values())) == len(known) and not re.findall(r"(?m)^\| `\w+`, `.*$", text)


def test_every_flag_in_the_configs_is_explained():
    """Flags reach the user README with their meaning from rst/README.md."""
    known, used = release.meanings(REPO), set()
    for p in PIPELINES:
        cfg = provenance.config(p)
        for part in (cfg, *cfg["tables"].values()):
            used |= set(part.get("flags") or {}) | {v for v in (part.get("no_value_codes") or {}).values() if v}
        used |= {f"{attributes.base(name)}_not_believed" for name, a in (cfg["tables"].get("road_attributes", {}).get("attributes") or {}).items() if isinstance(a, dict) and a.get("not_believed")}
    assert set(map(overture_form.flag, used)) - set(known) == set()


def test_links_with_home_in_them_are_not_local_paths():
    assert not re.search(release.PRIVATE["local path"], "https://www.arcgis.com/home/item.html?id=1")
    assert all(re.search(release.PRIVATE["local path"], t) for t in ("see /home/me/x", "file:///a", "W:\\a", "/Volumes/x"))


def test_the_queries_in_the_papers_run(released, con):  # noqa: F811
    """`release check` runs every query of README.md and FIELDS.md on the files here; they ask for places that the edition has."""
    home, data = released
    readme, fields = ((home / n).read_text() for n in ("README.md", "FIELDS.md"))
    assert readme.count("```sql") == 4 and fields.count("```sql") == 0 and "country = 'xx'" in readme and "I-71 in Ohio" not in readme  # Ohio and the two federal years only go out with the USA
    index = release.read_index(home / "index.csv")
    look = lambda text: release.bad_queries(home, index, {"README.md": text})
    assert look(readme) == [] and release.bad_queries(home, index, {"FIELDS.md": fields}) == []
    assert look(readme.replace("country = 'xx' AND type = 'speed_limits'\nORDER", "country = 'fr'\nORDER")) == ["README.md, query 1: no rows"]
    assert "query 2: Binder Error" in look(readme.replace("l.direction,", "l.way,"))[0]
    con.execute(f"create view t as from read_parquet('{home}/open/europe/xx/countrywide/aa/speed_limits.parquet')")
    (notes,) = re.findall(r"```sql\n(.+?)```", (REPO / "rst/release_notes.md").read_text(), re.S)
    assert {"source_id", "source_record_id", "area", "road_name", "road_ref", "license", "retrieved_on", "flags"} <= {d[0] for d in con.execute(notes.replace("read_parquet('<address of the table>')", "t")).description}
    site = (REPO / "website/example.sql").read_text().replace("{{type}}", "type").replace("{{base}}/{{release}}/index.parquet", f"{home}/index.parquet").replace("'no' AND state = '03'", "'xx'").replace("getvariable('files')", f"'{home}/open/europe/xx/countrywide/aa/speed_limits.parquet'")
    assert con.execute(site).fetchall() == [(50.0, 1.0), (80.0, 1.0)]  # it names nothing that moved, so it runs on editions before and after


@pytest.mark.parametrize("name", ["2026-12-25", "2026-12-25.10", "2026-12-25.x", "latest"])
def test_an_edition_is_named_by_the_day_and_a_number(name, tmp_path):
    """So a second edition on the same day comes after the first in the alphabet, and after every older name."""
    with pytest.raises(SystemExit, match="is no name for an edition"):
        release.build(tmp_path, name, REPO, tmp_path)
    assert sorted(["2026-12-26.0", "2026-12-25.1", "2026-12-24", "2026-12-25.0"]) == ["2026-12-24", "2026-12-25.0", "2026-12-25.1", "2026-12-26.0"]


def test_examples_ask_one_edition_and_not_the_latest():
    for path in ("rst/release_readme.md", "website/example.sql"):
        assert "latest/index" not in (REPO / path).read_text(encoding="utf-8")


def test_places_for_the_queries_are_in_the_edition():
    row = lambda country, state="countrywide", **k: {"theme": "speed_limits", "rows_with_value": 5, "country": country, "country_name": country.upper(), "state": state, "group": "open", "box": [1, 2, 3, 4]} | k
    assert release.example_places([row("nz"), row("no", "03")])["box_name"] == "Oslo" and release.example_places([row("nz"), row("us", "ri")])["place_country"] == "nz"
    assert release.example_places([row("nz"), row("us", "oh")])["box_where"] == "country = 'us' AND state = 'oh'" and release.example_places([row("at", rows_with_value=0)]) == {}


def test_the_sentence_about_the_kinds_of_limits_names_only_what_is_there():
    said = release.kinds_of_limits
    assert said({"unknown": 1, "posted": 0}).startswith("No publisher in this release") and said({}) == ""
    assert said({"posted": .3, "unknown": .698, "estimated": .002, "statutory_default": 0}) == ("By length, 30% are marked as set for this road by a sign, an order or a register, for 70% the publisher does not say whether the limit is on a sign or a "
                                                                                               "general rule, and less than 1% were worked out by the publisher.")


def test_what_the_check_refuses_in_the_papers(released):
    home, _ = released
    paper = home / "open/europe/xx/countrywide/aa/metadata.json"
    paper.write_text(json.dumps(json.loads(paper.read_text()) | {"known_faults": "The manual, seen only as quoted in a search result, says so.", "info_page": "https://example.org/x"}))
    found = failed(home)
    assert set(found) == {"no made-up address", "nothing about how we worked"} and "a search result" in found["nothing about how we worked"][0]
    for note in ("which could not be opened", "The pipeline flags 3 km", "(another project's check)", "was not read in the publisher's manual", "lanes, not converted yet", "See populated_miles_pct_by_state"):
        assert re.search(release.WORKING, note), note


def test_the_papers_of_the_catalogue_say_nothing_about_how_we_worked():
    """Of every source that a list lets out: the notes as a release prints them. A new note that fails here belongs in release_papers.yaml in other words."""
    cat, bad = provenance.catalogue(REPO), []
    assert release.stale_papers(REPO, cat) == []
    for cfg, record_of, _ in release.configs(REPO, cat):
        if cfg["id"] in TAKEN:
            for area in cfg["areas"]:
                rec = record_of(area)
                for text in (*release.said_of(REPO, rec, area), release.origin(rec)):
                    if m := re.search(release.WORKING, re.sub(r"https?://\S+", "", text or "")):
                        bad.append((rec["id"], text[max(0, m.start() - 60):m.end() + 40]))
    assert sorted(set(bad)) == []


def test_each_state_reads_only_about_itself():
    cat = provenance.catalogue(REPO)
    said = lambda area, source="us_fhwa_hpms_2025": " ".join(release.said_of(REPO, cat[source], area))
    assert "Texas" not in said("US-RI") + said("US-TX") and "6,070 km" in said("US-TX") and "6,070" not in said("US-RI") and "11,163" not in said("US-MO")
    assert "OpenStreetMap" not in said("US-RI") and "surface_doubtful" in said("US-TX", "us_fhwa_hpms_2025_attributes") and "surface_doubtful" not in said("US-RI", "us_fhwa_hpms_2024")


def test_notes_that_changed_stop_the_build(tmp_path):
    (tmp_path / "rst").mkdir()
    rec = {"id": "a", "quality_notes": "Good. The pipeline flags 3 rows.", "coverage_notes": None}
    papers = lambda **k: (tmp_path / "rst/release_papers.yaml").write_text(yaml.safe_dump(k))
    papers(sentences={"a": {"The pipeline flags 3 rows.": "Three rows have a flag."}})
    assert release.stale_papers(tmp_path, {"a": rec}) == [] and release.said_of(tmp_path, rec, "XX") == ("Good. Three rows have a flag.", None)
    assert "no longer in its notes" in release.stale_papers(tmp_path, {"a": rec | {"quality_notes": "Good."}})[0]
    papers(whole={"a": {"of": {"a": release.mark(rec)}, "known_faults": "All.", "coverage": "Much.", "areas": {"XX-1": "One."}}})
    assert release.stale_papers(tmp_path, {"a": rec}) == [] and release.said_of(tmp_path, rec, "XX-1") == ("All. One.", "Much.") and release.said_of(tmp_path, rec, "XX-2")[0] == "All."
    assert "the notes of a changed" in release.stale_papers(tmp_path, {"a": rec | {"quality_notes": "Bad."}})[0]


def test_no_road_counts_for_two_sources():
    def row(country, state, km, once=None, box=None, theme="speed_limits"):
        return {"continent": "asia", "country": country, "state": state, "theme": theme, "km": km, "km_once": once, "box": box}
    west, east, all_ = [0, 0, 1, 1], [2, 0, 3, 1], [0, 0, 3, 1]
    km = lambda *rows: release.road_km(rows, "speed_limits").get("asia")
    assert km(row("jp", "01", 400, 200, all_), row("jp", "01", 190)) == 200  # a table without lines may be on the same roads
    assert km(row("us", "ca", 5, 5, west), row("us", "ca", 4, 4, east)) == 9 and km(row("us", "ca", 5, 5, west), row("us", "ca", 4, 4, east), row("us", "ca", 20, 10, all_)) == 10
    assert km(row("de", "countrywide", 50, 50, all_), row("de", "nw", 30, 30, west), row("de", "sn", 25, 25, east)) == 55
    assert km(row("de", "countrywide", 50, 50, all_), row("fr", "44", 7, 7, west), row("fr", "44", 9, 9, theme="traffic")) == 57


def test_doubtful_rows_stay_in_the_tables_and_out_of_the_summary(con, tmp_path):  # noqa: F811
    path = tmp_path / "a.parquet"
    con.execute(f"""copy (select 50 speed_limit, null::varchar road_type, 1000 * n length_m, 'unknown' basis, if(n = 3, ['source_error_likely', 'x'], []) flags
        from range(1, 4) t(n)) to '{path}'""")
    f = release.facts(con, path, "speed_limits", True)
    assert (f["km"], f["km_doubtful"], f["basis"]["unknown"]["km"], f["basis_sound"]["unknown"]["km"]) == (6, 3, 6, 3)
    assert release.facts(con, path, "speed_limits", True, sound=False)["km_doubtful"] == 6
    row = {"continent": "asia", "country": "xx", "state": "01", "theme": "speed_limits", "km": 6, "km_once": 4, "km_doubtful": 3}
    con.execute(f"copy (select * replace (if(n = 1, ['non_inventory_direction', 'given_to_group'], flags) as flags), n from (select *, length_m / 1000 n from '{path}')) to '{tmp_path}/b.parquet'")
    f = release.facts(con, tmp_path / "b.parquet", "speed_limits", True, aside="list_contains(flags, 'non_inventory_direction')")  # the other side of a divided road
    assert (f["km"], f["km_doubtful"], f["km_left_out"], f["basis_sound"]["unknown"]["km"], f["flags_sound"]) == (6, 3, 1, 2, {})
    assert release.road_km([row], "speed_limits") == {"asia": 2}


def test_no_km_for_ferries_and_roads_not_built(con, tmp_path):  # noqa: F811
    """In every source. The second row of one line, for its other direction, is not even in `km`."""
    kinds = {1: ("two_way", "x"), 2: ("unbuilt", "x"), 4: ("two_way", "ferry"), 8: (None, "unbuilt"), 16: ("two_way", "second_side")}
    rows = " union all ".join(f"select 50 speed_limit, {'null' if r is None else repr(r)}::varchar road_type, 'posted' basis, ['{f}'] flags, 1000.0 * {km} length_m, {km}::smallint lanes, null::smallint lanes_forward, null::smallint lanes_backward, '{km}' lanes_original, 'both' direction" for km, (r, f) in kinds.items())
    path = tmp_path / "a.parquet"
    con.execute(f"copy (select *, {', '.join(f'null::varchar as {a}' for a in release.attributes.ATTRIBUTES if a not in ('lanes', 'lanes_forward', 'lanes_backward'))} from ({rows})) to '{path}'")
    f = release.facts(con, path, "speed_limits", True)
    assert (f["rows"], f["km"], f["km_left_out"], f["basis_sound"]["posted"]["km"]) == (5, 15, 14, 1)
    assert release.attribute_km(con, release.rows_of(path, "true"), "length_m")[0]["lane_count"]["km_one_side"] == 17  # facts() gives it km without the second side
    f = release.facts(con, path, "speed_limits", True, aside="road_type = 'two_way'")
    assert f["km_left_out"] == 15


def test_restrictions_wait_for_a_yes(released, monkeypatch):
    home, data = released
    assert {"restrictions", "clearances"} <= set(provenance.HELD_TABLES)
    monkeypatch.setitem(provenance.HELD_TABLES, "speed_limits", "not yet")
    assert all("speed_limits is not to be published: not yet" in r["reason"] and r["take"] == "no" for r in release.plan(home.parent.parent / "repo", data))


def test_the_tables_named_as_not_sound_exist():
    for k in release.unsound_tables(REPO):
        cfg = provenance.config(REPO / f"pipelines/{k['source']}.yaml")
        assert k["area"] in cfg["areas"] and k["theme"] in cfg["tables"] and k["name"] and k["reason"]


def test_limits_that_were_set_by_inference(con, tmp_path):  # noqa: F811
    path = tmp_path / "a.parquet"
    con.execute(f"""copy (select 60 speed_limit, null::varchar road_type, 1000.0 * n length_m, if(n = 1, 'posted', 'unknown') basis, if(n < 3, ['differs_from_general_limit'], []) flags from range(1, 4) t(n)) to '{path}'""")
    assert release.facts(con, path, "speed_limits", True)["inferred"]["unknown"]["km"] == 2
    text = (REPO / "rst/release_fields.md").read_text()
    assert "inferred from the value" in text and "proves nothing" in text and "general_limits.csv" not in release.meanings(REPO)["differs_from_general_limit"]


def test_a_batch(released, tmp_path):
    home, data = released
    (tmp_path / "batch.csv").write_text("source,take,reason\naa,yes,\nbb,no,a question is open\n")
    release.build(tmp_path / "rel", "2026-first", tmp_path / "repo", data, "https://roads.test/report", release.chosen(tmp_path / "batch.csv"), {"aa": "2999-01-01"})
    home = tmp_path / "rel/2026-first"
    table = home / "open/europe/xx/countrywide/aa/speed_limits.parquet"
    ours, con = data / "out/aa/speed_limits/XX.parquet", convert.connect()
    assert overture_check.lost(con, ours, table) == {"rows": 2} and overture_check.type_errors(con, table) == {}  # the same rows in the same order, and nothing lost
    meta, names = provenance.read_metadata(con, table), [c for c, _ in release.columns_of(con, table)]
    assert names[:2] == ["id", "row_key"] and not {"licence", "speed_limit_kmh"} & set(names) and meta["schema_version"] == release.SCHEMA_VERSION == "3.0" and "Road Commons" in meta["changes"] and "km/h" not in meta["changes"] and meta["last_changed_in"] == "2026-first" and "edition" not in meta and meta["license_name"] and not [k for k in meta if "licence" in k]
    assert not [k for k in meta if k.startswith("raw_")] and meta["terms_checked"] == "2999-01-01" and all(meta[k] for k in release.FACTS)
    out = {r["source"]: r["reasons"] for r in csv.DictReader((home.parent / "2026-first.not_released.csv").open())}
    assert out["bb"] == "not in this batch: a question is open" and "prepared" in out["cc"]
    (tmp_path / "short.csv").write_text("source,take,reason\naa,yes,\n")  # bb is not named: it must not slip in
    release.build(tmp_path / "rel", "2026-short", tmp_path / "repo", data, "x", release.chosen(tmp_path / "short.csv"))
    assert {r["id"] for r in public_names.read(home.parent / "2026-short/index.csv")} == {"aa"}
    (row,) = public_names.read(home / "SOURCES.csv")
    assert row["id"] == "aa" and row["attribution"] == RECORD["license"]["attribution"] and int(row["rows_limits"]) == 2
    readme = (home / "README.md").read_text()
    assert "This release is a first part" in readme and "  share-alike/..." not in readme and "Seoul" not in readme and "{{" not in readme
    assert failed(home) == {}


def test_the_plan_comes_from_the_catalogue_and_keeps_what_a_person_left_out(released, tmp_path, capsys):
    """aa and bb may go, cc is prepared only. One command, no list written by hand."""
    repo, (_, data), earlier = tmp_path / "repo", released, tmp_path / "earlier.csv"
    took = lambda rows: {r["source"]: (r["take"], r["left_out_by"], r["group"]) for r in rows}
    rows = release.plan(repo, data)
    assert took(rows) == {"aa": ("yes", "", "open"), "bb": ("yes", "", "open"), "cc": ("no", "catalog", "")} and "prepared" in rows[2]["reason"]
    (tmp_path / "next.csv").write_text(release.as_csv(rows, release.PLAN))
    assert release.chosen(tmp_path / "next.csv")["aa"] is None and release.chosen(tmp_path / "next.csv")["cc"]  # it is a list for --only
    earlier.write_text("source,take,reason,terms_read_again_on\naa,yes,the owner said so,2026-12-22\nbb,no,a question is open,\n")
    rows = release.plan(repo, data, earlier)
    assert took(rows)["bb"] == ("no", "earlier list", "open") and rows[1]["reason"] == "a question is open" and rows[0]["terms_read_again_on"] == "2026-12-22"
    release.show_plan(rows, earlier)
    assert "cc (not in the earlier list): " in capsys.readouterr().out
    records = yaml.safe_load((repo / "sources/a.yaml").read_text())
    lic = records[0]["license"]
    records[0]["license"] = lic | {"spdx": "LicenseRef-Own-Terms"}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))
    earlier.write_text("source,take,reason\nbb,no,x\n")
    from unittest import mock
    with mock.patch.object(provenance, "publish_problems", lambda *a: ([], [])):  # the files still name the old licence
        assert took(release.plan(repo, data, earlier))["aa"][:2] == ("no", "new license")
        earlier.write_text("source,take,reason\naa,yes,\nbb,yes,\n")
        assert took(release.plan(repo, data, earlier))["aa"][:2] == ("yes", "")
        records[0]["license"], records[0]["landing_url"] = lic, records[1]["landing_url"]
        (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))
        earlier.write_text("source,take,reason\nbb,no,its supplier is not known\n")
        row = release.plan(repo, data, earlier)[0]
        assert (row["take"], row["left_out_by"]) == ("no", "same page") and "`bb`, which was left out: its supplier is not known" in row["reason"]
        records[0] |= {"license": lic, "superseded_by": {"id": "bb", "why": "the same roads, newer"}}
        (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))
        row = release.plan(repo, data)[0]
        assert (row["take"], row["left_out_by"]) == ("no", "catalog") and "the same roads, newer" in row["reason"]
        records[0]["superseded_by"] |= {"keep_rows": True, "kept": "the roads that bb lacks"}
        (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))
        row = release.plan(repo, data)[0]  # build() would stop here
        assert (row["take"], row["left_out_by"]) == ("no", "catalog") and "no list of the rows that stay beside bb" in row["reason"]
        with mock.patch.object(release.editions, "stale", lambda *a: None):
            assert release.plan(repo, data)[0]["take"] == "yes"


def test_notes_for_those_who_have_the_edition_before(released):
    home, data = released
    repo, row = home.parent.parent / "repo", lambda **k: {"id": "new", "source": "new", "theme": "traffic", "country": "aa", "country_name": "Aland", "change": "new", "path": "x", "schema_version": release.SCHEMA_VERSION, "edition": "2026-12"} | k
    before = [row(id="old", schema_version="1.0"), row(id="lost")]
    index = [row(), row(country_name="Bland"), row(id="old", source="old", theme="speed_limits", change="changed")]
    text = release.news(index, before, [{"id": "lost", "reason": "it was closed", "theme": "traffic", "country": "aa", "state": "countrywide"}], "2027-01", repo, [{"path": "2026-12/x.parquet", "reason": "not clear"}])
    assert "**Aland, Bland:** traffic volumes (`new`)" in text and "`old`" not in text and "- `lost`, traffic volumes, Aland: it was closed" in text and "2026-12/x.parquet`: not clear" in text and "Column names changed" in text
    assert "{{" not in text and "`row_key` is new" in text and "Road attributes" not in text and "Of 3 tables 2 are new, 1 changed and 0 did not" in text
    text = release.news(index, [row(id="old")], [], "2027-01", repo)
    assert "`row_key` is new" not in text and "`row_key` is new" in release.news(index, [row(id="old", schema_version="2.1")], [], "2027-01", repo)  # said once
    assert "heavy_share_pct" not in release.news(index, [row(id="old", schema_version="2.1")], [], "2027-01", repo) and "Column names changed" not in text and "Withdrawn" not in text
    assert "heavy_share_pct" not in text  # they have the new columns already
    text = release.news(index, [row(id="old", schema_version="2.0")], [], "2027-01", repo)
    assert "heavy_share_pct" in text and "Column names changed" not in text and "Victoria" not in text and "Column names changed" in release.news(index, [row(id="old", schema_version="1.0")], [], "2027-01", repo)


def test_a_signed_link_of_the_publisher_stays_home():
    pulled = {"download_page": "https://roads.test/a.csv"}
    assert release.public_metadata({"data_url": "https://roads.test/a.csv?sv=1&sig=abc"}, "x", None, None, pulled)["data_url"] == "https://roads.test/a.csv"
    assert release.public_metadata({"data_url": "https://roads.test/a.csv?id=1"}, "x", None, None, pulled)["data_url"] == "https://roads.test/a.csv?id=1"


def test_who_made_the_values_stands_in_every_paper(released):
    home, data = released
    repo = home.parent.parent / "repo"
    folder = "open/europe/xx/countrywide/aa"
    said = lambda h: (json.loads((h / folder / "metadata.json").read_text())["origin_of_values"], public_names.read(h / "SOURCES.csv")[0]["origin_of_values"],
                      provenance.read_metadata(convert.connect(), h / folder / "speed_limits.parquet")["origin_of_values"])
    assert set(said(home)) == {""} and "It is empty where we do not know" in (home / "FIELDS.md").read_text()
    records = yaml.safe_load((repo / "sources/a.yaml").read_text())
    records[0]["origin_of_values"] = {"verdict": "own", "said": "Read from the signs.", "url": "https://roads.test/signs", "read_on": "2026-12-22"}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))
    release.build(home.parent, "2026-12-b", repo, data, "x", previous=home / "index.csv")
    assert set(said(home.parent / "2026-12-b")) == {"Read from the signs. https://roads.test/signs"} and "2026-12-b" in (home.parent / "2026-12-b/index.csv").read_text()


def test_shapes_outside_their_country(con, tmp_path):
    from rst import borders
    con.execute(f"""copy (select * from (values ('AA', 'country', null, true, ST_MakeEnvelope(0, 0, 10, 10)), ('AA', 'region', 'AA-1', true, ST_MakeEnvelope(0, 0, 5, 10)), ('AA', 'country', null, true, ST_MakeEnvelope(20, 0, 20.005, 0.005)),
        ('AA', 'country', null, false, ST_MakeEnvelope(30, 0, 40, 10)), ('AX', 'country', null, true, ST_MakeEnvelope(50, 0, 51, 1))) t(country, subtype, region, is_land, geometry)) to '{tmp_path}/areas.parquet' (format parquet)""")
    borders.make(con, tmp_path / "areas.parquet", tmp_path / "b/borders.parquet")
    def lost(country, state, x, known=()):
        con.execute(f"copy (select ST_Point({x}, 0.001) as geometry) to '{tmp_path}/t.parquet' (format parquet)")
        return release.outside(con, {"t": {"country": country, "state": state, "source": "s"}}, {"t": tmp_path / "t.parquet"}, tmp_path / "b/borders.parquet", known)
    assert not lost("aa", "countrywide", 1) and not lost("aa", "countrywide", 20) and not lost("aa", "1", 5.1) and not lost("fi", "01", 50.5)  # a small island, the margin, a place with a code of its own
    assert lost("aa", "1", 7) == ["t: 1 of 1 rows outside AA-1, such as [7.0, 0.0]"] and lost("aa", "countrywide", 35)  # the sea is no land
    assert not lost("aa", "1", 7, [{"source": "s", "area": "AA-1", "at_most": 1}])


def test_a_batch_needs_a_reason_for_what_it_leaves_out(tmp_path):
    (tmp_path / "batch.csv").write_text("source,take,reason\naa,no,\n")
    with pytest.raises(SystemExit, match="aa"):
        release.chosen(tmp_path / "batch.csv")


def test_the_columns_behind_an_extra_field():
    assert release.taken_from('"Local Government Area"') == ("Local Government Area",) and release.taken_from("lgas") == ("lgas",)
    assert release.taken_from("nullif(trim(p->>'Lane_Width'), '')") == ("Lane_Width",) and release.taken_from("case when trim(DIVIDED) = 'Y' then 'yes' end") == ("DIVIDED",) and release.taken_from('"HV %"::double / nullif(r.total, 0)') == ("HV %", "total")


def test_every_column_is_explained_in_plain_words():
    text = (REPO / "rst/release_fields.md").read_text()
    con = convert.connect()
    typed = lambda d: ", ".join(f"null::{t} as {c}" for c, t in d.items())
    base = {**convert.COMMON, "flags": "varchar[]", "extra": "json", "licence": "varchar", "retrieved_on": "date", "geometry": "geometry"}
    own = {"speed_limits": {**convert.TABLES["speed_limits"], "applies_when": "varchar"}, "traffic": convert.TABLES["traffic"], "road_attributes": attributes.columns()}
    columns = {c for more in own.values() for c, *_ in con.execute("describe " + overture_form.select(con, f"(select {typed(base | more)})", "xx")).fetchall()}
    beside = {f"{attributes.base(a)}_{x}" for a in attributes.ATTRIBUTES for x in ("original", "unit")} | {overture_form.RENAMED.get(f"{a}_original") for a in attributes.ATTRIBUTES}  # `<name>_original` and `<name>_unit`
    assert len(columns) > 60 and {c for c in {*columns, *release.FACTS} - beside if f"`{c}`" not in text} == set()


def test_american_spelling_stops_at_names_and_quotations():
    say = provenance.american
    assert say("Link the licence; 5 metres. Licence: see the catalogue") == "Link the license; 5 meters. License: see the catalog"
    assert say('MODELLED, "each licence", `licence`, https://a.org/licence') == 'MODELED, "each licence", `licence`, https://a.org/licence'
    for name in ("Open Government Licence – Ontario", "GeoNB Open Data Licence", "Licence Ouverte 2.0", "City Open Data Licence"):
        assert say(f"under the {name} here") == f"under the {name} here"


def test_the_id_of_a_source_that_is_gone_is_not_our_spelling():
    """The README lists such ids in backticks (see test_the_next_edition_holds_only_what_changed), where the check does not look."""
    found = lambda text: re.findall(release.BRITISH, re.sub(provenance.NOT_OURS, "", text).replace("_", " "))
    assert found("no longer here: ca_bc_surrey_road_centrelines.") == ["centrelines"] and found("no longer here: `ca_bc_surrey_road_centrelines`.") == []


def test_the_other_side_of_a_divided_road_is_in_no_sum(con, tmp_path):  # noqa: F811
    (rule,) = [k for k in release.known_of(REPO, "other_side") if k["source"] == "us_ky_kytc_all_roads"]
    path = tmp_path / "a.parquet"
    con.execute(f"""copy (select 55 speed_limit, null::varchar road_type, 1000 length_m, 'posted' basis, []::varchar[] flags, x::json extra from (values ('{{"cardinality":"cardinal","operation":"one side of divided highway"}}'),
        ('{{"cardinality":"non-cardinal","operation":"one side of divided highway"}}'), ('{{"cardinality":"non-cardinal","operation":"one-way"}}'), (null)) t(x)) to '{path}'""")
    f = release.facts(con, path, "speed_limits", True, aside=rule["rows"])
    assert (f["km"], f["km_left_out"], f["basis_sound"]["posted"]["km"]) == (4, 1, 3)


def test_a_value_that_the_release_empties_is_not_counted(con, tmp_path):  # noqa: F811
    """HPMS 2025 gives the other side of a divided road the lanes of both: 17,255 rows had nothing else, and the index counted them and 9,905 km that the files do not have."""
    path, new = tmp_path / "a.parquet", tmp_path / "new.parquet"
    side = {"road_type": "'non_inventory_direction'", "lanes": "4", "lanes_original": "'4'", "length_m": "500"}
    made_table(con, path, "road_attributes", [side | {"flags": "['lanes_doubtful']"}, side | {"flags": f"['{overture_form.TOTAL}']", "surface": "'asphalt'"}, side | {"flags": f"['{overture_form.TOTAL}']"}, side | {"road_type": "'two_way'"},
        {"road_type": "'one_way'", "direction": "'forward'", "lanes_forward": "2", "lanes_forward_original": "'2'", "length_m": "500"}])
    overture_form.write(con, overture_form.select(con, f"read_parquet('{path}')"), new, {})
    has = f"coalesce({', '.join(f'{overture_form.RENAMED.get(a, a)}::varchar' for a in release.attributes.ATTRIBUTES)}) is not null"
    in_file = con.execute(f"select count(*), sum(length_m) / 1000 from read_parquet('{new}') where {has}").fetchone()
    f = release.facts(con, path, "road_attributes", True)
    assert (f["rows"], f["rows_with_value"], f["km"]) == (5, *in_file) == (5, 3, 1.5) and f["attributes"]["lane_count"]["rows"] == 2
    src = release.rows_of(path)
    assert con.execute(f"select count({release.value_in(con, src, 'road_attributes', as_converted=True)}) from {src}").fetchone() == (5,)  # what the keys are numbered by


def test_both_carriageways_in_one_table_are_one_road(con, tmp_path):  # noqa: F811
    path = tmp_path / "a.parquet"; half = release.road_per_line(REPO, "pt_ip_rede_rodoviaria")
    con.execute(f"""copy (select 'a' source_id, row_number() over ()::varchar source_record_id, 'paved' surface, 'two_way' road_type, ST_Length_Spheroid(geometry) length_m, null::double length_source_m, []::varchar[] flags, x::json extra, geometry from (select x, ST_GeomFromText('LINESTRING (5 ' || i || ', 5 ' || i + 0.00898315 || ')') geometry from (values (1, '{{"divided":true}}'), (2, '{{"divided":false}}'), (3, null)) t(i, x))) to '{path}'""")
    f = release.facts(con, path, "road_attributes", True, twice=half); (paved,) = f["attributes"].values()
    assert (f["km"], paved["km"], paved["km_one_side"], paved["km_not_suspected"], f["km_once"]) == (3, 3, 2.5, 2.5, 2.5)
    assert release.road_of(con, release.rows_of(path, "true"), True, half) == pytest.approx(2.5, abs=0.02) and release.road_per_line(REPO, "fr_ign_bdtopo_attributes") == "1"


def test_a_volume_on_both_carriageways_counts_once(con, tmp_path):  # noqa: F811
    path = tmp_path / "a.parquet"; twice = release.road_per_line(REPO, "es_vc_aforos")
    con.execute(f"""copy (select row_number() over ()::varchar source_record_id, 900.0 aadt, 'counted' basis, ST_Length_Spheroid(geometry) length_m, ST_Length_Spheroid(geometry) * part length_source_m, geometry
        from (select part, ST_GeomFromText('LINESTRING (5 ' || y || ', 5.0126 ' || y || ')') geometry from (values (45.0, 0.5), (45.1, 1.0), (45.2, null)) t(y, part))) to '{path}'""")
    line = con.execute(f"select avg(length_m) / 1000 from '{path}'").fetchone()[0]
    assert release.volume_km(con, release.rows_of(path, "true"), twice) == pytest.approx(2.5 * line, abs=0.02)


@pytest.mark.parametrize("name", ["surface:1:{n}", "{n}:surface:80-241", "{n}"])
def test_a_row_for_each_attribute_is_one_road(con, tmp_path, name):  # noqa: F811
    """Slovakia has a row with lanes, one with the surface and one with widths on every stretch, cut at other places, and its record ids say so in the middle: km_once was three times the network."""
    path = tmp_path / "a.parquet"
    values = lambda k: ", ".join(f"{v if k == kind else 'null'}::{t} as {a}" for kind, a, v, t in (("lanes", "lanes", 2, "smallint"), ("surface", "surface", "'asphalt'", "varchar"), ("widths", "paved_width_m", 7, "double")))
    cuts = {"lanes": [0, 100], "surface": [0, 37, 100], "widths": [0, 50, 100]}  # hundredths of one line of 0.1 degrees with a vertex every 0.004: its middles lie at the ends of no piece
    pieces = [(k, a, b) for k, at in cuts.items() for a, b in zip(at, at[1:])]
    whole = "ST_GeomFromText('LINESTRING(" + ", ".join(f"{5 + (i % 2) / 500} {52 + i / 250}" for i in range(26)) + ")')"
    con.execute(f"copy ({' union all '.join(f'''select 'a' source_id, '{name.format(n=n)}' source_record_id, 'two_way' road_type, {values(k)}, ST_LineSubstring({whole}, {a / 100}, {b / 100}) geometry, ST_Length_Spheroid(geometry) length_m, null::double length_source_m, null::varchar lanes_original, null::varchar surface_original, null::varchar paved_width_original, null::smallint lanes_forward, null::smallint lanes_backward, null::varchar direction,
        {"['surface_suspected_default']" if (k, a) == ('surface', 0) else '[]'}::varchar[] flags, null::json extra''' for n, (k, a, b) in enumerate(pieces))}) to '{path}'")
    f, length = release.facts(con, path, "road_attributes", True), con.execute(f"select ST_Length_Spheroid({whole}) / 1000").fetchone()[0]
    assert f["km"] == pytest.approx(3 * length, abs=0.1) and f["km_once"] == pytest.approx(length, abs=0.1) == pytest.approx(release.road_of(con, release.rows_of(path), True), abs=0.1)
    assert {a: round(v["km_one_side"] / f["km_once"], 2) for a, v in f["attributes"].items()} == {"lane_count": 1, "surface": 1, "paved_width_m": 1} and f["attributes"]["surface"]["km_not_suspected"] == pytest.approx(0.63 * length, abs=0.1)
    s = release.attributes.stats(con, path, ["lanes", "surface", "paved_width_m"], "length_m", each_once=True)  # stats.json, which the website reads
    assert s["ok_km"] == pytest.approx(3 * length) and s["ok_km_once"] == pytest.approx(length, abs=0.1) and s["attributes"]["surface"]["ok_km_not_suspect"] == pytest.approx(0.63 * length, abs=0.1)


def test_sums_that_cannot_be_right():
    """Slovakia's figures of 2026-12-24 passed 40 checks."""
    row = lambda source, once, **parts: {"theme": "road_attributes", "id": source, "path": source, "km_once": once, "attributes": json.dumps({n: {"km_one_side": m} for n, m in parts.items()})}
    slovakia = row("sk", "59199.6", lane_count=19758.1, surface=19722.0)
    assert [len(x) for x in release.odd_sums([slovakia], {})] == [1, 0, 0] and "3.00 times" in release.odd_sums([slovakia], {})[0][0]
    assert [len(x) for x in release.odd_sums([slovakia], {"apart": [{"source": "sk", "times": 1.6}]})] == [1, 0, 0]  # a reason holds up to its number
    assert release.odd_sums([row("a", "150", lane_count=100, surface=50), row("b", "10"), row("c", "119.9", surface=100.0), row("d", "")], {"apart": [{"source": "a", "times": 1.6}, {"source": "b", "times": 1}]}) == ([], [], [])
    assert [len(x) for x in release.odd_sums([row("b", "10")], {})] == [1, 0, 0]
    assert [len(x) for x in release.odd_sums([row("e", "8017.5", surface=8198.4, lane_count=8017.6)], {})] == [0, 1, 0]
    thin = [row("f", "10000", surface=10000, median=9.9, shoulder=0, lane_count=10)]
    assert [len(x) for x in release.odd_sums(thin, {})] == [0, 0, 2] and [len(x) for x in release.odd_sums(thin, {"thin": [{"source": "f", "columns": ["median"]}]})] == [0, 0, 1] and release.odd_sums(thin, {"thin": [{"source": "f"}]}) == ([], [], [])


def test_the_check_stops_at_odd_sums(released, monkeypatch):
    monkeypatch.setattr(release, "odd_sums", lambda index, known: (["wide"], ["above"], ["below"]) if len(index) == 2 else None)
    assert [f for _, _, f in release.check(released[0]) if f and f[0] in ("wide", "above", "below")] == [["wide"], ["above"], ["below"]]


def test_every_word_about_a_sum_names_a_source():
    for kind in ("apart", "thin"):
        for k in release.known_of(REPO, kind):
            assert (REPO / f"pipelines/{k['source']}.yaml").exists() and k["reason"] and (kind == "thin" or k["times"] >= 1)


def test_a_sentence_about_other_sets_stays_home():
    assert release.notes("Lanes of all roads. All per state in handback/a.csv. New.") == "Lanes of all roads. New."
    assert release.notes("Counted. Other sets, not probed: Madrid. Next to the licence.") == "Counted. Next to the license." and release.notes(None) is None


@pytest.mark.parametrize("source", sorted({r["source"] for batch in ("first", "second") for r in csv.DictReader((REPO / f"rst/release_{batch}_batch.csv").open()) if r["take"] == "yes"}))
def test_the_field_behind_a_value_is_the_publishers(source):
    """A name that our own SQL makes needs an entry in rst/source_fields.yaml."""
    cfg = provenance.config(REPO / f"pipelines/{source}.yaml")
    fields, sql = release.source_fields(cfg, REPO), f"{cfg.get('read')} {cfg.get('from_members')} {cfg.get('properties')}"
    for theme, t in cfg["tables"].items():
        if theme == "road_attributes":
            assert all(fields[theme][a]["from"] for a in t["attributes"])
            continue
        names = fields[theme][release.THEMES[theme]]["from"]
        assert names
        if names == list(release.taken_from(t["value"])):
            assert not [n for n in names if re.search(rf"(?i:\bas|[)\]])\s+{re.escape(n)}\b|'{re.escape(n)}': \w+", sql)], names


@pytest.fixture
def three(released, tmp_path):
    """Three open sources in the first edition of a release: aa, bb and cc."""
    home, data = released
    repo = tmp_path / "repo"
    record = yaml.safe_load((repo / "sources/a.yaml").read_text())[0]
    def source(i, note=""):
        cfg, r, raw, out = CFG | {"id": i}, record | {"id": i, "quality_notes": note}, data / "raw" / i, data / "out" / i
        (repo / f"pipelines/{i}.yaml").write_text(yaml.safe_dump(cfg))
        convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, r, repo, raw, a))
        provenance.describe(cfg, r, [r], repo, raw, out)
        records = {x["id"]: x for x in yaml.safe_load((repo / "sources/a.yaml").read_text())} | {i: r}
        (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
    for i in ("aa", "bb", "cc"):
        source(i)
    shutil.rmtree(home.parent)
    release.build(home.parent, "2026-12", repo, data, report="https://roads.test/report")
    return home.parent, repo, data, source


ALIKE = {"spdx": "CC-BY-SA-4.0", "name": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/", "redistribute": "share_alike", "share_alike": "yes"}


def with_license(repo, i, **lic):
    records = yaml.safe_load((repo / "sources/a.yaml").read_text())
    next(r for r in records if r["id"] == i)["license"] |= lic
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(records))


def test_a_share_alike_source_goes_into_no_edition(three):
    """Not by the plan, not without a list, and a list that takes it stops the build. ODbL is no exception, nor a license that the catalog forgot to mark."""
    rel, repo, data, _ = three
    (repo / "batch.csv").write_text("source,take,reason\naa,yes,\nbb,yes,\ncc,yes,\n")
    for lic in (ALIKE, ALIKE | {"spdx": "ODbL-1.0", "name": "ODbL"}, {"spdx": "CC-BY-SA-3.0", "name": "CC BY-SA 3.0", "redistribute": "yes", "share_alike": "no"}):
        with_license(repo, "bb", **lic)
        row = next(r for r in release.plan(repo, data, repo / "batch.csv") if r["source"] == "bb")
        assert (row["take"], row["left_out_by"], row["group"]) == ("no", "catalog", "") and f"share-alike licence ({lic['name']}): such data is not republished" in row["reason"]
        with pytest.raises(SystemExit, match="bb is on the list, but its license is share-alike"):
            release.build(rel, "2027-01", repo, data, only=release.chosen(repo / "batch.csv"))
        assert not (rel / "2027-01").exists()
    release.build(rel, "2027-01", repo, data)
    assert {r["id"] for r in release.read_index(rel / "2027-01/index.csv")} == {"aa", "cc"} and not (rel / "2027-01/share-alike").exists()
    assert "share-alike licence" in next(r["reasons"] for r in csv.DictReader((rel / "2027-01.not_released.csv").open()) if r["source"] == "bb")


def test_the_edition_after_one_with_share_alike_data(three):
    """The older edition stays as it is and can still be read. The next one says which sources left and why, and asks nobody to delete anything."""
    rel, repo, data, _ = three
    home, old = rel / "2026-12", "2026-12/share-alike/europe/xx/countrywide/bb/speed_limits.parquet"
    rows = list(public_names.read(home / "index.csv"))
    bb = next(r for r in rows if r["id"] == "bb")
    (home / "share-alike/europe/xx/countrywide").mkdir(parents=True)
    (rel / bb["path"]).parent.rename((rel / old).parent)
    bb |= {"group": "share-alike", "path": old, "url": f"https://data.roads.test/{old}", "license": ALIKE["spdx"], "license_name": ALIKE["name"], "license_url": ALIKE["url"], "share_alike": "true"}
    (home / "index.csv").write_text(release.as_csv(rows, tuple(rows[0])))
    assert "share-alike data only in its own tree" not in failed(home)
    with_license(repo, "bb", **ALIKE)
    with_known(repo)
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=home / "index.csv")
    new = rel / "2027-01"
    assert {r["id"]: (r["edition"], r["last_changed_in"]) for r in release.read_index(new / "index.csv")} == {"aa": ("2027-01", "2026-12"), "cc": ("2027-01", "2026-12")} and (rel / old).exists()
    (gone,) = [r for r in public_names.read(new / "changes.csv") if r["change"] == "gone"]
    assert gone["id"] == "bb" and gone["reason"] == release.GONE_ALIKE and "older releases still have" in gone["reason"]
    notes, readme = ((new / n).read_text() for n in ("RELEASE-NOTES.md", "README.md"))
    said = notes.split("## No share-alike data any more\n", 1)[1].split("\n## ", 1)[0]
    assert "- `bb`: Roads Office, Exland, speed limits, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)" in said and "older releases still have" in said and "can come back" in said
    assert notes.count("`bb`") == 1 and "delete your copies" not in notes and "No longer here" not in notes
    assert "share_alike" not in readme and "  share-alike/" not in readme and failed(new) == {}


def test_what_an_edition_after_the_last_one_with_them_may_not_have():
    assert max(["2026-12-24", release.LAST_ALIKE]) == release.LAST_ALIKE == "2026-12-25.0" < "2026-12-25.1" < "2026-12-26.0"
    assert [release.is_alike({"license": a, "license_name": "", "group": g}) for a, g in (("CC-BY-4.0", "open"), ("CC-BY-SA-2.0", "open"), ("ODbL-1.0", "open"), ("CC-BY-4.0", "share-alike"))] == [False, True, True, True]


def test_the_next_edition_is_complete_and_says_what_changed(three):
    """Two sources change, one in its values and one in its papers, one does not and is taken over byte for byte, and one disappears."""
    rel, repo, data, source = three
    shutil.copytree(data / "raw/aa", data / "raw/dd"), shutil.copytree(data / "out/aa", data / "out/dd"), source("dd")
    shutil.rmtree(rel)
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    before = {p: p.read_bytes() for p in rel.rglob("*") if p.is_file() and "latest" not in p.parts}
    raw = data / "raw/aa/XX/a.csv"
    text = raw.read_text()
    assert ",50," in text
    raw.write_text(text.replace(",50,", ",60,", 1))
    state = json.loads((data / "raw/aa/XX/state.json").read_text())
    state["files"]["a.csv"] |= {"bytes": raw.stat().st_size, "sha256": provenance.sha256(raw)}
    (data / "raw/aa/XX/state.json").write_text(json.dumps(state))
    source("aa"), source("bb", "Kerbs are missing."), source("cc")  # cc is converted again and comes out the same
    (repo / "pipelines/dd.yaml").unlink()
    with pytest.raises(SystemExit, match="come after it"):
        release.build(rel, "2026-11-30.0", repo, data, previous=rel / "2026-12/index.csv")
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=rel / "2026-12/index.csv")
    index = {r["id"]: r for r in public_names.read(rel / "latest/index.csv")}
    assert {i: (r["edition"], r["last_changed_in"]) for i, r in index.items()} == {"aa": ("2027-01", "2027-01"), "bb": ("2027-01", "2027-01"), "cc": ("2027-01", "2026-12")}
    assert index["cc"]["url"] == "https://data.roads.test/2027-01/open/europe/xx/countrywide/cc/speed_limits.parquet"
    old, new = (rel / e / "open/europe/xx/countrywide/cc" for e in ("2026-12", "2027-01"))
    assert {p.name for p in new.iterdir()} == {p.name for p in old.iterdir()} >= {"speed_limits.parquet", "LICENSE.txt", "metadata.json"} and all(p.samefile(old / p.name) for p in new.iterdir())  # hard links: written once
    assert index["cc"]["sha256"] == provenance.sha256(new / "speed_limits.parquet") == next(r["sha256"] for r in release.read_index(rel / "2026-12/index.csv") if r["id"] == "cc")
    commits = {r["path"].split("/")[5]: r for r in csv.DictReader((rel / "2027-01.commits.csv").open())}
    assert set(commits) == {"aa", "bb", "cc"} and all(len(r["raw_files_sha256"]) == len(r["raw_sha256"]) == 64 and r["converter_commit"] for r in commits.values())
    assert {r["id"]: r["last_changed_in"] for r in public_names.read(rel / "2027-01/SOURCES.csv")} == {"aa": "2027-01", "bb": "2027-01", "cc": "2026-12"}
    assert {p.parent.name for p in (rel / "2027-01").rglob("*.parquet")} == {"aa", "bb", "cc", "2027-01"}
    assert {(r["id"], r["change"]) for r in public_names.read(rel / "2027-01/changes.csv")} == {("aa", "changed"), ("bb", "changed"), ("cc", "unchanged"), ("dd", "gone")}
    assert "- `dd`, speed limits, Exland: NO REASON" in (rel / "2027-01/RELEASE-NOTES.md").read_text()
    assert all(p.read_bytes() == b for p, b in before.items())  # the first edition is as it was
    assert "Of 3 tables 0 are new, 2 changed and 1 did not." in (rel / "2027-01/RELEASE-NOTES.md").read_text()
    bad = failed(rel / "2027-01")
    assert set(bad) == {"nothing is gone without a reason", "no odd jump against the edition before", "the papers are finished"} and bad["no odd jump against the edition before"][0].startswith("dd XX speed_limits, gone: 2 rows")
    accepted = with_known(repo, edition_jumps=[{"edition": "2027-01", "source": "dd", "area": "XX", "theme": "speed_limits", "signs": ["gone"], "reason": "the publisher closed it"}])
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=rel / "2026-12/index.csv")
    assert next(r["reason"] for r in public_names.read(rel / "2027-01/changes.csv") if r["id"] == "dd") == "the publisher closed it"
    assert not [n for n, _, f in release.check(rel / "2027-01", known=accepted) if f and "their country" not in n]
    with pytest.raises(SystemExit, match="is already of 2027-01"):
        release.build(rel, "2027-01", repo, data, previous=rel / "2027-01/index.csv")
    paper = new / "LICENSE.txt"
    text = paper.read_text()
    paper.unlink(), paper.write_text(text + "x")  # not the file of before any more, and not that one either
    assert [f for n, _, f in release.check(rel / "2027-01", known=accepted) if n.startswith("a table that did not change")] == [["2027-01/open/europe/xx/countrywide/cc/speed_limits.parquet: its papers are not those of the edition before"]]


def test_an_unchanged_table_must_lie_on_this_disk(three):
    rel, repo, data, _ = three
    (rel / "2026-12/open/europe/xx/countrywide/cc/speed_limits.parquet").rename(rel / "away")
    with pytest.raises(SystemExit, match="cc/speed_limits.parquet: did not change, .* Bring the folder"):
        release.build(rel, "2027-01", repo, data, previous=rel / "2026-12/index.csv")


def test_after_an_edition_that_lacks_unchanged_tables(three):
    """2026-12-25.0 is such a one: its index names tables in an older folder, has no column last_changed_in, and `edition` says in which one a table last changed."""
    rel, repo, data, _ = three
    part, path = rel / "2026-12-25.0", "2026-12/open/europe/xx/countrywide/bb/speed_limits.parquet"
    shutil.copytree(rel / "2026-12", part), shutil.rmtree(part / path.split("/", 1)[1].rsplit("/", 1)[0])
    rows = [{k: v if r["id"] == "bb" else v.replace("2026-12/", "2026-12-25.0/") if k in ("path", "url") else "2026-12-25.0" if k == "edition" else v for k, v in r.items() if k != "last_changed_in"} for r in public_names.read(rel / "2026-12/index.csv")]
    (part / "index.csv").write_text(release.as_csv(rows, tuple(rows[0])))
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=part / "index.csv")
    assert {r["id"]: (r["path"].partition("/")[0], r["edition"], r["last_changed_in"]) for r in release.read_index(rel / "2027-01/index.csv")} == {
        "aa": ("2027-01", "2027-01", "2026-12-25.0"), "bb": ("2027-01", "2027-01", "2026-12"), "cc": ("2027-01", "2027-01", "2026-12-25.0")}
    assert (rel / path).samefile(rel / path.replace("2026-12/", "2027-01/")) and failed(rel / "2027-01") == {} and "## Every release has all its tables" in (rel / "2027-01/RELEASE-NOTES.md").read_text()


def test_where_the_disk_has_no_hard_links_files_are_copied(three, monkeypatch):
    rel, repo, data, _ = three
    def no(*a):
        raise OSError("not supported")
    monkeypatch.setattr(release.os, "link", no)
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=rel / "2026-12/index.csv")
    old, new = (rel / e / "open/europe/xx/countrywide/cc/speed_limits.parquet" for e in ("2026-12", "2027-01"))
    assert new.read_bytes() == old.read_bytes() and not new.samefile(old) and failed(rel / "2027-01") == {}


def test_reasons_for_readers():
    """Each source once, one that we know, and no word of a working note."""
    known, said = provenance.catalogue(REPO), release.papers_of(REPO)["left_out"]
    named = [s for k in said for s in k["sources"]]
    assert len(named) == len(set(named)) and not [s for s in named if s not in known and not (REPO / f"pipelines/{s}.yaml").exists()]
    assert not [k["reason"] for k in said if re.search(release.WORKING + r"|brad|robots|on hold|public bucket|coordinator|config", k["reason"], re.I)]


def test_a_table_that_is_gone_has_a_reason(three):
    """A rule says why, or the list of the batch; a source that a list does not name has none."""
    rel, repo, data, _ = three
    why = lambda edition, only=None: (release.build(rel, edition, repo, data, only=only, previous=rel / "2026-12/index.csv"), {r["id"]: r["reason"] for r in public_names.read(rel / edition / "changes.csv") if r["change"] == "gone"})[1]
    (repo / "rst/release_papers.yaml").write_text(yaml.safe_dump({"left_out": [{"reason": "the publisher asked us to", "sources": ["bb", "aa"]}]}))
    assert why("2027-01", {"aa": None, "bb": "on hold: Ann decides", "cc": "a note among ourselves"}) == {"bb": "the publisher asked us to", "cc": ""}
    assert failed(rel / "2027-01")["nothing is gone without a reason"] == ["2026-12/open/europe/xx/countrywide/cc/speed_limits.parquet"]
    known = with_known(repo, leave_out=[{"source": "bb", "area": "XX", "theme": "speed_limits", "name": "limits", "reason": "copied from somebody else"}], regions=[{"source": "cc", "area": "XX", "region": "XX-01"}])
    assert why("2027-02") == {"bb": "copied from somebody else", "cc": "the same table now stands under europe/xx/01"}
    text = (rel / "2027-02/RELEASE-NOTES.md").read_text()
    assert "- `bb`, speed limits, Exland: copied from somebody else" in text and "Their files stay in the older releases as long as these are online" in text and "## Every release has all its tables" in text
    assert {n for n, _, f in release.check(rel / "2027-02", known=known) if f and "country" not in n} == set()
    index = {r["id"]: r for r in public_names.read(rel / "2027-02/index.csv")}
    assert (index["cc"]["state"], index["cc"]["state_name"]) == ("01", "First") and not list((rel / "2027-02").rglob("bb"))
    known["leave_out"].append({"source": "aa", "area": "XX", "theme": "speed_limits", "reason": "x"})
    assert [n for n, _, f in release.check(rel / "2027-02", known=known) if f and "country" not in n] == ["no table that release_known.yaml leaves out"]


def test_a_large_table_goes_out_in_parts(three, con):  # noqa: F811
    rel, repo, data, _ = three
    whole = data / "out/aa/speed_limits/XX.parquet"
    ids = sorted(i for i, in con.execute(f"select source_record_id from read_parquet('{whole}')").fetchall())
    rule = {"source": "aa", "area": "XX", "by": f"if(source_record_id = '{ids[0]}', '01', '02')", "note": "In two parts."}
    (repo / "rst/release_known.yaml").write_text(yaml.safe_dump({"split": [rule]}))
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    parts = [r for r in public_names.read(rel / "2026-12/index.csv") if r["id"] == "aa"]
    assert [r["path"].split("/")[4] for r in parts] == ["01", "02"] and sum(int(r["rows"]) for r in parts) == len(ids) and all(float(r["km_once"]) > 0 for r in parts)
    assert con.execute(f"select list(distinct region order by region) from read_parquet('{rel}/2026-12/open/europe/xx/0*/aa/*.parquet')").fetchone()[0] == ["XX-01", "XX-02"]
    assert failed(rel / "2026-12") == {}
    (repo / "rst/release_known.yaml").write_text(yaml.safe_dump({"split": [rule | {"by": f"if(source_record_id = '{ids[0]}', '01', null)"}]}))
    with pytest.raises(SystemExit, match="belong to no state"):
        release.build(rel, "2026-12", repo, data)


def test_the_day_is_the_one_of_the_website():
    assert release.day("2026-12-22T05:59:59Z") == "2026-12-21" and release.day("2026-12-22T06:00:00Z") == "2026-12-22" and release.day("2026-07-01T05:00:00Z") == "2026-07-01"


def test_a_table_can_be_left_out_of_a_source(three):
    rel, repo, data, _ = three
    (repo / "rst/release_known.yaml").write_text(yaml.safe_dump({"leave_out": [{"source": "aa", "area": "XX", "theme": "speed_limits", "name": "limits of Exland", "reason": "wrong at the publisher"}]}))
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    assert {r["id"] for r in public_names.read(rel / "2026-12/index.csv")} == {"bb", "cc"}
    assert "`aa`: no limits of Exland: wrong at the publisher" in (rel / "2026-12/FIELDS.md").read_text() and "XX speed_limits: wrong at the publisher" in (rel / "2026-12.not_released.csv").read_text()
    assert failed(rel / "2026-12") == {}
    for k in release.known_of(REPO, "leave_out"):
        cfg = provenance.config(REPO / f"pipelines/{k['source']}.yaml")
        assert k["area"] in cfg["areas"] and k["theme"] in cfg["tables"] and k["name"] and k["reason"]


def test_the_hpms_section_names_every_state_that_is_left_out():
    text, names = (REPO / "rst/release_readme_hpms.md").read_text(), release.state_names(REPO)
    assert all(names[k["area"]] in text for k in release.known_of(REPO, "leave_out") if k["source"].startswith("us_fhwa_hpms_2025"))


def test_road_attributes_can_be_left_out():
    """leave_out has the name of a table as the config has it, and the source that the config is."""
    out = {(k["source"], k["area"], k["theme"]) for k in release.known_of(REPO, "leave_out") if not k.get("rows")}
    pr = {(cfg["id"], a, t) for cfg, _, _ in release.configs(REPO, provenance.catalogue(REPO)) for a in cfg["areas"] if a == "US-PR" for t in cfg["tables"]}
    assert pr and pr <= out  # nothing of Puerto Rico goes out


def with_known(repo, **lists):
    (repo / "rst/release_known.yaml").write_text(yaml.safe_dump(lists))
    return lists


def test_some_rows_can_be_left_out(three, con):  # noqa: F811
    rel, repo, data, _ = three
    whole = data / "out/aa/speed_limits/XX.parquet"
    ids = sorted(i for i, in con.execute(f"select source_record_id from read_parquet('{whole}')").fetchall())
    before = provenance.sha256(whole)
    rule = {"source": "aa", "area": "XX", "theme": "speed_limits", "name": "limits of the first road", "reason": "nobody knows where they come from", "rows": f"source_record_id = '{ids[0]}' or road_type = 'x'"}
    known = with_known(repo, leave_out=[rule])
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    row = next(r for r in public_names.read(rel / "2026-12/index.csv") if r["id"] == "aa")
    part = rel / row["path"]
    assert [i for i, in con.execute(f"select sources[1].record_id from read_parquet('{part}')").fetchall()] == ids[1:] and int(row["rows"]) == len(ids) - 1  # an empty road_type does not take the others away
    said = "no limits of the first road: nobody knows where they come from (1 rows, "
    for text in (json.loads((part.parent / "metadata.json").read_text())["part_of_the_source"]["speed_limits"], provenance.read_metadata(con, part)["part_of_the_source"],
                 (rel / "2026-12/FIELDS.md").read_text(), (rel / "2026-12.not_released.csv").read_text()):
        assert said in text
    assert provenance.sha256(whole) == before and release.check(rel / "2026-12", known=known) and failed(rel / "2026-12") == {}
    with_known(repo, leave_out=[rule | {"rows": "speed_limit = 999"}])
    with pytest.raises(SystemExit, match="fit no row"):
        release.build(rel, "2026-12", repo, data)


def test_the_lines_of_new_south_wales_that_may_be_openstreetmaps_stay_home(con, tmp_path):  # noqa: F811
    """Six rows by number and length, as the file that is in use has them: another line that has one of the numbers in a newer file stays, and if none fits, the build stops."""
    (rule,) = [k for k in release.known_of(REPO, "leave_out") if k["source"] == "au_nsw_speed_zones"]
    six = [p.split() for p in re.findall(r"'(\d+ \d+)'", rule["rows"])]
    assert sorted(int(m) for _, m in six) == [302, 311, 679, 742, 957, 2451]  # the lengths of the six lines; their numbers change with each file
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    con.execute(f"copy (select * from (values {', '.join(f"('{i}', {m}.2)" for i, m in six)}, ('0', 957.2), ('1', null)) t(source_record_id, length_m)) to '{old}'")
    con.execute(f"copy (select '{six[0][0]}' as source_record_id, 88.5 as length_m) to '{new}'")
    assert release.stay_home(con, old, rule["rows"], True) == " (6 rows, 5 km)"
    with pytest.raises(SystemExit, match="fit no row"):
        release.stay_home(con, new, rule["rows"], True)


def test_the_places_of_signs_are_explained_where_they_are(released):
    home, _ = released
    repo, there = home.parent.parent / "repo", {"fr_signalisation_vma"}
    row = {"id": "fr_signalisation_vma", "source": "fr_signalisation_vma", "theme": "speed_limits", "country": "fr", "country_name": "France", "change": "new", "path": "x", "schema_version": release.SCHEMA_VERSION, "edition": "2027-01"}
    before = [row | {"id": "aa", "source": "aa", "edition": "2026-12"}]
    assert "Only the rows with `B14`" in release.filled((REPO / "rst/release_readme.md").read_text(), there, dict.fromkeys(re.findall(r"\{\{(\w+)\}\}", (REPO / "rst/release_readme.md").read_text()), "x"))
    assert "only those with `B14`" in release.news([row], before, [], "2027-01", repo) and "B14" not in release.news(before, before, [], "2027-01", repo)
    assert "B14" not in release.news([row], [row | {"edition": "2026-12"}], [], "2027-01", repo)  # said once, when it is new


def test_the_notes_say_only_what_is_new_since_the_edition_before(released):
    repo = released[0].parent.parent / "repo"; row = {"id": "aa", "source": "aa", "theme": "traffic", "country": "fr", "country_name": "France", "change": "unchanged", "path": "x", "schema_version": release.SCHEMA_VERSION}
    says = {e: release.news([row | {"edition": "2027-01"}], [row | {"edition": e}], [], "2027-01", repo) for e in ("2026-12-24", "2026-12-25.0")}
    for section in ("## Km: some roads count no longer", "## No OpenStreetMap data"): assert section in says["2026-12-24"] and section not in says["2026-12-25.0"]
    assert all("## No warranty" in x and "{{" not in x for x in says.values())


def test_a_withdrawn_file_is_never_used_again(three):
    rel, repo, data, _ = three
    path = "2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet"
    old = {p: p.read_bytes() for p in (rel / "2026-12").rglob("*") if p.is_file()}
    known = with_known(repo, withdrawn=[{"path": path, "withdrawn_on": "2026-12-23", "reason": "bought values"}])
    release.build(rel, "2027-01", repo, data, report="https://roads.test/report", previous=rel / "2026-12/index.csv")
    index = {r["id"]: r for r in public_names.read(rel / "2027-01/index.csv")}
    assert {i: r["last_changed_in"] for i, r in index.items()} == {"aa": "2027-01", "bb": "2026-12", "cc": "2026-12"}  # nothing in it changed, and still it is written anew
    assert (rel / "2027-01/withdrawn.csv").read_text() == f"path,withdrawn_on,reason\n{path},2026-12-23,bought values\n" == (rel / "latest/withdrawn.csv").read_text()
    assert f"`{path}`: bought values" in (rel / "2027-01/RELEASE-NOTES.md").read_text() and "`withdrawn.csv` names them" in (rel / "2027-01/README.md").read_text() and old == {p: p.read_bytes() for p in old}
    look = lambda: {name: f for name, _, f in release.check(rel / "2027-01", known=known) if f and "their country" not in name}
    assert look() == {}
    known["withdrawn"].append({"path": index["bb"]["path"], "withdrawn_on": "2026-12-23", "reason": "x"})
    assert look() == {"no withdrawn file is in the index": [index["bb"]["path"]]}
    known["withdrawn"].pop()
    with_known(repo, **known)
    shutil.copytree(rel / "2027-01", rel.parent / "other/2027-01")
    release.build(rel.parent / "other", "2027-02", repo, data, previous=rel / "2027-01/index.csv")  # the edition after knows it from withdrawn.csv, also without the first one
    copies = {"withdrawn": [{"path": "2026-12/open/europe/xx/countrywide/bb/speed_limits.parquet", "withdrawn_on": "2027-02-02", "reason": "copied"}, *known["withdrawn"]]}
    with_known(repo, **copies)  # bb stands in two editions with the same bytes; a person names one of them
    release.build(rel, "2027-02-b", repo, data, "https://roads.test/report", previous=rel / "2027-01/index.csv")
    assert [r["path"].split("/open")[0] for r in csv.DictReader((rel / "2027-02-b/withdrawn.csv").open()) if "/bb/" in r["path"]] == ["2026-12", "2027-01"]
    assert {r["id"]: r["last_changed_in"] for r in release.read_index(rel / "2027-02-b/index.csv")} == {"aa": "2027-01", "bb": "2027-02-b", "cc": "2026-12"}
    assert {name: f for name, _, f in release.check(rel / "2027-02-b", known=copies) if f and "their country" not in name} == {}
    with_known(repo, withdrawn=[{"path": path.replace("aa", "ab"), "withdrawn_on": "2026-12-23", "reason": "x"}])
    with pytest.raises(SystemExit, match="in no index"):
        release.build(rel, "2027-03", repo, data, previous=rel / "2027-01/index.csv")


def test_a_withdrawal_has_the_day_of_its_first_edition(three):
    rel, repo, data, _ = three
    path = "2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet"
    with_known(repo, withdrawn=[{"path": path, "reason": "x"}])
    day = lambda edition: next(csv.DictReader((rel / edition / "withdrawn.csv").open()))["withdrawn_on"]
    release.build(rel, "2027-01-15-try", repo, data, previous=rel / "2026-12/index.csv"), release.build(rel, "2027-01-20.0", repo, data, previous=rel / "2026-12/index.csv")
    assert (day("2027-01-15-try"), day("2027-01-20.0"), day("latest")) == ("2027-01-15", "2027-01-20", "2027-01-20")  # a trial leaves no trace
    release.build(rel, "2027-02-01.0", repo, data, previous=rel / "2027-01-20.0/index.csv")
    assert day("2027-02-01.0") == "2027-01-20"
    with pytest.raises(SystemExit, match="name the edition by its day"):
        release.build(rel, "2027-03", repo, data, previous=rel / "2026-12/index.csv")
    assert "Tell us: https://github.com/brad-richardson/road-commons/issues. " in (rel / "2027-02-01.0/README.md").read_text()  # the address for reports, without --report


def test_the_list_of_withdrawn_files_is_well_formed(tmp_path):
    listed = release.withdrawn(REPO, tmp_path, "2026-12-29")  # as the file is read: `on` alone would be read as true
    assert listed and all(re.fullmatch(r"\d{4}-\d\d-\d\d", w["withdrawn_on"]) and re.fullmatch(r"\d{4}-\d\d[\w.-]*/(open|share-alike)/.+\.parquet", w["path"]) and w["reason"] for w in listed)


def test_road_attributes_go_out_with_km_for_each(three, con, tmp_path):  # noqa: F811
    """The table has no basis and fifteen values in a row; a side that has the lanes of both sides must not pass them off as its own."""
    rel, repo, data, _ = three
    record, raw, out = yaml.safe_load((repo / "sources/a.yaml").read_text())[0] | {"id": "dd"}, data / "raw/dd", data / "out/dd"
    shutil.copytree(data / "raw/aa", raw)
    (raw / "XX/a.csv").write_text('id,n,own,s,side,wkt\n1,2,,2,two_way,"LINESTRING (5 52, 5 52.01)"\n2,4,2,2,one_way,"LINESTRING (6 52, 6 52.01)"\n3,4,2,9,non_inventory_direction,"LINESTRING (6.001 52, 6.001 52.01)"\n')
    cfg = CFG | {"id": "dd", "columns": CFG["columns"] | {"road_type": "side"}, "flags": {"lane_count_total_of_both_sides": "n = '4'"}, "tables": {"road_attributes": {"attributes": {
        "lanes": {"value": "n", "valid_range": [1, 9]}, "lanes_one_direction": {"value": "own", "valid_range": [1, 9]}, "surface": {"value": "s", "codes": {2: "asphalt"}}}}}}
    (repo / "pipelines/dd.yaml").write_text(yaml.safe_dump(cfg))
    convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, record, repo, raw, a))
    (out / "stats.json").write_text(json.dumps({"total": {"road_attributes": {"rows_all": 3, "ok_rows": 3, "ok_km": 3.3, "ok_km_once": 2.2}}, "problems": [], "by_area": {"XX": {"road_attributes": {"ok_km_once": 2.2}}}}))
    provenance.describe(cfg, record, [record], repo, raw, out)
    (repo / "sources/a.yaml").write_text(yaml.safe_dump([*yaml.safe_load((repo / "sources/a.yaml").read_text()), record]))
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    row = next(r for r in public_names.read(rel / "2026-12/index.csv") if r["id"] == "dd")
    has = json.loads(row["attributes"])
    assert (row["theme"], row["rows_with_value"], row["basis"]) == ("road_attributes", "3", "{}") and float(row["km"]) == pytest.approx(3.3, abs=0.1) and float(row["km_left_out"]) == pytest.approx(1.1, abs=0.1)
    assert {k: v["rows"] for k, v in has.items()} == {"lane_count": 1, "lane_count_one_direction": 2, "surface": 2} and has["lane_count_one_direction"]["km_one_side"] == pytest.approx(1.1, abs=0.1)
    assert con.execute(f"select lane_count, lane_count_original, lane_count_one_direction, surface, road_surface[1].value from read_parquet('{rel / row['path']}') order by sources[1].record_id").fetchall() == [
        (2, "2", None, "asphalt", "asphalt"), (None, "4", 2, "asphalt", "asphalt"), (None, "4", 2, None, None)]
    paper = json.loads((rel / row["path"]).with_name("metadata.json").read_text())["source_fields"]["road_attributes"]
    assert paper["lane_count_one_direction"]["from"] == ["own"] and paper["surface"]["codes"] == {"2": "asphalt"}
    text, more = (rel / "2026-12/FIELDS.md").read_text(), (rel / "2026-12/README.md").read_text()
    assert "road_attributes: " in more and "| `surface` | 2 | 100% | 2 |" in more and "| `lane_count` | 1 | 50% | 1 |" in more and "| `<name>_unknown_code` |" in text and "is that of both sides of the road together; the side's own, if there is one, is in `lane_count_one_direction`" in text
    assert public_names.read(rel / "2026-12/SOURCES.csv")[0]["km_attributes"] == "" and [(r["column"], r["share"]) for r in public_names.read(rel / "2026-12/attributes.csv")] == [("lane_count", "0.5"), ("lane_count_one_direction", "0.5"), ("surface", "1")] and failed(rel / "2026-12") == {}
    cfg["flags"] = {}  # a source that does not mark such rows is stopped by the check
    convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, record, repo, raw, a))
    (repo / "pipelines/dd.yaml").write_text(yaml.safe_dump(cfg)), provenance.describe(cfg, record, [record], repo, raw, out)
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    assert list(failed(rel / "2026-12")) == ["lane_count on one side of a road is not the total of both"]


def test_a_new_form_sends_every_table_out_once(three, monkeypatch):
    rel, repo, data, _ = three
    build = lambda edition, before: (release.build(rel, edition, repo, data, "https://roads.test/report", previous=rel / before / "index.csv"), {r["last_changed_in"] for r in public_names.read(rel / edition / "index.csv")})[1]
    assert build("2027-01", "2026-12") == {"2026-12"}
    same = overture_form.select
    monkeypatch.setattr(overture_form, "select", lambda *a: f"select *, 1 as another from ({same(*a)})")
    assert build("2027-02", "2027-01") == {"2027-02"} and build("2027-03", "2027-02") == {"2027-02"}


def test_row_keys_are_new_to_those_without(three, con, monkeypatch):  # noqa: F811
    rel, repo, data, _ = three
    build = lambda edition, before: release.build(rel, edition, repo, data, "https://roads.test/report", previous=rel / before / "index.csv")
    with monkeypatch.context() as m:
        m.setattr(release, "ROW_KEYS", False)
        build("2026-12-b", "2026-12")
    assert "row_key" not in dict(release.columns_of(con, rel / "2026-12-b/open/europe/xx/countrywide/aa/speed_limits.parquet"))
    build("2027-01", "2026-12-b")
    keyed = rel / "2027-01/open/europe/xx/countrywide/aa/speed_limits.parquet"
    keys = [k for k, in con.execute(f"select row_key from read_parquet('{keyed}')").fetchall()]
    assert len(set(keys)) == 2 and all(re.fullmatch(r"[0-9a-f]{16}", k) for k in keys) and [c for c, _ in release.columns_of(con, keyed)][:2] == ["id", "row_key"]
    assert overture_check.lost(con, data / "out/aa/speed_limits/XX.parquet", keyed) == {"rows": 2}  # the old rows in the old order


def redraw(data, i, old, new):
    """Changes the raw file of a source and its hash."""
    raw = data / f"raw/{i}/XX/a.csv"
    assert old in raw.read_text()
    raw.write_text(raw.read_text().replace(old, new, 1))
    state = json.loads(raw.with_name("state.json").read_text())
    state["files"]["a.csv"] |= {"bytes": raw.stat().st_size, "sha256": provenance.sha256(raw)}
    raw.with_name("state.json").write_text(json.dumps(state))


def test_rows_keep_their_keys_from_edition_to_edition(three, con):  # noqa: F811
    """A line drawn 3 m further keeps its key, in this edition and in the next, where the table does not change and its file is taken over, though the row alone would now get another key."""
    rel, repo, data, source = three
    keys = lambda path: dict(con.execute(f"select sources[1].record_id, row_key from read_parquet('{rel / path}')").fetchall())
    path = lambda edition, i="aa": next(r["path"] for r in public_names.read(rel / edition / "index.csv") if r["id"] == i)
    build = lambda edition, before: release.build(rel, edition, repo, data, "https://roads.test/report", previous=rel / before / "index.csv")
    first, text = keys(path("2026-12")), (data / "raw/aa/XX/a.csv").read_text()
    point = re.search(r"LINESTRING ?\(([\d.]+) ([\d.]+)", text)
    redraw(data, "aa", point[0], point[0].replace(point[2], f"{float(point[2]) + 3e-5:.6f}")), source("aa")
    build("2027-01", "2026-12")
    assert path("2027-01").startswith("2027-01/") and keys(path("2027-01")) == first and (rel / path("2027-01", "bb")).samefile(rel / path("2026-12", "bb"))
    said = con.execute(f"select dataset, country, state, type, change, how, record_before = record_now, row_key from read_parquet('{rel}/2027-01/row_changes.parquet')").fetchall()
    assert len(said) == 1 and said[0][:7] == ("aa", "xx", "countrywide", "speed_limits", "carried", said[0][5], True) and said[0][5] in ("reference", "drawing") and said[0][7] in first.values()
    assert failed(rel / "2027-01") == {} and [(r["kept"], r["share"], r["same_files"]) for r in csv.DictReader((rel / "2027-01.keys.csv").open())] == [("2", "1.0", "False")]
    build("2027-02", "2027-01")
    assert (rel / path("2027-02")).samefile(rel / path("2027-01")) and con.execute(f"select count(*) from read_parquet('{rel}/2027-02/row_changes.parquet')").fetchone() == (0,) and failed(rel / "2027-02") == {}
    assert "row_changes.parquet" in (rel / "2027-02/FIELDS.md").read_text() and "row_changes.parquet" in (rel / "2027-02/README.md").read_text() and "row_changes" not in (rel / "2026-12/FIELDS.md").read_text()


def test_keys_that_are_lost_stop_the_edition(three, con, monkeypatch):  # noqa: F811
    """Without carry() a table that a new rule touches would get new keys; the check reads both files and sees it."""
    rel, repo, data, source = three
    source("bb", "Kerbs are missing.")  # other papers, so the table is written anew from the same files
    build = lambda edition: release.build(rel, edition, repo, data, "https://roads.test/report", previous=rel / "2026-12/index.csv")
    build("2027-01")
    assert failed(rel / "2027-01") == {} and [(r["path"].split("/")[5], r["share"], r["same_files"]) for r in csv.DictReader((rel / "2027-01.keys.csv").open())] == [("bb", "1.0", "True")]
    monkeypatch.setattr(release, "keys_from", lambda *a: False), monkeypatch.setitem(release.row_key.ALSO, "bb", "'another'")
    build("2027-02")
    (lost,) = failed(rel / "2027-02").items()
    assert lost[0] == "rows keep their row_key" and "0 of 2 keys kept (0.0%), though the publisher's files are the same" in lost[1][0] and "2 keys are new and 2 gone, and row_changes.parquet has 0 and 0" in lost[1][1]
    known = with_known(repo, keys=[{"edition": "2027-02", "source": "bb", "area": "XX", "theme": "speed_limits", "reason": "x"}])
    assert not [f for _, _, x in release.check(rel / "2027-02", known=known) for f in x if "though the publisher's files" in f]


def test_the_edition_before_has_to_be_readable(three, monkeypatch):
    rel, repo, data, source = three
    source("bb", "Kerbs are missing.")
    monkeypatch.setattr(release.edition_jumps, "place", lambda folder, o, without=None: "read_parquet('/nowhere.parquet')")
    with pytest.raises(SystemExit, match="its keys would be lost"):
        release.build(rel, "2027-01", repo, data, previous=rel / "2026-12/index.csv")


def test_the_year_after_takes_the_keys_of_the_year_before():
    row = lambda i, state="ri": {"id": i, "country": "us", "state": state, "theme": "traffic"}
    before = {(r["id"], r["country"], r["state"], r["theme"]): r for r in (row("us_fhwa_hpms_2024"), row("us_fhwa_hpms_2025"), row("us_fhwa_hpms_2027", "ma"), row("us_other_2030"))}
    found = lambda i, state="ri": (release.table_before(before, i, "us", state, "traffic") or {}).get("id")
    assert (found("us_fhwa_hpms_2024"), found("us_fhwa_hpms_2026"), found("us_fhwa_hpms_2026", "vt"), found("us_new")) == ("us_fhwa_hpms_2024", "us_fhwa_hpms_2025", None, None)


def test_a_correction_stands_in_the_next_readme_only(three):
    rel, repo, data, _ = three
    path = "2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet"
    with_known(repo, corrections=[{"file": path, "short": "Exland was wrong.", "text": "**Correction for Exland.** Use the new file."}], withdrawn=[{"path": path, "withdrawn_on": "2026-12-23", "reason": "x"}])  # so aa is written anew
    said = lambda edition: "- Exland was wrong." in (rel / edition / "README.md").read_text() and "Correction for Exland" in (rel / edition / "RELEASE-NOTES.md").read_text()
    release.build(rel, "2027-01", repo, data, previous=rel / "2026-12/index.csv"), release.build(rel, "2027-02", repo, data, previous=rel / "2027-01/index.csv")
    assert said("2027-01") and not said("2027-02")
    for k in release.known_of(REPO, "corrections"):
        assert k["file"].endswith(".parquet") and k["text"].startswith("**Correction for") and k["short"]


def test_words_of_a_credit_that_have_to_be_a_link():
    rec = {"name": "GIP", "landing_url": "https://roads.test", "license": {"attribution": "Datenquelle: gip.gv.at", "name": "CC BY 4.0", "url": "https://roads.test/by"}}
    assert release.linked("Datenquelle: gip.gv.at") == "Datenquelle: [gip.gv.at](https://www.gip.gv.at/)" and release.linked("Source: x") == "Source: x"
    assert release.credit(rec, "2026-12-22").startswith("Datenquelle: gip.gv.at\nOn a page, `gip.gv.at` in this line has to be a link to https://www.gip.gv.at/")


def test_the_formula_of_the_fingerprint_stays(con):  # noqa: F811
    """Written out a second time: another formula sends every table of the next edition out again. And what comes with it from the same reading is what safely.summed() says of the same rows, also when they are read back."""
    for n in (3, 0):
        sql = f"""select 'k' || i as row_key, i * 0.1 as km, if(i = 1, null, i)::smallint as lanes, {{'primary': 'A' || i}} as names, ['x', 'y'] as flags, json_object('w', i) as extra,
            [{{'property': '', 'dataset': 'aa', 'record_id': 'r' || i, 'day': '2026'}}] as sources, ST_GeomFromText('LINESTRING(5 50, 5.1 ' || (50 + i) || ')') as geometry from range({n}) t(i)"""
        row = """'row_key=' || coalesce(row_key::varchar, '~'), 'km=' || coalesce(km::varchar, '~'), 'lanes=' || coalesce(lanes::varchar, '~'), 'names=' || coalesce(to_json(names)::varchar, '~'), 'flags=' || coalesce(to_json(flags)::varchar, '~'),
            'extra=' || coalesce(extra::varchar, '~'), 'sources=' || coalesce(sources[1].dataset || ' ' || sources[1].record_id, '~'), 'geometry=' || coalesce(hex(ST_AsWKB(geometry)), '~')"""
        rows = con.execute(f"select count(*), coalesce(sum(md5_number_lower(concat_ws(chr(31), {row}))::hugeint), 0)::varchar from ({sql})").fetchone()
        cols = [(c, t) for c, t, *_ in con.execute(f"describe {sql}").fetchall()]
        want = hashlib.sha256(json.dumps([rows, cols, {"license": "é"}], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        found, (its, sums) = release.fingerprint_and_sums(con, sql, {"license": "é"})
        assert found == want == release.fingerprint(con, sql, {"license": "é"}) and its == cols and sums == list(safely.summed(con, sql, cols)) and rows[0] == n


def test_a_part_held_in_memory_has_the_rows_in_their_order(con, tmp_path):  # noqa: F811
    con.execute(f"copy (select i, i % 3 as area, 'r' || i as id from range(300000) t(i) order by hash(i)) to '{tmp_path}/t.parquet' (format parquet, row_group_size 20000)")
    con.execute("set preserve_insertion_order=true")
    whole = release.hold(con, "whole_t", tmp_path / "t.parquet")
    part = release.hold(con, "part_t", whole, "area = 1")
    for where, src in (("true", whole), ("area = 1", part)):
        asked = f"select i from read_parquet('{tmp_path}/t.parquet') where {where}"
        assert con.execute(f"select i from {release.rows_of(src)}").fetchall() == con.execute(asked).fetchall() != con.execute(f"{asked} order by i").fetchall()
    many = f"id || ' ' || area not in ({', '.join(f"'r{i} {i % 3}'" for i in range(0, 300, 7))})"  # DuckDB makes a join of such a list, and rows from a join come as the threads bring them
    assert convert.has_join(con, f"select * from whole_t where {many}") and not convert.has_join(con, "select * from whole_t where area = 1")
    con.execute("set threads=4")
    want = [i for i, in con.execute(f"select i from read_parquet('{tmp_path}/t.parquet', file_row_number=true) where {many} order by file_row_number").fetchall()]
    for k in range(5):
        for src in (tmp_path / "t.parquet", whole):
            held = release.hold(con, "part_t", src, many)
            assert [i for i, in con.execute(f"select i from {held} order by rowid").fetchall()] == want == [i for i, in con.execute(f"select i from {held}").fetchall()] and len(want) == 300000 - 43
            assert [c for c, *_ in con.execute(f"describe {held}").fetchall()] == ["i", "area", "id"]
    release.hold(con, "part_t", whole, "area = 1")
    assert release.rows_of(part, "i > 5") == "(select * from part_t where i > 5)" and release.rows_of("a'b") == "read_parquet('a''b')"


def test_the_order_of_the_rows_is_not_in_the_fingerprint(con):  # noqa: F811
    con.execute("create or replace temp table rows_ as select i::varchar as sources_id, i % 3 as v, ['x', i::varchar] as list, ST_Point(i, 1) as geometry from range(1, 9) t(i)")
    made = lambda sql, papers="p": release.fingerprint(con, sql, papers)
    whole = made("select * from rows_ order by sources_id")
    assert made("select * from rows_ order by sources_id desc") == whole
    others = ["select * from rows_ where sources_id <> '5'", "select * from rows_ union all select * from rows_ where sources_id = '5'", "select * replace (if(sources_id = '5', 9, v) as v) from rows_",
              "select * from rows_ where sources_id <> '4' union all select * from rows_ where sources_id = '5'", "select *, null as more from rows_", "select v, sources_id, list, geometry from rows_"]
    assert len({whole, made("select * from rows_", "q"), *map(made, others)}) == 8  # a row less, a row twice, another value, one row for another, another column, other papers


@pytest.mark.parametrize("later", ["road_width_m", "road_reserve_width_m", "width_unspecified_m"])
def test_a_table_of_attributes_from_before_a_new_attribute_is_released_without_it(tmp_path, later):
    con = release.connect(); old = tmp_path / "old.parquet"
    values = ", ".join(f"{'2' if a == 'lanes' else 'null'}::{t if isinstance(t, str) else 'varchar'} as {a}" for a, t in release.attributes.ATTRIBUTES.items() if a != later) + "".join(f", null::varchar as {a}_original" for a in ("lanes", "lanes_forward", "lanes_backward"))
    con.execute(f"copy (select 'x' as source_id, 'a' as source_record_id, null::varchar as road_type, null::varchar as direction, null::varchar as functional_class, []::varchar[] as flags, 1000.0 as length_m, 1000.0 as length_source_m, ST_GeomFromText('LINESTRING (5 0, 5 0.00904369)') as geometry, {values}) to '{old}'")
    found = release.facts(con, old, "road_attributes", True, aside=f"not ({release.attributes.ONE_SIDE})")
    assert (found["rows"], found["rows_with_value"], found["km"], list(found["attributes"])) == (1, 1, 1.0, ["lane_count"])
    assert release.road_of(con, release.rows_of(old), True) == pytest.approx(1, abs=0.001)
    assert {later, later.replace("_m", "_original"), later.replace("_m", "_unit")} <= release.OPTIONAL


def test_the_papers_say_which_vehicles_are_heavy(three, con, monkeypatch):  # noqa: F811
    """The definition stands in SOURCES.csv, metadata.json and the table of volumes itself, and nowhere in the papers of a source without volumes."""
    from rst import common_columns
    rel, repo, data, source = three
    entry = {"heavy_share": {"percent": "extra.hv", "definition": "lorries over 3.5 t", "words": "Lkw > 3,5 t", "read_at": "https://roads.test/words"}, "count_year": {"from": "extra.counted"}}
    monkeypatch.setattr(common_columns, "entries", lambda: {"dd": entry})
    monkeypatch.setitem(globals(), "CFG", CFG | {"extra": {"hv": "'7.1'", "counted": "'2023'"}, "tables": CFG["tables"] | {"traffic": {"where": "true", "unit": "vehicles/day", "value": "speed", "basis": "'unknown'", "valid_range": [1, 1000]}}})
    shutil.copytree(data / "raw/aa", data / "raw/dd"), shutil.copytree(data / "out/aa", data / "out/dd"), source("dd")
    stats = json.loads((data / "out/dd/stats.json").read_text())
    stats["total"]["traffic"], stats["by_area"]["XX"]["traffic"] = stats["total"]["speed_limits"], stats["by_area"]["XX"]["speed_limits"]
    (data / "out/dd/stats.json").write_text(json.dumps(stats))
    release.build(rel, "2027-01", repo, data, "https://roads.test/report", previous=rel / "2026-12/index.csv")
    home, said = rel / "2027-01", "Heavy vehicles are lorries over 3.5 t. The publisher's words: „Lkw > 3,5 t“ (https://roads.test/words). The publisher's own share."
    folder = home / "open/europe/xx/countrywide/dd"
    assert {r["id"]: r["heavy_vehicles"] for r in public_names.read(home / "SOURCES.csv")} == {"aa": "", "bb": "", "cc": "", "dd": said}
    assert json.loads((folder / "metadata.json").read_text())["heavy_vehicles"] == said == provenance.read_metadata(con, folder / "traffic.parquet")["heavy_vehicles"]
    assert "heavy_vehicles" not in provenance.read_metadata(con, folder / "speed_limits.parquet")
    assert con.execute(f"select distinct heavy_share_pct, count_year, quality_flags from read_parquet('{folder}/traffic.parquet')").fetchall() == [(7.1, 2023, ["measured_date_missing", "heavy_share_may_be_estimated"])]
    (row,) = [r for r in public_names.read(home / "index.csv") if r["theme"] == "traffic"]
    assert json.loads(row["flags"])["heavy_share_may_be_estimated"]["rows"] == 2
    fields = (home / "FIELDS.md").read_text()
    assert "Do not compare the shares of two publishers" in fields and "| `heavy_share_may_be_estimated` |" in fields and "NOT EXPLAINED" not in fields
    assert failed(home) == {}
