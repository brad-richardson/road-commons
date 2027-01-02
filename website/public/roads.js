/* The Map view: puts the coverage map (coverage/coverage-map.js, made in another folder and not changed here) into the page, with the calls of map.js, so that the outlines
   can stand in for it. Loaded only when the Map view opens. What page.js passes in and expects back is in website/map.md of the repo that builds this site. */
import { coverageMap } from "./coverage/coverage-map.js";
import * as maplibregl from "./coverage/lib/maplibre-gl.mjs";

const COLORS = ["sea", "land", "edge", "coast", "ink", "bg", "k0", "k1", "k2", "k3", "k4", "k5", "mark"];
const near = (f) => new URL(f, import.meta.url).href;

/** What a value that is not sure to be set or measured for this road is, by `w` of the tiles (WHY in rst/overture_form.py). */
const WHY = { may_be_general_limit: "may only be the state’s general limit", general_limit: "the general limit for such roads", general_limit_likely: "probably the general limit for such roads", suspected_default: "looks filled in by kind of road", doubtful: "probably wrong or old", estimated: "worked out by the agency", vehicles: "only for some vehicles", condition: "only at some times", value: "" };
const TITLES = { l: "Speed limit", v: "Traffic", t: "Trucks", s: "Surface", n: "Lanes", w: "Width" };
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`), many = (x) => Number(x).toLocaleString("en-US");
/** One value as its agency has it: the number for a sign, the words, and what else there is to know. */
const value = (x) => {
  if (x.kind === "l") return [`${x.v} ${x.u}`, x.v1 && !x.w && "looks filled in or modeled", WHY[x.w], x.a, x.g && x.g !== "all_vehicles" && x.g.replaceAll("_", " ")];
  if (x.kind === "v") return [`${many(x.v)} vehicles a day`, x.v1 && "filled in or modeled", x.e && "estimated by the agency", x.k && `counted in ${x.k}`, x.o && "from a count over five years old"];
  if (x.kind === "t") return [[x.t !== undefined && `${many(x.t)} single-unit trucks a day`, x.m !== undefined && `${many(x.m)} trucks with trailers a day`, x.p !== undefined && `${x.p}% of all vehicles`].filter(Boolean).join(", "), x.t1 && "looks like a fixed share of all traffic"];
  if (x.kind === "s") return [x.f.replaceAll("_", " "), x.f1 && "the same on nearly every road of its kind"];
  if (x.kind === "n") return [`${x.l} lane${x.l === 1 ? "" : "s"}`, x.l1 && "the same on nearly every road of its kind"];
  return [`${x.w} ${x.u}`, x.h, x.w1 && "the same on nearly every road of its kind"];
};
const heading = (way) => `heading ${["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][Math.round(way / 45) % 8]}`;
/** The panel of a tapped road: every agency's value beside the others', in the order of their distance from the tap, the kind that the switch shows first. */
const panel = (found, show) => {
  const kinds = Object.keys(TITLES).filter((k) => found.says.some((x) => x.kind === k)).sort((a, b) => (b === show) - (a === show));
  const said = new Set(), agency = (name) => { const short = name.match(/\(([A-Z]{2,}[\w-]*)\)$/); if (short && said.has(name)) return short[1]; said.add(name); return name; }; // the long name once
  const one = (x) => {
    const [words, ...more] = value(x), link = document.getElementById(x.source.id) ? `#${x.source.id}` : x.source.page, soft = x[`${{ l: "v", v: "v", t: "t", s: "f", n: "l", w: "w" }[x.kind]}1`] || x.w && x.kind === "l";
    const sign = x.kind === "l" ? `<svg class="sign" viewBox="0 0 64 64" aria-hidden="true" style="--p:104"><use href="#${x.u === "mph" ? "plate" : "ring"}${soft ? "-d" : ""}"/><text x="32" y="39.5">${esc(x.v)}</text></svg>` : "";
    const about = [x.point && `at a bridge${x.x ? ` over ${esc(x.x)}` : ""}`, x.heading != null && "lvt".includes(x.kind) && heading(x.heading), ...more.filter(Boolean).map(esc), x.y, x.source.license && `<a href="${esc(x.source.terms)}">${esc(x.source.license)}</a>`].filter(Boolean).join(", ");
    return `<li${soft ? ' class="soft-value"' : ""}>${sign}<div><b>${esc(words)}</b> <a href="${esc(link)}">${esc(agency(x.source.publisher))}</a> <small>${about}</small></div></li>`;
  };
  const title = found.name || found.ref || "This road", second = found.name && found.ref ? ` <small>${esc(found.ref)}</small>` : "";
  return `<h2 class="where">${esc(title)}${second}</h2>${kinds.map((k) => `<h3>${TITLES[k]}</h3><ul class="says${k === "l" ? " by-sign" : ""}">${found.says.filter((x) => x.kind === k).map(one).join("")}</ul>`).join("")}${kinds.length ? "" : `<p>${esc(found.from.join(" and "))} ${found.from.length > 1 ? "have" : "has"} this road, but no value for it here.</p>`}`;
};

/** OpenStreetMap wants its credit seen without a tap. It may fold on the first use of the map or after five seconds in view, behind a button that brings it back: see the Attribution Guidelines of the OpenStreetMap Foundation. */
export const credited = (box, map) => {
  const credit = box.querySelector(".credit"), more = box.querySelector(".credit-more"), fold = (away) => { if (away && credit.matches(":hover, :focus-within")) return; credit.hidden = away; more.setAttribute("aria-expanded", !away); };
  more.addEventListener("click", () => fold(!credit.hidden));
  map.on("movestart", (e) => { if (e.originalEvent) fold(true); }); map.on("click", () => fold(true)); box.querySelector(".zoom").addEventListener("click", () => fold(true));
  let clock = 0; new IntersectionObserver(([e], seen) => { clearTimeout(clock); if (e.isIntersecting) clock = setTimeout(() => { seen.disconnect(); fold(true); }, 5000); }, { threshold: 1 }).observe(credit);
};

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

export async function mount(box, { tiles, open, show, roads, pick, square, streets = "", view = null, combined = "", road = () => {}, moved = () => {}, near: close = () => {} }) {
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
  let key = "", spot = null, tap = null, pin = null, clicked = false, sized = box.clientWidth > 0, map;
  try {
    map = await coverageMap(canvas, {
      show, roads, tiles, data: near("coverage/coverage.json"), streets, view,
      tapped: (found, at) => { tap = found; road(found ? panel(found, show) : "", at); },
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
  box.insertAdjacentHTML("beforeend", '<div class="zoom"><button type="button" aria-label="Zoom in">+</button><button type="button" aria-label="Zoom out">−</button><button type="button">World</button></div><p class="credit">© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>, <a href="https://docs.overturemaps.org/attribution/">Overture Maps Foundation</a> · <a href="credits.html#map-credits">All sources and licenses</a></p><button type="button" class="credit-more" aria-label="Map credits" aria-expanded="true"><i>i</i></button>');
  box.querySelectorAll(".zoom button").forEach((b, i) => b.addEventListener("click", () => { if (i < 2) map.zoom(i ? 2 : 0.5); else if (key) pick(null); else map.home(); }));

  credited(box, inner);

  /** The height of the key of the squares where it lies on the map: a place that is gone to stands above it. Also while the key of single roads stands in its stead, or the same address would lead to another view from near than from afar. */
  const foot = () => {
    const keys = box.parentNode.querySelector(".shades"), all = box.closest(".atlas"), near = all.classList.contains("single");
    all.classList.remove("single"); const high = keys && getComputedStyle(keys).position === "absolute" ? keys.offsetHeight : 0; all.classList.toggle("single", near); return high;
  };
  const lift = (bottom) => inner.setPadding({ top: 0, left: 0, right: 0, bottom });

  /** From near the key names what single roads look like, and the map can be read out from its middle with Enter. */
  const key2 = streets && box.parentNode.querySelector(".shades"), atlas = box.closest(".atlas");
  if (key2) {
    key2.insertAdjacentHTML("afterend", '<ul class="shades of-roads" aria-label="Key: single roads"><li><i class="line"></i>agency data here</li><li><i class="line bare"></i>nothing yet</li><li><i class="line filled"></i>only filled-in or modeled</li></ul>');
    let was = null;
    const look = () => { atlas.classList.toggle("single", map.near(11)); const on = map.near(); if (on !== was) close(was = on); }; // the squares are gone before a tap means a road
    inner.on("zoom", look); inner.on("idle", look);
    inner.on("moveend", () => { const [z, lat, lng] = map.where(); moved(`${Math.round(z * 100) / 100}/${lat.toFixed(5)}/${lng.toFixed(5)}`, z >= 9); });
    box.insertAdjacentHTML("beforeend", '<i class="middle" aria-hidden="true"></i>');
    frame.addEventListener("keydown", (e) => { if (e.key === "Enter" && map.near()) { const [, lat, lng] = map.where(); map.tap([lat, lng]); } });
  }

  const take = combined && streets ? (await import("./view-download.js")).button(box, inner, { list: combined, near: () => map.near(11), show: () => show }) : () => {};

  return {
    detailed: true, facts: map.data, tap: map.tap, untap() { tap = null; map.untap(); }, panel: () => tap && panel(tap, show),
    pin(at) { // the place that was searched for. A tap goes through it
      pin?.remove(); pin = null; if (!at) return;
      const mark = Object.assign(document.createElement("i"), { className: "pin", innerHTML: '<svg viewBox="0 0 24 32"><use href="#pin"/></svg>' }); mark.setAttribute("aria-hidden", "true");
      pin = new maplibregl.Marker({ element: mark, anchor: "bottom" }).setLngLat([at[1], at[0]]).addTo(inner);
    },
    look(v, glide) { if (v) { lift(key ? foot() : 0); map.look(v, glide); } else if (map.where()[0] >= 9) map.select(key); }, // Back, and an address
    show(a) { if (a !== show) { show = a; map.paint(a); take(); } },
    roads(r) { if (r !== roads) { roads = r; map.roads(r); } },
    select(k) {
      const late = !sized && box.clientWidth > 0; // built while another view was open: the place has not been fitted to the box yet
      if (k === key && !late) return;
      const was = { center: inner.getCenter(), zoom: inner.getZoom() }, b = map.data.places[k]?.box, stay = clicked && b && was.zoom >= inner.cameraForBounds([[b[0], b[1]], [b[2], b[3]]]).zoom;
      if (late || box.clientWidth !== frame.clientWidth) inner.resize(); // the figures of a chosen place stand beside the map, which gets narrower
      lift(b && !stay ? foot() : 0);
      key = k; clicked = false; sized ||= late;
      map.select(k, late);
      if (stay) { inner.stop(); inner.jumpTo(was); } // whoever looks at a street does not want to be taken back to the whole state
    } };
}
