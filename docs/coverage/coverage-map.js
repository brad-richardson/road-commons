/* The coverage map as a module: a zoomable map of the share of Overture's road km beside which we hold a real value.

  import { coverageMap, say } from "./coverage-map.js";
  const map = await coverageMap(box, { pick, over, square, tiles: "coverage.pmtiles", data: "coverage.json" });

It offers what the stand-in RC.drawMap offers, so that one can take the place of the other:
  map.paint(show)      "l" limits, "v" volumes, "t" trucks, "n" lanes, "s" surface, "u" any of them. map.shown lists the ones worth a switch
  map.select(key, now) flies to a country ("DE") or a US state ("US-FL"), outlines it and fades the squares without a road in it; "" goes back to the world. now: without the flight
  map.zoom(f)          f under 1 zooms in, over 1 zooms out, as in the stand-in. map.home(), map.restyle(), map.remove()
  pick(key)            a country or state was clicked, "" for the chosen one or the sea. From afar the United States is one country
  over(key, event)     the pointer is above a place, "" when it leaves
  streets              the address of streets.json: from near, single roads take the place of the squares (streets.js, street_map/README.md in the repo). Without it nothing of that is loaded and the map ends at zoom 12
  view                 where to begin: [zoom, latitude, longitude]. map.look(view) goes there, map.where() says it
  tapped(found, at)    a road was tapped, from near: what streets.js found, or null, and the place [latitude, longitude]. map.tap(at) does the same from outside, map.untap() takes the mark off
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
The squares are 1 to 2 pixels wide up to zoom 6. A picked square is larger, 4 to 8 pixels, so that a finger finds it and its outline can be seen; from zoom 7 it is the square that is drawn.
Colors come from the CSS variables of the box, read again when the color scheme changes: --sea, --land, --edge, --ink, --bg, --k0 (or --track), --k1 to --k5, --mark, --pick.
Beside this file: lib/ (MapLibre, pmtiles.js), and its style sheet lib/maplibre-gl.css in the page. Nothing is asked from other servers. The tiles may lie on another address that answers range requests and allows this site (CORS).
What the tiles hold is in coverage_map/pyramid.py. Fields: a and m are all and main roads. An attribute's letter with a or m is the real value, with x or y the filled-in one. u is a value of any attribute, also of truck volumes and road width: a road with several counts once. An older file does not have it, and then map.shown does not either.
In the comparison b, o and e with a or m are both, only ours and only theirs (e for elsewhere), f only a filled-in value of ours; k and q, for places, are the km where two values were compared and where they were equal. */
import * as maplibregl from "./lib/maplibre-gl.mjs";

const NAMES = { l: "speed limits", v: "traffic volumes", t: "truck volumes", n: "number of lanes", s: "road surface", w: "road width", u: "data of any kind" };
const FILLED = { l: "looks like a default or comes from a model", v: "comes from a model or stands for a whole group of roads", t: "looks like a fixed share of all traffic", n: "is the same on nearly every road of its kind", s: "is the same on nearly every road of its kind", w: "is the same on nearly every road of its kind", u: "looks filled in or comes from a model" };
const FINEST = 14, FINE = 9, SMALL = 5, COLORS_AT = 8, NUMBERS_AT = 12; // as in pyramid.py: the smallest square, squares in a tile of colors and in one of numbers (powers of 2), and the zooms where these tiles lie
const FIELDS = ["a", "m", ...["l", "v", "t", "n", "s", "w", "u"].flatMap((l) => ["a", "m", "x", "y"].map((k) => l + k))], CODED = ["l", "v", "t", "n", "s"], ANY = 32; // where the bits of "u" begin: they stand in bytes of their own, after the words of 32 bits
const CUT = 9; // from this zoom squares end at the coast. Before it small islands would lose their color, Okinawa's and Lofoten's from afar and the Florida Keys still at zoom 8; from it the steps of the squares hide the coast
const FADED = 0.3, PALE = 0.25; // how strong the squares outside a picked place are drawn, and those behind the main roads
const PALE_SQUARES = "soft"; // the one switch for the squares in nearly empty country, seen from afar: "off", "soft" or "strong"
const LITTLE = 2, FAINT = { off: 1, soft: 0.35, strong: 0.12 }[PALE_SQUARES], FAINT_UNTIL = [4.5, 6.5]; // from afar squares in nearly empty country are drawn this faint, or one highway through Alaska looks like a city: from which of the 3 steps of EMPTY in outlines.py on, how strong, and between which zooms they get their full color. Far paler than any share, so that it is not read as one
const GUIDES = 7, STREETS = 8, THIRD = 10, LOCAL = 11, SINGLE = 12, EXACT = 14, NEAREST = 17; // with single roads: the zooms where motorways are drawn over the squares to see where one is, where the main roads show, where the third kind of them comes, and the squares step back in a place whose agencies do not say which roads are the main ones (late in streets.json), where the local streets do (FROM_ZOOM in street_map/shapes.py), where a tap means a road and not a square, where their shapes are the finest, and the end
const DEEP = 7, DEEPEST = 6, OUTLINED = 7, STATES_FROM = 3.2, FILL = { a: "x", m: "y" };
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
  if (show === "u") return `${num(road)} km of ${roads === "m" ? "main roads" : "road"}. ` + (km ? `Agency data on ${num(km)} km, ${share(km, road)}.` : "No agency data here yet.") + (fill >= 0.05 ? ` On ${num(fill)} km ${km ? "more " : ""}there is only a value that ${FILLED[show]}.` : "");
  return `${num(road)} km of ${roads === "m" ? "main roads" : "road"}. ` + (km ? `${name[0].toUpperCase()}${name.slice(1)} on ${num(km)} km, ${share(km, road)}.` : `No ${name} from agencies here yet.`) + (fill >= 0.05 ? ` On ${num(fill)} km ${km ? "more " : ""}the value ${FILLED[show]}.` : "");
}

