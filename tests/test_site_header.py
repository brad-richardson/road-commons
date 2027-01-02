"""The head of every page at every width, on phones also with the menu or the search field open: logo, menu and search field never lie over each other, and nothing runs over the side. Also with larger text. Needs Chrome, else it is skipped."""
import functools, http.server, json, pathlib, re, subprocess, threading

import pytest

PUBLIC = pathlib.Path(__file__).resolve().parents[1] / "website/public"
CHROME = pathlib.Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PAGES = ("index.html", "use.html", "how-we-count.html", "about.html", "credits.html", "license-request.html", "404.html")
SIZES = (100, 115, 130, 160, 200)  # % of the usual text
MEASURE = """<!DOCTYPE html><body><pre id="out">not finished</pre><script>
const wait = (f) => new Promise((good) => { f.onload = good; }), found = []; let measured = 0;
(async () => {
  for (const page of PAGES) {
    const f = document.createElement("iframe"), loaded = wait(f); f.style.cssText = "border:0;width:1000px;height:800px"; f.src = page; document.body.append(f); await loaded;
    const d = f.contentDocument; await d.fonts.load("700 16px Sofia"); await d.fonts.ready;
    if (d.querySelectorAll("header nav a").length < 4) found.push(`${page}: no menu`);
    // the box of the words, not of the element: an element that is squeezed is narrower than its words
    const box = (x) => { const r = d.createRange(); r.selectNodeContents(x); const b = x.getBoundingClientRect(), a = x.textContent.trim() ? r.getBoundingClientRect() : b; return { name: x.textContent.trim() || x.getAttribute("aria-label") || "search field", l: Math.min(a.left, b.left), r: Math.max(a.right, b.right), t: Math.min(a.top, b.top), b: Math.max(a.bottom, b.bottom) }; };
    for (const size of SIZES) {
      d.documentElement.style.fontSize = size === 100 ? "" : size + "%";
      for (let w = 320; w <= 1000; w += 10) {
        f.style.width = w + "px";
        let shut = 0; const buttons = [...d.querySelectorAll("header .fold")].filter((b) => b.getClientRects().length); if (w <= 700 && size === 100 && !buttons.length) found.push(`${page}, ${w} wide: no button for the menu`);
        for (const press of [null, ...buttons]) { press?.click(); measured++;
        const all = [...d.querySelectorAll("header > .name, header nav a, header .search input, header .fold")].filter((x) => x.getClientRects().length).map(box), at = `${page}, ${w} wide, text ${size}%${press ? ", " + press.getAttribute("aria-label") + " open" : ""}`;
        for (const [i, x] of all.entries()) {
          if (x.l < -0.5 || x.r > w + 0.5) found.push(`${at}: ${x.name} runs over the side`);
          for (const y of all.slice(i + 1)) if (x.l < y.r - 0.5 && y.l < x.r - 0.5 && x.t < y.b - 0.5 && y.t < x.b - 0.5) found.push(`${at}: ${x.name} and ${y.name} lie over each other`);
        }
        if (size === 100 && d.documentElement.scrollWidth > w) found.push(`${at}: the page is ${d.documentElement.scrollWidth} wide`);
        if (!press) shut = all.length; else if (all.length <= shut) found.push(`${at}: opens nothing`);
        if (size === 100 && !press && w >= 360 && w <= 700 && d.querySelector("header").offsetHeight > 72) found.push(`${at}: the head is ${d.querySelector("header").offsetHeight} high`);
        press?.click(); }
      }
    }
    f.remove();
  }
  document.querySelector("#out").textContent = "RESULT" + JSON.stringify({ measured, found });
})().catch((e) => { document.querySelector("#out").textContent = "failed: " + e; });
</script>"""


class Site(http.server.SimpleHTTPRequestHandler):
    """The pages as visitors get them, since 404.html asks for /style.css, and the page that measures them."""
    def do_GET(self):
        if self.path != "/measure": return super().do_GET()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(MEASURE.replace("of PAGES)", f"of {json.dumps(PAGES)})").replace("of SIZES)", f"of {json.dumps(SIZES)})").encode())

    def log_message(self, *a): pass


@pytest.mark.skipif(not CHROME.exists(), reason="needs Chrome")
def test_the_head_of_every_page_has_room_at_every_width(tmp_path):
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Site, directory=str(PUBLIC))) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        out = subprocess.run([CHROME, "--headless=new", f"--user-data-dir={tmp_path}/profile", "--window-size=1100,900", "--virtual-time-budget=60000", "--dump-dom", f"http://127.0.0.1:{server.server_port}/measure"], capture_output=True, text=True, timeout=110).stdout
        server.shutdown()
    result = re.search(r'<pre id="out">(.*?)</pre>', out, re.S)
    assert result and result[1].startswith("RESULT"), (result and result[1]) or out[:300]
    got = json.loads(result[1].removeprefix("RESULT"))
    assert got["measured"] > len(PAGES) * len(SIZES) * 69
    assert not got["found"], f"{len(got['found'])} places: " + "; ".join(got["found"][:12])
