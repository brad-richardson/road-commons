/* The coverage map as a module: a zoomable map of the share of Overture's road km beside which we hold a real value.

  import { coverageMap, say } from "./coverage-map.js";
  const map = await coverageMap(box, { pick, over, square, tiles: "coverage.pmtiles", data: "coverage.json" });

It offers what the stand-in RC.drawMap offers, so that one can take the place of the other:
  map.paint(show)      "l" limits, "v" volumes, "t" trucks, "n" lanes, "s" surface. map.shown lists the ones worth a switch
  map.select(key, now) flies to a country ("DE") or a US state ("US-FL") and outlines it; "" goes back to the world. now: without the flight
  map.zoom(f)          f under 1 zooms in, over 1 zooms out, as in the stand-in. map.home(), map.restyle(), map.remove()
  pick(key)            a country or state was clicked, "" for the chosen one or the sea. From afar the United States is one country
  over(key, event)     the pointer is above a place, "" when it leaves
and beyond that:
  map.roads("a" | "m") all roads or main roads only
  map.lines(true)      the roads themselves instead of squares from zoom 9, where data.roads names a file (a trial)
  square(s)            the square under the click, before pick(): { wide, numbers } with km; say(s.numbers, show, roads) puts it in words. null for none
  map.data             coverage.json: world and places, each with km by field

A trial that is off unless the option compare names a file ("overture.json", with overture.pmtiles beside it): our speed limits beside those of OpenStreetMap, as Overture has them.
  map.paint("c")       colors each square by its longest part of four: a limit in both, only in ours, only in OpenStreetMap, in neither
  map.compared         its numbers, apart from map.data: { release, world, places }, for say(numbers, "c", roads)
It is not in map.shown, and its km are in none of our totals. Its colors: --c-both, --c-ours, --c-theirs, and --k0 for neither. The data is under the ODbL and needs "© OpenStreetMap contributors" beside the map.

It throws when the browser has no WebGL, before it touches the box: catch that and keep the stand-in.
Colors come from the CSS variables of the box, read again when the color scheme changes: --sea, --land, --edge, --ink, --bg, --k0 (or --track), --k1 to --k5, --mark, --pick.
Beside this file: lib/ (MapLibre, pmtiles.js), and its style sheet lib/maplibre-gl.css in the page. Nothing is asked from other servers. The tiles may lie on another address that answers range requests and allows this site (CORS).
Fields, in km here and in tenths of a km in the tiles: a and m are all and main roads. An attribute's letter with a or m is the real value, with x or y the filled-in one.
In the comparison b, o and e with a or m are both, only ours and only theirs (e for elsewhere), f only a filled-in value of ours; k and q, for places, are the km where two values were compared and where they were equal. */
import * as maplibregl from "./lib/maplibre-gl.mjs";

const NAMES = { l: "speed limits", v: "traffic volumes", t: "truck volumes", n: "number of lanes", s: "road surface", w: "road width" };
const FILLED = { l: "looks like a default or comes from a model", v: "comes from a model or stands for a whole group of roads", t: "looks like a fixed share of all traffic", n: "is one default for a whole file", s: "is one default for a whole file", w: "is one default for a whole file" };
const STEPS = [0.01, 0.1, 0.3, 0.6], DEEP = 7, DEEPEST = 6, STATES_FROM = 3.2, FILL = { a: "x", m: "y" };
const WORLD = [[-168, -54], [179, 76]];