/** The squares, drawn from the tiles of colors: one texture for each tile, with the codes of all attributes, so another attribute or color scheme needs no download. */
class Squares {
  id = "squares"; type = "custom"; renderingMode = "2d"; tiles = new Map(); look = {};
  onAdd(map, gl) {
    this.map = map; this.gl = gl; for (const t of this.tiles.values()) t.texture = t.mask = t.second = null;
    const shader = (type, text) => { const s = gl.createShader(type); gl.shaderSource(s, `#version 300 es\nprecision highp float;precision highp int;precision highp usampler2D;\n${text}`); gl.compileShader(s); return s; };
    const p = (this.program = gl.createProgram());
    gl.attachShader(p, shader(gl.VERTEX_SHADER, `uniform mat4 matrix; uniform vec3 tile; uniform vec3 part; out vec2 at;
      void main() { vec2 q = vec2(gl_VertexID & 1, gl_VertexID >> 1); at = (part.xy + q * part.z) * ${2 ** FINE}.; gl_Position = matrix * vec4((tile.xy + part.xy + q * part.z) * tile.z, 0, 1); }`));
    gl.attachShader(p, shader(gl.FRAGMENT_SHADER, `uniform usampler2D codes, inside, more; uniform bool some, near, every; uniform float gone, later, faint, thin; uniform int bit, afloat; uniform vec3 colors[7]; uniform float wide, px; uniform vec2 start; in vec2 at; out vec4 color;
      vec4 one(vec2 p) {
        ivec2 i = clamp(ivec2(floor(p)), 0, ${2 ** FINE - 1}); uint word = texelFetch(codes, i, 0).r, c = (bit < ${ANY} ? word >> bit : texelFetch(more, i, 0).r >> (bit - ${ANY})) & 7u;
        if (c == 0u || afloat > 0 && (c == 1u || (word >> afloat & 1u) == 0u)) return vec4(0); // above the sea: only squares with a value of ours, and with the bit that is asked for
        uint where = some || near ? texelFetch(inside, i, 0).r : 1u; float full = some && (where & 1u) == 0u ? ${FADED} : 1.; // outside the picked place
        float back = (where & 4u) > 0u ? later : gone; // a place without main roads in this view: its squares stay until more roads come
        if (near && ((where & 2u) > 0u || every && c != 1u)) full *= back; // single roads are drawn here instead
        else if (near && every) full *= max(back, ${PALE}); // roads without anything of ours, in a place where that is most of them: no lines take the place of these squares
        if (faint < 1. && !(some && (where & 1u) > 0u) && texelFetch(more, i, 0).r >> 6 >= ${LITTLE}u) full *= afloat > 0 ? thin : faint; // little road around; a picked place is looked at closely, and keeps its colors
        if (c < 7u) return vec4(colors[c - 1u], 1) * full;
        vec2 q = start + p * wide; float s = abs(mod(q.x + q.y, 8. * px) - 4. * px) / 1.414; // the hatch: a line one pixel wide in every eight, fixed to the map
        return vec4(mix(colors[0], colors[6], clamp(px * .5 + .5 - s, 0., 1.)), 1) * full;
      }
      void main() { vec2 d = vec2(.25 / wide, 0); color = (one(at + d.xx) + one(at - d.xx) + one(at + vec2(d.x, -d.x)) + one(at + vec2(-d.x, d.x))) * .25; }`)); // four places in each pixel, so that squares of 1.5 pixels do not come out as 1 and 2
    gl.linkProgram(p); this.at = Object.fromEntries(["matrix", "tile", "part", "codes", "inside", "more", "some", "near", "every", "gone", "later", "faint", "thin", "bit", "afloat", "colors", "wide", "px", "start"].map((n) => [n, gl.getUniformLocation(p, n)])); this.shape = gl.createVertexArray();
  }
  onRemove(map, gl) { for (const t of this.tiles.values()) { gl.deleteTexture(t.texture); gl.deleteTexture(t.mask); gl.deleteTexture(t.second); t.texture = t.mask = t.second = null; } gl.deleteProgram(this.program); gl.deleteVertexArray(this.shape); }
  /** The tiles in view, now or at the end of a flight: [z, x, y]. */
  view({ zoom, center } = { zoom: this.map.getZoom(), center: this.map.getCenter() }) {
    const z = Math.min(Math.max(Math.floor(zoom), 0), FINEST - FINE), n = 2 ** z, { clientWidth, clientHeight } = this.map.getCanvas(), out = [], [x, y] = tileAt(maplibregl.LngLat.convert(center), n);
    const [w, h] = [clientWidth, clientHeight].map((v) => v / 1024 / 2 ** (zoom - z)), cut = (v) => Math.min(Math.max(Math.floor(v), 0), n - 1);
    for (let j = cut(y - h); j <= cut(y + h); j++) for (let i = cut(x - w); i <= cut(x + w); i++) out.push([z, i, j]);
    return out;
  }
  /** Before a flight: gets the tiles of its end, and none of those on the way. */
  fly(end) { for (const t of this.view(end)) { const got = this.load(...t); if (this.look.key) this.places(got); } this.flying = true; this.map.once("moveend", () => { this.flying = false; this.map.triggerRepaint(); }); }
  load(z, x, y) {
    const key = `${z}/${x}/${y}`; let t = this.tiles.get(key);
    if (t) { this.tiles.delete(key); this.tiles.set(key, t); return t; } // the order says which was used last
    this.tiles.set(key, (t = { z, x, y }));
    t.ready = this.file.getZxy(z + COLORS_AT, x, y).then((r) => { if (!r && !z) throw new Error("The file has no tiles of colors"); t.words = r ? new Uint32Array(r.data, 0, 4 ** FINE) : null; t.more = r && r.data.byteLength > 4 * 4 ** FINE ? new Uint8Array(r.data, 4 * 4 ** FINE) : null; t.done = true; this.map?.triggerRepaint(); }, (e) => { this.tiles.delete(key); throw e; });
    t.ready.catch(() => {});
    if (this.tiles.size > 60) for (const [k, o] of this.tiles) if (o.z && o.done) { this.gl?.deleteTexture(o.texture); this.gl?.deleteTexture(o.mask); this.gl?.deleteTexture(o.second); this.tiles.delete(k); break; }
    return t;
  }
  /** Asks for the places of the squares of a tile, once. Until they are there, and if they do not come, nothing is faded. */
  places(t) {
    t.places ??= this.file.getZxy(t.z + COLORS_AT, t.x + 2 ** t.z, t.y).then((r) => { if (r) { t.of = new Uint16Array(r.data, 0, 4 ** FINE); t.lines = new TextDecoder().decode(r.data.slice(2 * 4 ** FINE)).split("\n").map((l) => l.split(" ")); this.map?.triggerRepaint(); } }, () => { t.places = null; });
  }
  has(z, x, y) { const t = this.tiles.get(`${z}/${x}/${y}`); return t?.done ? t : null; }
  /** Is there a road in this square, as far as the tiles that are here can say? Its zoom is z. */
  road(z, x, y, roads) {
    for (const t of [...this.tiles.values()].filter((t) => t.words && t.z + FINE >= z).sort((a, b) => a.z - b.z)) {
      const more = t.z + FINE - z, n = 2 ** more, X = x * n - t.x * 2 ** FINE, Y = y * n - t.y * 2 ** FINE, bit = roads === "m" ? 3 : 0;
      if (X < 0 || Y < 0 || X >= 2 ** FINE || Y >= 2 ** FINE) continue;
      for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) if ((t.words[(Y + j) * 2 ** FINE + X + i] >> bit) & 7) return true;
      return false;
    }
    return true;
  }
  render(gl, { defaultProjectionData }, afloat = 0) {
    const { colors, bit, until, key, street, late } = this.look, zoom = this.map.getZoom(), close = !!street && zoom > STREETS, part = (from, to) => Math.max(0, Math.min(1, (zoom - from) / (to - from))), back = (from) => 1 - (afloat ? 1 : 1 - PALE) * part(from, from + 0.5) - (afloat ? 0 : PALE) * part(LOCAL, LOCAL + 0.5), gone = back(STREETS), later = back(THIRD), faint = FAINT + (1 - FAINT) * part(...FAINT_UNTIL); // the squares step back behind the main roads, and go when the local streets come; above the sea they go at once, for the roads themselves lie above it
    if (!colors || zoom >= until) return;
    const draw = (t, z, x, y, part) => { // part: the corner and the width of what is drawn, in parts of the tile
      if (!t.words || bit >= ANY && !t.more) return;
      const texture = (inner, format, type, data) => {
        const made = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, made);
        for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
        for (const [k, v] of [[gl.UNPACK_ALIGNMENT, 1], [gl.UNPACK_FLIP_Y_WEBGL, false], [gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false]]) gl.pixelStorei(k, v);
        gl.texImage2D(gl.TEXTURE_2D, 0, inner, 2 ** FINE, 2 ** FINE, 0, format, type, data); return made;
      };
      t.texture ??= texture(gl.R32UI, gl.RED_INTEGER, gl.UNSIGNED_INT, t.words);
      if (t.more) t.second ??= texture(gl.R8UI, gl.RED_INTEGER, gl.UNSIGNED_BYTE, t.more);
      if (key || close) this.places(t);
      if ((key || close) && t.of && (!t.mask || t.for !== key || t.near !== !!street || t.late !== late)) { const its = t.lines.map((l) => +l.includes(key) + 2 * +!!street?.places.some((k) => l.includes(k)) + 4 * +!!late?.some((k) => l.includes(k))); gl.deleteTexture(t.mask); t.mask = texture(gl.R8UI, gl.RED_INTEGER, gl.UNSIGNED_BYTE, Uint8Array.from(t.of, (i) => its[i])); t.for = key; t.near = !!street; t.late = late; }
      const mask = !!(t.mask && t.for === key), some = !!key && mask; gl.uniform1i(this.at.some, some); gl.uniform1i(this.at.near, close && mask); gl.uniform1i(this.at.every, !!street?.every); gl.uniform1f(this.at.gone, gone); gl.uniform1f(this.at.later, later); gl.uniform1f(this.at.faint, t.second ? faint : 1); gl.uniform1f(this.at.thin, (faint - FAINT) / (1 - FAINT) || 0); // thin: above the sea the squares are drawn a second time, which would make the faint ones stronger
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mask ? t.mask : t.texture); gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, t.second ?? t.texture); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t.texture);
      const dot = this.map.getPixelRatio(), size = 512 * 2 ** (zoom - z) * dot;
      gl.uniform3f(this.at.tile, x, y, 2 ** -z); gl.uniform3f(this.at.part, ...part); gl.uniform1f(this.at.px, dot); gl.uniform1f(this.at.wide, size / 2 ** FINE); gl.uniform2f(this.at.start, (x * size) % (8 * dot), (y * size) % (8 * dot));
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
    gl.useProgram(this.program); gl.bindVertexArray(this.shape); gl.activeTexture(gl.TEXTURE0); gl.uniform1i(this.at.codes, 0); gl.uniform1i(this.at.inside, 1); gl.uniform1i(this.at.more, 2);
    gl.uniformMatrix4fv(this.at.matrix, false, defaultProjectionData.mainMatrix); gl.uniform1i(this.at.bit, bit); gl.uniform1i(this.at.afloat, afloat); gl.uniform3fv(this.at.colors, colors);
    for (const [z, x, y] of this.view()) {
      if (!this.flying) this.load(z, x, y);
      let up = 0, t;
      while (up <= z && !(t = this.has(z - up, x >> up, y >> up))) up++;
      const below = up && [0, 1, 2, 3].map((k) => this.has(z + 1, 2 * x + (k & 1), 2 * y + (k >> 1)));
      if (below && below.every(Boolean)) for (const b of below) draw(b, b.z, b.x, b.y, [0, 0, 1]);
      else if (t) draw(t, t.z, t.x, t.y, [(x % 2 ** up) / 2 ** up, (y % 2 ** up) / 2 ** up, 2 ** -up]);
    }
    gl.bindVertexArray(null);
  }
}

