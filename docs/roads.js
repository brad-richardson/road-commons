/* The Map view: puts the coverage map (coverage/coverage-map.js, made in another folder and not changed here) into the page, with the calls of map.js, so that the outlines
   can stand in for it. Loaded only when the Map view opens. What page.js passes in and expects back is in website/map.md of the repo that builds this site. */
import { coverageMap } from "./coverage/coverage-map.js";
import * as maplibregl from "./coverage/lib/maplibre-gl.mjs";

const COLORS = ["sea", "land", "edge", "coast", "ink", "bg", "k0", "k1", "k2", "k3", "k4", "k5", "mark"];
const near = (f) => new URL(f, import.meta.url).href;

/** The map draws only once it has read the start of the tiles file, but it calls itself loaded without it too. A bad answer gets a second try with nothing remembered; after that the outlines take over. */
const opened = async (map) => {
  const source = map.getSource("tiles");
  if (source.tiles) return;
  maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tile);
  await new Promise((good, bad) => {
    map.on("sourcedata", () => { if (source.tiles) good(); });
    map.on("error", (e) => { if (!source.tiles) bad(e.error); });
    source.setUrl(source.url);
  });
};

export async function mount(box, { tiles, open, show, roads, pick, square }) {
  // the tiles must be there and must come in parts; otherwise page.js takes the outlines
  const stop = new AbortController(), first = await fetch(tiles, { headers: { Range: "bytes=0-6" }, signal: stop.signal, cache: "no-store" });
  if (first.status !== 206) { stop.abort(); throw new Error(`no tiles: ${first.status}`); }
  const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet", href: near("coverage/lib/maplibre-gl.css") });
  await new Promise((good, bad) => { sheet.onload = good; sheet.onerror = bad; document.head.prepend(sheet); });

  const canvas = document.createElement("div"), pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  canvas.className = "canvas"; box.prepend(canvas);
  /** MapLibre reads no color-mix(), so it gets the colors of style.css as plain ones. */
  const paint = () => {
    for (const c of COLORS) canvas.style.removeProperty(`--${c}`);
    const probe = canvas.appendChild(document.createElement("i"));
    for (const c of COLORS) {
      probe.style.color = `var(--${c})`; pen.fillStyle = getComputedStyle(probe).color; pen.fillRect(0, 0, 1, 1);
      canvas.style.setProperty(`--${c}`, `rgb(${[...pen.getImageData(0, 0, 1, 1).data].slice(0, 3).join(",")})`);
    }
    probe.remove();
  };
  paint();
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", paint); // before the module's own listener, which reads the colors again

  const tip = Object.assign(document.createElement("p"), { className: "tip", hidden: true });
  let key = "", spot = null, clicked = false, sized = box.clientWidth > 0, map;
  try {
    map = await coverageMap(canvas, {
      show, roads, tiles, data: near("coverage/coverage.json"),
      over: (k) => { const p = map?.data.places[k]; tip.hidden = !p; if (p) tip.textContent = p.name; },
      square: (s) => { spot = s; },
      pick: (k) => { // "" is the sea or the chosen place once more: the place stays, only the square changes
        const place = k || (spot && key);
        square(spot && { ...spot, place });
        if (k) { clicked = true; pick({ code: k }); }
      } });
    await opened(map.map);
  } catch (e) { map?.map.remove(); canvas.remove(); throw e; }
  const inner = map.map, frame = inner.getCanvas();
  /** The module describes a place with its own km, which this site does not show. */
  const label = () => { const text = `Map: share of road length with ${open[show]}, by square. The regions have the figures by country and US state.`; if (frame.getAttribute("aria-label") !== text) frame.setAttribute("aria-label", text); };
  new MutationObserver(label).observe(frame, { attributeFilter: ["aria-label"] }); label();
  if (matchMedia("(pointer: coarse)").matches) inner.cooperativeGestures.enable(); // one finger scrolls the page, two move the map

  box.append(tip);
  box.insertAdjacentHTML("beforeend", '<div class="zoom"><button type="button" aria-label="Zoom in">+</button><button type="button" aria-label="Zoom out">−</button><button type="button">World</button></div><p class="credit">© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>, <a href="https://docs.overturemaps.org/attribution/">Overture Maps Foundation</a></p><button type="button" class="credit-more" aria-label="Map credits" aria-expanded="true"><i>i</i></button>');
  box.querySelectorAll(".zoom button").forEach((b, i) => b.addEventListener("click", () => { if (i < 2) map.zoom(i ? 2 : 0.5); else if (key) pick(null); else map.home(); }));

  // OpenStreetMap wants its credit seen without a tap. It may fold on the first use of the map or after five seconds in view, behind a button: see the Attribution Guidelines of the OpenStreetMap Foundation
  const credit = box.querySelector(".credit"), more = box.querySelector(".credit-more"), fold = (away) => { if (away && credit.matches(":hover, :focus-within")) return; credit.hidden = away; more.setAttribute("aria-expanded", !away); };
  more.addEventListener("click", () => fold(!credit.hidden));
  inner.on("movestart", (e) => { if (e.originalEvent) fold(true); }); inner.on("click", () => fold(true)); box.querySelector(".zoom").addEventListener("click", () => fold(true));
  let clock = 0; new IntersectionObserver(([e], seen) => { clearTimeout(clock); if (e.isIntersecting) clock = setTimeout(() => { seen.disconnect(); fold(true); }, 5000); }, { threshold: 1 }).observe(credit);

  return {
    detailed: true, facts: map.data,
    show(a) { if (a !== show) { show = a; map.paint(a); } },
    roads(r) { if (r !== roads) { roads = r; map.roads(r); } },
    select(k) {
      const late = !sized && box.clientWidth > 0; // built while another view was open: the place has not been fitted to the box yet
      if (k === key && !late) return;
      const was = { center: inner.getCenter(), zoom: inner.getZoom() }, b = map.data.places[k]?.box, stay = clicked && b && was.zoom >= inner.cameraForBounds([[b[0], b[1]], [b[2], b[3]]]).zoom;
      if (late || box.clientWidth !== frame.clientWidth) inner.resize(); // the figures of a chosen place stand beside the map, which gets narrower
      const shades = box.parentNode.querySelector(".shades"), foot = b && !stay && shades && getComputedStyle(shades).position === "absolute" ? shades.offsetHeight : 0;
      inner.setPadding({ top: 0, left: 0, right: 0, bottom: foot }); // the place stands above the key
      key = k; clicked = false; sized ||= late;
      map.select(k, late);
      if (stay) { inner.stop(); inner.jumpTo(was); } // whoever looks at a street does not want to be taken back to the whole state
    } };
}
