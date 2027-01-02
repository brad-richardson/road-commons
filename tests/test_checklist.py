from website import checklist


def test_what_is_left_out_of_the_public_list():
    records = {s: {"publisher": "P", "region": "R"} for s in "abcdef"}
    ask = lambda s, url, about="data", how="head", **known: (s, about, url, how, known)
    out = {e["source"]: e for e in checklist.entries([
        ask("a", "https://open.example/f"), ask("a", "https://open.example/f"), ask("a", "https://open.example/l", "licence", "words", says=["CC BY 4.0"]),
        ask("b", "https://open.example/f"), ask("b", "https://open.example/g?x=1&sig=abc"),
        ask("c", "https://shut.example/f"), ask("c", "https://open.example/l.pdf", "licence", "words", says=["free"]),
        ask("e", "https://open.example/roads_2026-12-19.gpkg"), ask("e", "https://open.example/licence", "licence", "words", says=["free"], sha256="0" * 64), ask("f", "https://open.example/roads_2025-12-31.gpkg"),
        ask("d", "https://me:pw@open.example/f"), ask("d", "https://open.example/x?token=1", "licence", "words", says=["free"])], dict.fromkeys("abcdef", "2026-12-20"), records, lambda h: h == "shut.example")}
    assert out["a"]["data"] == [{"kind": "head", "url": "https://open.example/f"}] and out["a"]["license"] == [{"url": "https://open.example/l", "words": ["CC BY 4.0"]}]
    assert all(out[s]["data"] == [] == out[s]["license"] for s in "bcde") and out["f"]["data"]
    assert not any(k in str(out) for k in ("sig=", "token=", "pw@", "shut.example"))