/** Squares with a value of ours once more, above the sea and its shore line, whose two sides would cover a narrow island. From afar all that touch it: cut at the coast, small islands would lose their color. From near only bridges, causeways and narrow islands. pyramid.py's words of 32 bits have two left for this; outlines.py sets them. */
const afloat = (squares) => ({ id: "squares-afloat", type: "custom", renderingMode: "2d", render: (gl, how) => squares.render(gl, how, squares.map.getZoom() < CUT ? 31 : 30) });

/** The figures of one square of zoom z, null without a road. */
const figures = async (file, z, x, y) => {
  const r = await file.getZxy(z - SMALL + NUMBERS_AT, x >> SMALL, y >> SMALL), side = 2 ** SMALL, at = (y % side) * side + (x % side);
  if (!r) return null;
  const b = new Uint8Array(r.data), on = (i) => (b[i >> 3] >> (7 - (i & 7))) & 1, out = {};
  if (!on(at)) return null;
  let all = 0, mine = 0, i = side ** 2 / 8;
  for (let k = 0; k < side ** 2; k++) { if (k === at) mine = all; all += on(k); }
  for (const f of FIELDS) for (let k = 0; k < all; k++) { let v = 0, s = 1; for (; b[i] > 127; s *= 128) v += (b[i++] & 127) * s; v += b[i++] * s; if (k === mine && v) out[f] = v / 10; }
  return out;
};
/** A place in units of tiles, of which the world is n wide. */
const tileAt = ({ lng, lat }, n) => { const s = Math.sin((Math.min(Math.max(lat, -85.05), 85.05) * Math.PI) / 180); return [((lng + 180) / 360) * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n]; };