const num = (x) => (x < 10 ? Math.round(x * 10) / 10 : Math.round(x)).toLocaleString("en-US");
const share = (a, b) => { const p = (100 * a) / b; return p < 0.1 ? "under 0.1%" : p > 99.5 && p < 99.99 ? "over 99%" : `${p < 10 ? Math.round(p * 10) / 10 : Math.round(p)}%`; };
const compared = (n, r) => {
  const road = n[r] ?? 0, [both, ours, theirs, fill] = ["b", "o", "e", "f"].map((k) => n[k + r] ?? 0), any = both + ours + theirs, km = n[`k${r}`] ?? 0;
  if (!any) return `${num(road)} km of ${r === "m" ? "main roads" : "road"}, none with a speed limit in our data or in OpenStreetMap.`;
  const parts = [[both, "in both"], [ours, "only in our data"], [theirs, "only in OpenStreetMap"], [Math.max(0, road - any), "in neither"]].filter(([x]) => x >= 0.05).map(([x, t]) => `${share(x, road)} ${t}`);
  return `${num(road)} km of ${r === "m" ? "main roads" : "road"}. Speed limits: ${parts.join(", ")}.` + (km >= 100 ? ` Where both have one, it is the same on about ${Math.round((100 * (n[`q${r}`] ?? 0)) / km)}%.` : "") + (fill >= 0.05 ? ` On ${num(fill)} km with neither, we hold a value that ${FILLED.l}.` : "");
};
/** What a set of numbers says, in plain words. */
export function say(numbers, show = "l", roads = "a") {
  const road = numbers[roads] ?? 0, km = numbers[show + roads] ?? 0, fill = numbers[show + FILL[roads]] ?? 0, name = NAMES[show];
  if (!road) return `No ${roads === "m" ? "main " : ""}roads in Overture here.`;
  if (show === "c") return compared(numbers, roads);
  return `${num(road)} km of ${roads === "m" ? "main roads" : "road"}. ` + (km ? `${name[0].toUpperCase()}${name.slice(1)} on ${num(km)} km, ${share(km, road)}.` : `No open ${name} yet.`) + (fill >= 0.05 ? ` On ${num(fill)} km ${km ? "more " : ""}the value ${FILLED[show]}.` : "");
}

const script = (src) => new Promise((good, bad) => { const s = Object.assign(document.createElement("script"), { src, onload: good, onerror: () => bad(new Error(`${src} did not load`)) }); document.head.append(s); });

