"""Draws public/preview.png, the picture that chats and social sites show for a link, and public/favicon.png: the sign whose ring closes. Needs Chrome.

uv run python website/preview.py          after build.py, when the figures of the front page or --ring in style.css have changed; check.py says so

The picture has the sign and the row of signs of the front page (ROW in figures.py). preview.json keeps what it shows, for check.py."""
import hashlib, json, pathlib, re, struct, subprocess, tempfile

HERE = pathlib.Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
KEEP = {b"IHDR", b"PLTE", b"tRNS", b"sRGB", b"IDAT", b"IEND"}

page, css = ((HERE / "public" / f).read_text(encoding="utf-8") for f in ("index.html", "style.css"))
light = css.replace("prefers-color-scheme: dark", "max-width: 0").replace("url(fonts/", f"url({(HERE / 'public/fonts').as_uri()}/")
ring = re.search(r"--ring: (#\w+)", css)[1]
symbols = re.search(r'<svg class="symbols".*?</svg>', page, re.S)[0]
big = re.search(r'<div class="big">(.*?)</div>', page, re.S)[1]
signs = re.findall(r'<svg class="sign.*?</svg>', re.search(r'<div class="row">(.*?)</div>', page, re.S)[1], re.S)
headline = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)[1]
row = "".join(signs)
PREVIEW = f"""<!DOCTYPE html><meta charset="utf-8"><style>{light}
body {{ width: 1200px; height: 630px; overflow: hidden; padding: 56px 64px; position: relative; }} h1 {{ font-size: 92px; margin: 0 0 20px; }} p {{ font-size: 36px; line-height: 1.25; width: 640px; }}
.name {{ font-size: 40px; gap: 14px; margin-bottom: 44px; }} .name svg {{ width: 54px; }} .one {{ position: absolute; right: 72px; top: 96px; width: 350px; }} .row {{ display: flex; gap: 16px; padding: 0; position: absolute; left: 60px; bottom: 44px; }} .row svg {{ width: 74px; }}</style>
{symbols}<div class="name">{re.search(r'<a class="name"[^>]*>(<svg.*?</svg>)', page, re.S)[1]}Road Commons</div><h1>{headline}</h1><p>Speed limits, traffic volumes, surface, lanes and road width</p><div class="one">{big}</div><div class="row">{row}</div>"""
FAVICON = f"""<!DOCTYPE html><style>body {{ margin: 0; background: transparent }}</style><svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 32 32">
<circle cx="16" cy="16" r="15.5" fill="#fff"/><g fill="none" stroke-width="6.5"><circle cx="16" cy="16" r="12" stroke="#d3d8dc"/><circle cx="16" cy="16" r="12" stroke="{ring}" pathLength="100" stroke-dasharray="72 100" transform="rotate(-90 16 16)"/></g></svg>"""


def draw(name, doc, width, height):
    with tempfile.TemporaryDirectory() as tmp:
        source, shot = pathlib.Path(tmp) / "x.html", pathlib.Path(tmp) / "x.png"
        source.write_text(doc, encoding="utf-8")
        subprocess.run([CHROME, "--headless", "--hide-scrollbars", "--allow-file-access-from-files", "--default-background-color=00000000", "--force-device-scale-factor=1", f"--user-data-dir={tmp}/profile", f"--window-size={width},{height}", f"--screenshot={shot}", source.as_uri()],
                       check=True, capture_output=True, timeout=60)
        b, out, at = shot.read_bytes(), b"", 8
    while at < len(b):  # only the picture itself, no notes about it
        end = at + 12 + int.from_bytes(b[at:at + 4])
        out += b[at:end] if b[at + 4:at + 8] in KEEP else b""
        at = end
    (HERE / "public" / name).write_bytes(b[:8] + out)
    print(name, struct.unpack(">II", b[16:24]), len(out) // 1024, "KB")


draw("preview.png", PREVIEW, 1200, 630)
draw("favicon.png", FAVICON, 96, 96)
shows = lambda svg: [re.search(r'href="#([\w-]+)"', svg)[1], m[1] if (m := re.search(r"--p:([\d.]+)", svg)) else "", re.search(r"<text[^>]*>([^<]*)", svg)[1]] if "href" in svg else []
(HERE / "preview.json").write_text(json.dumps({"headline": re.sub(r"<[^>]+>", " ", headline), "world": shows(big), "row": [shows(x) for x in signs], "ring": ring, "sha256": hashlib.sha256((HERE / "public/preview.png").read_bytes()).hexdigest()}, indent=1) + "\n", encoding="utf-8")