const script = (src) => new Promise((good, bad) => { const s = Object.assign(document.createElement("script"), { src, onload: good, onerror: () => bad(new Error(`${src} did not load`)) }); document.head.append(s); });

export async function coverageMap(box, { pick = () => {}, over = () => {}, square = () => {}, tapped = () => {}, streets = "", view = null, labels = true, show = "l", roads = "a", tiles = "coverage.pmtiles", data = "coverage.json", compare = "" } = {}) {
  if (!document.createElement("canvas").getContext("webgl2")) throw new Error("The coverage map needs WebGL");
  const at = (f) => new URL(f, document.baseURI).href, css = getComputedStyle(box);
  if (!globalThis.pmtiles) await script(new URL("./lib/pmtiles.js", import.meta.url).href);
  const answer = await fetch(at(data));
  if (!answer.ok) throw new Error(`${data}: ${answer.status}`);
  const other = compare && (await fetch(at(compare))); // a missing trial does not stop the map
  const theirs = other?.ok ? await other.json() : null, facts = await answer.json(), font = css.fontFamily.split(",")[0].replace(/["']/g, "").trim();
  await document.fonts?.load(`13px "${font}"`).catch(() => {});
  const color = (...names) => { for (const n of names) { const v = css.getPropertyValue(`--${n}`).trim(); if (v) return v; } return "#888"; };
  let key = "", lines = false, ring = null, street = null, coming = null; // street: streets.js at work, once the map is near

  const protocol = new pmtiles.Protocol(), squares = new Squares(), open = () => protocol.add((squares.file = new pmtiles.PMTiles(at(tiles)))); // the map and the squares share what they know about the file
  open(); maplibregl.addProtocol("pmtiles", protocol.tile);
  const get = (k) => ["coalesce", ["get", k], 0], here = () => [">", get(roads), 0];
  const pen = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
  const plain = (c) => { pen.fillStyle = "#888"; pen.fillStyle = c; pen.fillRect(0, 0, 1, 1); return [...pen.getImageData(0, 0, 1, 1).data].slice(0, 3).map((v) => v / 255); };
  /** What the squares show now, and in which colors. */
  const look = () => { squares.look = { key, street: street?.squares, late: street?.squares.late?.[show], bit: (show === "u" ? ANY : 6 * Math.max(CODED.indexOf(show), 0)) + (roads === "m" ? 3 : 0), until: versus() ? -9 : lines ? 9 : 99, colors: [color("k0", "track"), ...[1, 2, 3, 4, 5].map((k) => color(`k${k}`)), color("mark")].flatMap(plain) }; map.triggerRepaint(); };
  const longest = () => { // of both, only ours, only theirs and neither, the one with the most km
    const [b, o, e] = ["b", "o", "e"].map((k) => get(k + roads)), none = ["-", get(roads), ["+", b, o, e]];
    return ["case", [">=", none, ["max", b, o, e]], color("k0", "track"), [">=", b, ["max", o, e]], color("c-both"), [">=", o, e], color("c-ours"), color("c-theirs")];
  };
  const versus = () => theirs && show === "c", seen = (on) => (on ? "visible" : "none");
  const COARSE = ["interpolate", ["linear"], ["zoom"], 8, 1, 10, 0.3]; // the outlines are too coarse for city scales
  const SHORE = ["interpolate", ["linear"], ["zoom"], 11.5, 1, 12.5, 0]; // the shore is made for zoom 7: among single streets it would cut through the blocks
  const chosen = () => ["==", ["get", "k"], key || "-"];
  const outline = () => ({ type: "FeatureCollection", features: ring ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: ring } }] : [] });
  const inTiles = (id, type, layer, rest) => ({ id, type, source: "tiles", "source-layer": layer, ...rest });
  // the trial of single roads: c holds one bit per attribute, 1 limits, 2 volumes; m marks main roads
  const covered = () => ["==", ["%", ["floor", ["/", ["get", "c"], show === "l" ? 1 : 2]], 2], 1], single = (on) => ["all", on ? covered() : ["!", covered()], roads === "m" ? ["==", ["get", "m"], 1] : ["literal", true]];
  const road = (id, on, c) => ({ id, type: "line", source: "roads", "source-layer": "roads", minzoom: 9, filter: single(on), layout: { visibility: seen(lines && !versus()), "line-cap": "round" }, paint: { "line-color": c, "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 9, ["case", ["==", ["get", "m"], 1], 1.4, 0.5], 14, ["case", ["==", ["get", "m"], 1], 5, 2.5]] } });
  const style = () => ({
    version: 8,
    sources: { tiles: { type: "vector", url: `pmtiles://${at(tiles)}`, maxzoom: OUTLINED }, square: { type: "geojson", data: outline() }, ...(theirs && { theirs: { type: "vector", url: `pmtiles://${at(compare).replace(/json$/, "pmtiles")}` } }), ...(facts.roads && { roads: { type: "vector", url: `pmtiles://${new URL(facts.roads.file, at(tiles))}` } }) },
    layers: [
      { id: "land", type: "background", paint: { "background-color": color("land", "band") } },
      ...(theirs ? [{ id: "versus", type: "fill", source: "theirs", "source-layer": "squares", filter: here(), layout: { visibility: seen(versus()) }, paint: { "fill-color": longest(), "fill-antialias": false } }] : []),
      inTiles("places", "fill", "places", { paint: { "fill-color": "#000", "fill-opacity": 0 } }), // only to find what is under the pointer
      inTiles("states", "line", "states", { paint: { "line-color": color("edge", "ink"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.25, 5, 0.8], "line-opacity": COARSE } }),
      inTiles("borders", "line", "borders", { filter: ["!", ["has", "d"]], paint: { "line-color": color("edge", "ink"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 5, 1.4], "line-opacity": COARSE } }),
      inTiles("disputed", "line", "borders", { filter: ["has", "d"], paint: { "line-color": color("edge", "ink"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 5, 1.4], "line-opacity": COARSE, "line-dasharray": [2, 2] } }), // borders that Overture marks as disputed
      inTiles("chosen", "line", "places", { filter: chosen(), layout: { "line-join": "round" }, paint: { "line-color": color("pick", "ink"), "line-width": 2.25 } }),
      inTiles("sea", "fill", "sea", { paint: { "fill-color": color("sea", "bg"), "fill-antialias": false, ...(streets && { "fill-opacity": SHORE }) } }), // above the squares and borders, which end at the coast in this way
      inTiles("coast", "line", "coast", { layout: { "line-join": "round" }, paint: { "line-color": color("coast", "edge"), "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.4, 5, 0.8], ...(streets && { "line-opacity": SHORE }) } }),
      ...(facts.roads ? [road("road-open", false, color("mark")), road("road-covered", true, color("k3"))] : []),
      { id: "square", type: "line", source: "square", paint: { "line-color": color("pick", "ink"), "line-width": 2 } },
      ...(labels ? [inTiles("towns", "symbol", "towns", { minzoom: 3, filter: ["<=", ["get", "rank"], ["-", ["zoom"], 1]], layout: { "text-field": ["get", "name"], "text-font": [font], "text-size": 13 }, paint: { "text-color": color("ink"), "text-halo-color": color("bg"), "text-halo-width": 1.5 } })] : []),
    ],
  });
  const map = new maplibregl.Map({ container: box, style: style(), ...(view ? { zoom: view[0], center: [view[2], view[1]] } : { bounds: WORLD }), minZoom: -1, maxZoom: streets ? NEAREST : facts.roads ? 15 : 12, renderWorldCopies: false, dragRotate: false, pitchWithRotate: false, attributionControl: false });
  map.touchZoomRotate.disableRotation(); map.keyboard.disableRotation();
  map.on("style.load", () => { if (!map.getLayer("squares")) { map.addLayer(squares, ["versus", "places"].find((l) => map.getLayer(l))); map.addLayer(afloat(squares), "square"); } street?.add("square"); look(); });
  const loaded = new Promise((good) => map.once("load", good));

  const place = (point) => { // the United States is one country from afar, and its states from near
    const found = map.queryRenderedFeatures(point, { layers: ["places"] }).map((f) => f.properties.k).filter((k) => facts.places[k]), near = map.getZoom() >= STATES_FROM;
    return (near && found.find((k) => k.startsWith("US-"))) || found.find((k) => !k.startsWith("US-")) || "";
  };
  const under = async ({ point, lngLat }) => { // the figures of the square at a click. Its outline is there before them
    const low = Math.min(Math.max(Math.floor(map.getZoom()), 0) + DEEP, versus() ? DEEP + DEEPEST : FINEST), n = 2 ** low, [x, y] = tileAt(lngLat, n).map(Math.floor), [f] = versus() ? map.queryRenderedFeatures(point, { layers: ["versus"] }) : [];
    const lat = (v) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * v) / n))) * 180) / Math.PI, lon = (v) => (v / n) * 360 - 180, around = [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]].map(([a, b]) => [lon(a), lat(b)]);
    const mark = (on) => { ring = on ? around : null; map.getSource("square")?.setData(outline()); };
    const there = versus() ? f : x >= 0 && x < n && y >= 0 && y < n && squares.road(low, x, y, roads);
    mark(there); if (!there) return null;
    const numbers = f ? Object.fromEntries(Object.entries(f.properties).map(([k, v]) => [k, v / 10])) : await figures(squares.file, low, x, y);
    if (!numbers?.[roads]) { mark(false); return null; }
    return { wide: (40075 / n) * Math.cos((lat(y + 0.5) * Math.PI) / 180), numbers };
  };
  /** Single roads: their module and its list of files come once the map is near. */
  const closer = () => {
    if (!streets || coming || map.getZoom() < GUIDES - 0.5) return;
    coming = import("./streets.js").then((m) => m.streets(map, { list: at(streets), tiles: at(tiles), protocol: maplibregl.addProtocol, color, font, show, roads })).then((x) => { street = x; if (map.getLayer("square")) x.add("square"); look(); }).catch((e) => { console.warn(e); });
  };
  map.on("zoom", closer);
  const tap = async (lngLat) => { // true if this place has single roads, so that the tap means one of them
    if (!streets || map.getZoom() < SINGLE) return false;
    closer(); await coming;
    if (!street?.places.includes(place(map.project(lngLat))) && !street?.over(map.project(lngLat), 40)) return false; // hardly any data in this place, and none here: the square can say so
    if (map.getZoom() < EXACT) { const there = new Promise((ok) => map.once("moveend", ok)); map.easeTo({ zoom: EXACT, center: lngLat, duration: 400 }); await there; } // from farther off lines that lie on each other do not do so in the tiles, and a finger covers several roads
    const found = await street.at(lngLat, () => place(map.project(lngLat)));
    if (found === undefined) return false;
    ring = null; map.getSource("square")?.setData(outline()); tapped(found, [lngLat.lat, lngLat.lng]); return true;
  };
  let turn = 0;
  map.on("click", async (e) => {
    const mine = ++turn, k = place(e.point); let s;
    if (await tap(e.lngLat) || mine !== turn) return;
    try { s = await under(e); } catch (x) { console.warn(x); } // the figures did not come: the place can be picked all the same
    if (mine !== turn) return; // another click came first
    if (s !== undefined) square(s);
    pick(k === key ? "" : k);
  });
  let last = "";
  map.on("mousemove", (e) => { const k = place(e.point); if (map.getZoom() >= SINGLE && street && (street.places.includes(k) || street.over(e.point))) { map.getCanvas().style.cursor = street.over(e.point) ? "pointer" : ""; if (last) over(""); last = ""; return; } map.getCanvas().style.cursor = k ? "pointer" : ""; if (k || last) over(k, e.originalEvent); last = k; });
  map.on("mouseout", () => { last = ""; over(""); });

  const draw = () => {
    if (!map.getLayer("squares")) { map.once("style.load", draw); return; }
    look(); map.setFilter("chosen", chosen()); street?.paint(show, roads);
    if (theirs) { map.setLayoutProperty("versus", "visibility", seen(versus())); map.setPaintProperty("versus", "fill-color", longest()); map.setFilter("versus", here()); }
    if (facts.roads) for (const [l, on] of [["road-open", false], ["road-covered", true]]) { map.setFilter(l, single(on)); map.setLayoutProperty(l, "visibility", seen(lines && !versus())); }
    const from = versus() ? theirs : facts, p = from.places[key] ?? from.world;
    map.getCanvas().setAttribute("aria-label", `Map of ${versus() ? "where our data and OpenStreetMap have speed limits" : `the share of road length with open ${NAMES[show]}`}. ${facts.places[key]?.name ?? "World"}: ${say(p, show, roads)}`);
  };
  const restyle = () => map.setStyle(style(), { diff: false }), dark = matchMedia("(prefers-color-scheme: dark)");
  dark.addEventListener("change", restyle);
  const fly = (to, now, most = 9) => {
    const how = { padding: Math.min(box.clientWidth, box.clientHeight) * 0.06, maxZoom: most }, end = map.cameraForBounds(to, how), animate = !now && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    map.stop(); if (animate && end && map.getLayer("squares")) squares.fly(end);
    map.fitBounds(to, { ...how, animate, duration: 700 });
  };
  draw(); closer(); await loaded;
  const first = () => Promise.all([[0, 0, 0], ...squares.view()].map((t) => squares.load(...t).ready)); // that of the whole world stands in while others are on their way
  await first().catch(() => { open(); return first(); }).catch((e) => { map.remove(); throw e; }); // a second try with nothing remembered, and then the page does without this map
  return {
    data: facts, shown: facts.shown, compared: theirs, map, restyle,
    paint(what) { show = what; draw(); },
    roads(what) { roads = what; draw(); },
    lines(on) { lines = !!on; draw(); },
    select(k, now) { key = facts.places[k] ? k : ""; draw(); const b = facts.places[key]?.box; fly(b ? [[b[0], b[1]], [b[2], b[3]]] : WORLD, now); },
    zoom(f) { const zoom = Math.min(Math.max(map.getZoom() - Math.log2(f), map.getMinZoom()), map.getMaxZoom()); map.stop(); if (map.getLayer("squares")) squares.fly({ zoom, center: map.getCenter() }); map.zoomTo(zoom); },
    home() { fly(WORLD); },
    where() { const c = map.getCenter(); return [map.getZoom(), c.lat, c.lng]; },
    look([zoom, lat, lng], glide) { // glide: fly there, for a place that was searched for; the longer the way, the longer the flight, between 0.8 and 3.5 s
      const end = { zoom, center: [lng, lat] }; map.stop();
      if (!glide || matchMedia("(prefers-reduced-motion: reduce)").matches) return map.jumpTo(end);
      const a = map.project(map.getCenter()), b = map.project(end.center), far = Math.hypot(a.x - b.x, a.y - b.y) / Math.max(box.clientWidth, 1);
      if (map.getLayer("squares")) squares.fly(end);
      map.flyTo({ ...end, duration: Math.min(3500, 800 + 450 * Math.log2(1 + far) + 200 * Math.abs(zoom - map.getZoom())) });
    },
    tap: ([lat, lng]) => tap(maplibregl.LngLat.convert([lng, lat])), untap() { street?.mark(null); }, near(from = SINGLE) { return !!street && map.getZoom() >= from && (["", ...street.places].includes(place(map.project(map.getCenter()))) || street.over(map.project(map.getCenter()), 150)); }, // whether single roads are what is seen in the middle
    remove() { dark.removeEventListener("change", restyle); map.remove(); },
  };
}