export async function coverageMap(box, { pick = () => {}, over = () => {}, square = () => {}, labels = true, show = "l", roads = "a", tiles = "coverage.pmtiles", data = "coverage.json", compare = "" } = {}) {
  if (!document.createElement("canvas").getContext("webgl2")) throw new Error("The coverage map needs WebGL");
  const at = (f) => new URL(f, document.baseURI).href, css = getComputedStyle(box);
  if (!globalThis.pmtiles) await script(new URL("./lib/pmtiles.js", import.meta.url).href);
  const answer = await fetch(at(data));
  if (!answer.ok) throw new Error(`${data}: ${answer.status}`);
  const other = compare && (await fetch(at(compare))); // a missing trial does not stop the map
  const theirs = other?.ok ? await other.json() : null, facts = await answer.json(), font = css.fontFamily.split(",")[0].replace(/["']/g, "").trim();
  await document.fonts?.load(`13px "${font}"`).catch(() => {});
  const color = (...names) => { for (const n of names) { const v = css.getPropertyValue(`--${n}`).trim(); if (v) return v; } return "#888"; };
  let key = "", lines = false, ring = null;

  const get = (k) => ["coalesce", ["get", k], 0], here = () => [">", get(roads), 0];
  const shade = () => ["case", ["<=", get(show + roads), 0], color("k0", "track"), ["step", ["/", get(show + roads), ["max", get(roads), 1]], color("k1"), ...STEPS.flatMap((s, i) => [s, color(`k${i + 2}`)])]];
  const longest = () => { // of both, only ours, only theirs and neither, the one with the most km
    const [b, o, e] = ["b", "o", "e"].map((k) => get(k + roads)), none = ["-", get(roads), ["+", b, o, e]];
    return ["case", [">=", none, ["max", b, o, e]], color("k0", "track"), [">=", b, ["max", o, e]], color("c-both"), [">=", o, e], color("c-ours"), color("c-theirs")];
  };
  const versus = () => theirs && show === "c", seen = (on) => (on ? "visible" : "none");
  const onlyFilled = () => ["all", here(), ["<=", get(show + roads), 0], [">", get(show + FILL[roads]), 0]];
  const fade = () => (lines ? ["step", ["zoom"], 1, 9, 0] : 1), COARSE = ["interpolate", ["linear"], ["zoom"], 8, 1, 10, 0.3]; // the outlines are too coarse for city scales
  const chosen = () => ["==", ["get", "k"], key || "-"];
  const outline = () => ({ type: "FeatureCollection", features: ring ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: ring } }] : [] });
  const inTiles = (id, type, layer, rest) => ({ id, type, source: "tiles", "source-layer": layer, ...rest });
  // the trial of single roads: c holds one bit per attribute, 1 limits, 2 volumes; m marks main roads
  const covered = () => ["==", ["%", ["floor", ["/", ["get", "c"], show === "l" ? 1 : 2]], 2], 1], single = (on) => ["all", on ? covered() : ["!", covered()], roads === "m" ? ["==", ["get", "m"], 1] : ["literal", true]];
  const road = (id, on, c) => ({ id, type: "line", source: "roads", "source-layer": "roads", minzoom: 9, filter: single(on), layout: { visibility: seen(lines && !versus()), "line-cap": "round" }, paint: { "line-color": c, "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 9, ["case", ["==", ["get", "m"], 1], 1.4, 0.5], 14, ["case", ["==", ["get", "m"], 1], 5, 2.5]] } });
  const style = () => ({
    version: 8,
    sources: { tiles: { type: "vector", url: `pmtiles://${at(tiles)}` }, square: { type: "geojson", data: outline() }, ...(theirs && { theirs: { type: "vector", url: `pmtiles://${at(compare).replace(/json$/, "pmtiles")}` } }), ...(facts.roads && { roads: { type: "vector", url: `pmtiles://${new URL(facts.roads.file, at(tiles))}` } }) },
    layers: [
      { id: "sea", type: "background", paint: { "background-color": color("sea", "bg") } },
      inTiles("land", "fill", "land", { paint: { "fill-color": color("land", "band"), "fill-opacity": COARSE } }),
      inTiles("squares", "fill", "squares", { filter: here(), layout: { visibility: seen(!versus()) }, paint: { "fill-color": shade(), "fill-antialias": false, "fill-opacity": fade() } }),
      inTiles("filled", "fill", "squares", { filter: onlyFilled(), layout: { visibility: seen(!versus()) }, paint: { "fill-pattern": "hatch", "fill-antialias": false, "fill-opacity": fade() } }),
      ...(theirs ? [{ id: "versus", type: "fill", source: "theirs", "source-layer": "squares", filter: here(), layout: { visibility: seen(versus()) }, paint: { "fill-color": longest(), "fill-antialias": false } }] : []),
      ...(facts.roads ? [road("road-open", false, color("mark")), road("road-covered", true, color("k3"))] : []),
      inTiles("places", "fill", "places", { paint: { "fill-color": "#000", "fill-opacity": 0 } }), // only to find what is under the pointer
      inTiles("states", "line", "states", { paint: { "line-color": color("edge", "ink"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.25, 5, 0.8], "line-opacity": COARSE } }),
      inTiles("borders", "line", "borders", { paint: { "line-color": color("edge", "ink"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 5, 1.4], "line-opacity": COARSE } }),
      inTiles("chosen", "line", "places", { filter: chosen(), layout: { "line-join": "round" }, paint: { "line-color": color("pick", "ink"), "line-width": 2.25 } }),
      { id: "square", type: "line", source: "square", paint: { "line-color": color("pick", "ink"), "line-width": 2 } },
      ...(labels ? [inTiles("towns", "symbol", "towns", { minzoom: 3, filter: ["<=", ["get", "rank"], ["-", ["zoom"], 1]], layout: { "text-field": ["get", "name"], "text-font": [font], "text-size": 13 }, paint: { "text-color": color("ink"), "text-halo-color": color("bg"), "text-halo-width": 1.5 } })] : []),
    ],
  });
  const hatch = () => {
    const c = Object.assign(document.createElement("canvas"), { width: 16, height: 16 }), g = c.getContext("2d"); g.fillStyle = color("k0", "track"); g.fillRect(0, 0, 16, 16); g.strokeStyle = color("mark"); g.lineWidth = 2;
    for (const o of [-16, 0, 16]) { g.beginPath(); g.moveTo(o - 2, 18); g.lineTo(o + 18, -2); g.stroke(); }
    return g.getImageData(0, 0, 16, 16);
  };

  maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tile);
  const map = new maplibregl.Map({ container: box, style: style(), bounds: WORLD, minZoom: -1, maxZoom: facts.roads ? 15 : 12, renderWorldCopies: false, dragRotate: false, pitchWithRotate: false, attributionControl: false });
  map.touchZoomRotate.disableRotation(); map.keyboard.disableRotation();
  map.on("style.load", () => { if (!map.hasImage("hatch")) map.addImage("hatch", hatch(), { pixelRatio: 2 }); });
  const loaded = new Promise((good) => map.once("load", good));

  const place = (point) => { // the United States is one country from afar, and its states from near
    const found = map.queryRenderedFeatures(point, { layers: ["places"] }).map((f) => f.properties.k), near = map.getZoom() >= STATES_FROM;
    return (near && found.find((k) => k.startsWith("US-"))) || found.find((k) => !k.startsWith("US-")) || "";
  };
  const under = ({ point, lngLat }) => {
    const [f] = map.queryRenderedFeatures(point, { layers: [versus() ? "versus" : "squares"] });
    if (!f) { ring = null; return null; }
    const n = 2 ** (Math.min(Math.max(Math.floor(map.getZoom()), 0), DEEPEST) + DEEP), lat = (y) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * 180) / Math.PI, lon = (x) => (x / n) * 360 - 180;
    const x = Math.floor(((lngLat.lng + 180) / 360) * n), y = Math.floor(((1 - Math.asinh(Math.tan((lngLat.lat * Math.PI) / 180)) / Math.PI) / 2) * n);
    ring = [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]].map(([a, b]) => [lon(a), lat(b)]);
    return { wide: (40075 / n) * Math.cos((lat(y + 0.5) * Math.PI) / 180), numbers: Object.fromEntries(Object.entries(f.properties).map(([k, v]) => [k, v / 10])) };
  };
  map.on("click", (e) => { square(under(e)); map.getSource("square")?.setData(outline()); const k = place(e.point); pick(k === key ? "" : k); });
  let last = "";
  map.on("mousemove", (e) => { const k = place(e.point); map.getCanvas().style.cursor = k ? "pointer" : ""; if (k || last) over(k, e.originalEvent); last = k; });
  map.on("mouseout", () => { last = ""; over(""); });

  const draw = () => {
    if (!map.getLayer("squares")) { map.once("style.load", draw); return; }
    map.setPaintProperty("squares", "fill-color", shade()); map.setFilter("squares", here()); map.setFilter("filled", onlyFilled()); map.setFilter("chosen", chosen());
    for (const l of ["squares", "filled"]) { map.setPaintProperty(l, "fill-opacity", fade()); map.setLayoutProperty(l, "visibility", seen(!versus())); }
    if (theirs) { map.setLayoutProperty("versus", "visibility", seen(versus())); map.setPaintProperty("versus", "fill-color", longest()); map.setFilter("versus", here()); }
    if (facts.roads) for (const [l, on] of [["road-open", false], ["road-covered", true]]) { map.setFilter(l, single(on)); map.setLayoutProperty(l, "visibility", seen(lines && !versus())); }
    const from = versus() ? theirs : facts, p = from.places[key] ?? from.world;
    map.getCanvas().setAttribute("aria-label", `Map of ${versus() ? "where our data and OpenStreetMap have speed limits" : `the share of road length with open ${NAMES[show]}`}. ${facts.places[key]?.name ?? "World"}: ${say(p, show, roads)}`);
  };
  const restyle = () => map.setStyle(style(), { diff: false }), dark = matchMedia("(prefers-color-scheme: dark)");
  dark.addEventListener("change", restyle);
  const fly = (to, now, most = 9) => map.fitBounds(to, { padding: Math.min(box.clientWidth, box.clientHeight) * 0.06, maxZoom: most, animate: !now && !matchMedia("(prefers-reduced-motion: reduce)").matches, duration: 700 });
  draw(); await loaded;
  return {
    data: facts, shown: facts.shown, compared: theirs, map, restyle,
    paint(what) { show = what; draw(); },
    roads(what) { roads = what; draw(); },
    lines(on) { lines = !!on; draw(); },
    select(k, now) { key = facts.places[k] ? k : ""; draw(); const b = facts.places[key]?.box; fly(b ? [[b[0], b[1]], [b[2], b[3]]] : WORLD, now); },
    zoom(f) { map.zoomTo(map.getZoom() - Math.log2(f)); },
    home() { fly(WORLD); },
    remove() { dark.removeEventListener("change", restyle); map.remove(); },
  };
}
