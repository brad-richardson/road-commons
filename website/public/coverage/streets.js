/* Single roads on the coverage map, from near: every line and point that the edition hands out, colored like the squares by whether there is data, and what lies at a tap.
   coverage-map.js loads this file when the map is near enough. street_map/README.md in the repo says what the tiles hold and why lines belong together.

   const s = await streets(map, { list, tiles, protocol, color, font, show, roads })   list: address of streets.json (street_map/join.py); tiles: that of the squares, beside which the files of roads lie; protocol: addProtocol of MapLibre
   s.add(before), s.paint(show, roads), s.over(point, pixels): a road of ours is there
   s.squares: { places, every, late } for the squares, which step back for the roads. places: those with data on most roads, where the gray squares go too; every: the files hold the whole world; late: for each kind shown, the places that have hardly a main road in the tiles, where the squares step back a zoom later
   await s.at(lngLat, place)   undefined: the map has no single roads here. null: it has, and there is no road of ours there. Or { name, ref, says: [{ kind, source, heading, ...what the tiles say }] } */

const LAYERS = ["limit", "volume", "road"]; // of the tiles
export const KINDS = { l: ["limit", "v"], v: ["volume", "v"], t: ["volume", "t"], s: ["road", "f"], n: ["road", "l"], w: ["road", "w"] }; // letter of the switch: layer, and the property with the value; the same with a 1 marks a value that does not count
const FINGER = 22, BESIDE = 25, WIDE = 40, TURN = 30, SAME = 3, HIDDEN = 12; // pixels; then meters, meters on motorways, degrees, meters, and meters by which a line that is not drawn counts as farther: see belong()

/** The nearest place of a path to the point 0, 0 in meters: how far, which way the path runs there in degrees clockwise from north, and whether it is one of its ends. */
export const nearest = (path) => {
  let best = { far: Infinity };
  for (let i = 1; i < path.length; i++) {
    const [ax, ay] = path[i - 1], dx = path[i][0] - ax, dy = path[i][1] - ay, long = dx * dx + dy * dy;
    if (!long) continue;
    const raw = -(ax * dx + ay * dy) / long, t = Math.min(Math.max(raw, 0), 1), x = ax + t * dx, y = ay + t * dy, far = Math.hypot(x, y);
    if (far < best.far) best = { far, x, y, way: (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360, end: raw < 0 && i === 1 || raw > 1 && i === path.length - 1 };
  }
  return best;
};
const apart = (a, b) => { const d = Math.abs(a - b) % 180; return Math.min(d, 180 - d); };
const moved = (paths, x, y) => paths.map((p) => p.map(([a, b]) => [a - x, b - y]));

const same = (a, b) => ["r", "n"].some((k) => a[k] && b[k] && [[a[k], b[k]], [b[k], a[k]]].some(([x, y]) => ` ${x} `.toLowerCase().includes(` ${y} `.toLowerCase()))); // one road number or name is the other, or stands in it

/** What is said of the road at a tap. all: [{ layer, from, says, paths }] or, for a point, [{ layer, from, says, spot }], in meters around the tap, from: the agency; reach: meters that a finger covers.
    The line nearest to the tap is the road, and so are all within 3 m of it that run the same way within 30 degrees. A line farther off, up to 25 m or on motorways 40 m, belongs to it
    - if it has the same road number or name, and no direction: a value for both carriageways, drawn on one of them;
    - if its agency has nothing on this road and draws it a little elsewhere: then no other road may lie nearer to that line.
    So the traffic of a ramp is not taken for that of the motorway beside it. Of one agency and layer only the nearest line counts, and what lies as near, such as the limit of the other direction. Points belong to the road within 25 m. Nothing is joined or chosen. */
export const belong = (all, reach) => { // of two lines on one road the one that is drawn (`hidden`: street_map/once.py) is marked, but every other rule asks both
  const at = (paths) => paths.map(nearest).reduce((a, b) => (b.far < a.far ? b : a), { far: Infinity }), seen = (l, x, y) => ({ ...l, ...at(moved(l.paths, x, y)) });
  const lines = all.filter((x) => x.paths), road = lines.map((x) => ({ ...x, ...at(x.paths) })).filter((x) => x.far <= reach).sort((a, b) => a.far + (a.hidden ? HIDDEN : 0) - b.far - (b.hidden ? HIDDEN : 0))[0];
  const spots = all.filter((x) => x.spot), dot = spots.map((x) => ({ ...x, far: Math.hypot(...x.spot) })).filter((x) => x.far <= reach).sort((a, b) => a.far - b.far)[0];
  if (!road && !dot) return null;
  const [x, y] = road ? [road.x, road.y] : dot.spot, groups = new Map(), out = [];
  if (road) {
    const near = lines.map((l) => seen(l, x, y)).filter((n) => n.far <= (road.says.c === 1 ? WIDE : BESIDE) && apart(n.way, road.way) <= TURN), on = near.filter((n) => n.far <= SAME), here = new Set(on.map((n) => n.from));
    const elsewhere = (n) => lines.some((l) => here.has(l.from) && !on.some((o) => o.says === l.says) && ((m) => m.far < n.far - SAME && apart(m.way, n.way) <= TURN)(at(moved(l.paths, x + n.x, y + n.y))));
    for (const n of near) if (on.includes(n) || (on.some((o) => same(o.says, n.says)) ? !here.has(n.from) || !n.says.d : !here.has(n.from) && !elsewhere(n))) { const k = `${n.layer} ${n.from}`; groups.set(k, [...(groups.get(k) || []), n]); }
  }
  for (const g of groups.values()) {
    const least = Math.min(...g.map((f) => f.far)), as = g.filter((f) => f.far <= least + SAME).sort((a, b) => a.far - b.far), through = as.filter((f) => !f.end);
    out.push(...(through.length ? through : as.slice(0, 1))); // where one stretch ends and the next begins, the one that goes on
  }
  for (const s of spots) { const far = Math.hypot(s.spot[0] - x, s.spot[1] - y); if (far <= BESIDE) out.push({ ...s, far }); }
  const once = new Set(), first = (f) => { const k = JSON.stringify([f.layer, f.says]); return !once.has(k) && once.add(k); }; // a line that is cut at the edge of a tile comes twice
  return { road: road || null, x, y, found: out.sort((a, b) => a.far - b.far).filter(first) };
};

/** The tiles of a list of files. Each tile is in one of them: `from` is the first square of zoom `cut` in the order of PMTiles that a file is asked for. No file is opened before a tile of it is in view. */
export const shelf = (files, cut, open) => {
  const start = (4 ** cut - 1) / 3, made = new Map();
  return (z, x, y) => {
    const at = pmtiles.zxyToTileId(cut, x >> (z - cut), y >> (z - cut)) - start, file = files.findLast((f) => f.from <= at);
    if (!made.has(file)) made.set(file, open(file));
    return made.get(file).getZxy(z, x, y);
  };
};

export async function streets(map, { list, tiles, protocol, color, font, show, roads }) {
  const answer = await fetch(list);
  if (!answer.ok) throw new Error(`${list}: ${answer.status}`);
  const { files, cut, zooms, places, every, late, sources, ground } = await answer.json();
  const shelves = [files, ...(ground ? [ground.files] : [])].map((f) => shelf(f, cut, (one) => new pmtiles.PMTiles(new URL(one.name, tiles).href)));
  protocol("roads", async ({ url }) => { const [i, z, x, y] = url.slice(8).split("/").map(Number), got = await shelves[i](z, x, y); return { data: got ? got.data : new ArrayBuffer(0) }; });
  let picked = null;
  const has = (letter) => ["has", KINDS[letter][1]], real = (letter) => ["all", has(letter), ["!", ["has", `${KINDS[letter][1]}1`]]];
  const main = () => (roads === "m" ? ["<=", ["get", "c"], 4] : true);
  const drawn = (letter) => ["!", ["in", letter, ["coalesce", ["get", "z"], ""]]]; // where several agencies have lines on one road, one of them is drawn for each kind
  /** Which features of a layer to draw: with a value of the kind shown, and whether any of these is a real one. */
  const filter = (layer, good) => {
    const its = Object.keys(KINDS).filter((k) => KINDS[k][0] === layer && (show === "u" || k === show));
    if (!its.length) return false;
    const some = ["any", ...its.map(has)], sure = ["any", ...its.map(real)];
    return ["all", ["==", ["geometry-type"], good === "spot" ? "Point" : "LineString"], main(), drawn(show), good === "spot" ? some : good ? sure : ["all", some, ["!", sure]]];
  };
  const by = (...w) => ["match", ["get", "c"], 1, w[0], 2, w[1], 3, w[2], 4, w[3], w[4]];
  const WIDTH = ["interpolate", ["exponential", 1.6], ["zoom"], 8, by(1.1, 0.75, 0.6, 0.5, 0.4), 9, by(1.3, 0.9, 0.6, 0.5, 0.4), 10, by(1.6, 1.1, 0.7, 0.5, 0.4), 12, by(2.4, 1.8, 1.4, 1.1, 0.7), 14, by(4, 3.2, 2.7, 2.2, 1.5), 17, by(11, 9.5, 8, 7, 5.5)];
  const each = (f) => LAYERS.map((layer) => f("streets", layer));
  /** Written on the road: the value of the kind shown, with any data the limit. A value that does not count, or may be a general limit, gets a paler sign with a broken border. */
  const TEXT = { l: ["to-string", ["get", "v"]], u: ["to-string", ["get", "v"]], v: ["number-format", ["get", "v"], { locale: "en-US" }], t: ["number-format", ["get", "t"], { locale: "en-US" }], n: ["concat", ["get", "l"], ["case", ["==", ["get", "l"], 1], " lane", " lanes"]], s: ["to-string", ["get", "f"]] };
  const soft = () => ["any", ["has", `${KINDS[show === "u" ? "l" : show][1]}1`], ["all", ["literal", ["l", "u"].includes(show)], ["has", "w"]]];
  const label = (source, layer) => {
    const kind = show === "u" ? "l" : show, sign = kind === "l";
    return { id: `streets-label-${layer}`, type: "symbol", source, "source-layer": layer, minzoom: 12.5, filter: KINDS[kind][0] === layer ? ["all", ["==", ["geometry-type"], "LineString"], has(kind), drawn(kind), main(), ["<=", ["get", "c"], ["step", ["zoom"], 2, 13, 4, 14.5, 5]]] : false,
      layout: { "symbol-placement": "line", "symbol-spacing": 220, "text-field": TEXT[show], "text-font": [font], "text-size": sign ? 13 : 12, "text-rotation-alignment": sign ? "viewport" : "map", "text-pitch-alignment": "viewport", "text-padding": 6, "text-max-angle": 40, "symbol-sort-key": ["get", "c"],
        ...(sign && { "icon-image": ["concat", ["case", ["==", ["get", "u"], "mph"], "plate", "round"], ["case", soft(), "-soft", ""]], "icon-text-fit": "none", "icon-rotation-alignment": "viewport" }) },
      paint: sign ? { "text-color": ["case", soft(), color("mark"), color("ink")] } : { "text-color": ["case", soft(), color("mark"), color("ink")], "text-halo-color": color("land"), "text-halo-width": 1.6 } };
  };
  // under all: roads that an agency has without this value, or without any
  const base = (source, layer) => ({ id: `streets-base-${layer}`, type: "line", source, "source-layer": layer, filter: ["all", ["==", ["geometry-type"], "LineString"], main(), drawn(show)], layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color("k0", "track"), "line-width": WIDTH, "line-opacity": ["interpolate", ["linear"], ["zoom"], 8, 0, 8.4, 1] } });
  const line = (good) => (source, layer) => ({ id: `streets-${good ? "real" : "filled"}-${layer}`, type: "line", source, "source-layer": layer, filter: filter(layer, good), layout: { "line-cap": good ? "round" : "butt", "line-join": "round" },
    paint: { "line-color": good ? color("k3") : color("mark"), "line-width": WIDTH, "line-opacity": ["interpolate", ["linear"], ["zoom"], 8, 0, 8.4, 1], ...(!good && { "line-dasharray": [1.4, 1] }) } });
  // over the squares, before the roads themselves show: motorways and main highways, to see where one is. They have no color of the key, for they say nothing about data. Of several lines on one road all are drawn: the one that would stand for the others may be from a table that does not say what a main road is
  const guide = (source, layer) => ({ id: `streets-guide-${layer}`, type: "line", source, "source-layer": layer, minzoom: zooms[0], maxzoom: 8.4, filter: ["all", ["==", ["geometry-type"], "LineString"], ["<=", ["get", "c"], 2]], layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color("land"), "line-width": ["interpolate", ["linear"], ["zoom"], 7, by(0.7, 0.4, 0, 0, 0), 10, by(2, 1.2, 0, 0, 0)], "line-opacity": ["interpolate", ["linear"], ["zoom"], 7, 0, 7.6, 0.75, 8, 0.75, 8.4, 0] } });
  // around a road, so that it can be told from the squares behind it, which have the same color
  const edge = (source, layer) => ({ id: `streets-edge-${layer}`, type: "line", source, "source-layer": layer, maxzoom: 12, filter: filter(layer, true), layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color("land"), "line-gap-width": WIDTH, "line-width": 1.6, "line-opacity": ["interpolate", ["linear"], ["zoom"], 8, 0, 8.4, 1, 11, 1, 11.5, 0] } });
  const dot = (source, layer) => ({ id: `streets-spot-${layer}`, type: "circle", source, "source-layer": layer, minzoom: 13, filter: filter(layer, "spot"), paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 13, 1.5, 17, 6], "circle-color": color("land"), "circle-stroke-color": color("k3"), "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 13, 1, 17, 2.5] } });
  // drawn with no color, only to be found by a tap, whatever the switch shows
  const under = (source, layer) => ({ id: `streets-under-${layer}`, type: "line", source, "source-layer": layer, minzoom: 12, filter: ["==", ["geometry-type"], "LineString"], paint: { "line-opacity": 0, "line-width": 1 } });
  const spots = (source, layer) => ({ id: `streets-spots-${layer}`, type: "circle", source, "source-layer": layer, minzoom: 13, filter: ["==", ["geometry-type"], "Point"], paint: { "circle-opacity": 0, "circle-radius": 1 } });
  const names = (source, layer) => ({ id: `streets-name-${layer}`, type: "symbol", source, "source-layer": layer, minzoom: 14, filter: ["all", ["==", ["geometry-type"], "LineString"], ["has", "n"], drawn("m")],
    layout: { "symbol-placement": "line", "symbol-spacing": 400, "text-field": ["get", "n"], "text-font": [font], "text-size": 11, "text-letter-spacing": 0.03, "text-offset": [0, 1.1], "text-max-angle": 30 }, paint: { "text-color": color("ink"), "text-halo-color": color("land"), "text-halo-width": 1.6 } });
  const ALL = [[guide, 0], [base, 0], [line(false), 0], [edge, 0], [line(true), 0], [dot, 0], [under, 0], [spots, 0], [names, 1], [label, 1]];
  const FOUND = { type: "FeatureCollection", features: [] };

  /** The plates of the signs, drawn once for each color scheme, at twice their size. */
  const signs = () => {
    for (const round of [false, true]) for (const pale of [false, true]) {
      const [w, h] = round ? [30, 30] : [25, 28], c = Object.assign(document.createElement("canvas"), { width: 2 * w, height: 2 * h }), g = c.getContext("2d");
      g.scale(2, 2); g.lineWidth = pale ? 1.5 : 2.25; g.strokeStyle = color(pale ? "mark" : "k3"); g.fillStyle = color("bg"); if (pale) g.setLineDash([3, 2]);
      g.beginPath(); if (round) g.arc(w / 2, h / 2, w / 2 - 1.5, 0, 7); else g.roundRect(1.5, 1.5, w - 3, h - 3, 4); g.fill(); g.stroke();
      const id = `${round ? "round" : "plate"}${pale ? "-soft" : ""}`; if (map.hasImage(id)) map.removeImage(id); map.addImage(id, g.getImageData(0, 0, 2 * w, 2 * h), { pixelRatio: 2 });
    }
  };
  /** The shore and the borders of street_map/ground.py from their first zoom on, in the place of those that are made for zoom 7. */
  const near = () => {
    if (!ground) return;
    map.getSource("ground") || map.addSource("ground", { type: "vector", tiles: ["roads://1/{z}/{x}/{y}"], bounds: ground.box, minzoom: ground.zooms[0], maxzoom: ground.zooms[1] });
    const have = map.getStyle().layers, put = (id, name, more) => { const l = have.find((x) => x.id === id); map.addLayer({ ...l, id: `ground-${name}`, source: "ground", minzoom: ground.zooms[0], maxzoom: 24, paint: { ...l.paint, [`${l.type}-opacity`]: 1 }, ...more }, id); };
    for (const id of ["states", "borders", "disputed", "sea", "coast"]) { map.setLayerZoomRange(id, 0, ground.zooms[0]); put(id, id); }
    put("sea", "lakes", { "source-layer": "lakes" }); put("coast", "lakeshore", { "source-layer": "lakes" }); // a lake's shape is its shore too
  };
  const add = (before) => {
    signs(); near();
    map.getSource("streets") || map.addSource("streets", { type: "vector", tiles: ["roads://0/{z}/{x}/{y}"], minzoom: zooms[0], maxzoom: zooms[1] });
    map.addSource("streets-found", { type: "geojson", data: picked || FOUND });
    map.addLayer({ id: "streets-found", type: "line", source: "streets-found", filter: ["==", ["geometry-type"], "LineString"], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": color("pick", "ink"), "line-width": ["interpolate", ["exponential", 1.6], ["zoom"], 12, 6, 14, 9, 17, 22] } }, before);
    for (const [make, above] of ALL) for (const l of each(make)) map.addLayer(l, above ? undefined : before);
    map.addLayer({ id: "streets-tap", type: "circle", source: "streets-found", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 6, "circle-color": color("bg"), "circle-stroke-color": color("pick", "ink"), "circle-stroke-width": 3 } });
  };
  const paint = (s, r) => {
    if (s === show && r === roads) return;
    show = s; roads = r;
    for (const make of [base, line(false), edge, line(true), dot, label]) for (const l of each(make)) {
      if (!map.getLayer(l.id)) continue;
      map.setFilter(l.id, l.filter);
      if (l.type === "symbol") { for (const [k, v] of Object.entries({ "icon-image": undefined, ...l.layout })) map.setLayoutProperty(l.id, k, v); for (const k of ["text-color", "text-halo-color", "text-halo-width"]) map.setPaintProperty(l.id, k, l.paint[k]); }
    }
  };

  const ids = LAYERS.flatMap((l) => [`streets-under-${l}`, `streets-spots-${l}`]);
  const round = (p, r) => map.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], { layers: ids.filter((i) => map.getLayer(i)) });
  const at = async (lngLat, place) => {
    if (!map.areTilesLoaded()) await Promise.race([new Promise((ok) => map.once("idle", ok)), new Promise((ok) => setTimeout(ok, 8000))]);
    const p = map.project(lngLat), east = 111320 * Math.cos((lngLat.lat * Math.PI) / 180), north = 110574, metersOf = (px) => { const q = map.unproject([p.x + px, p.y]); return Math.abs(q.lng - lngLat.lng) * east; };
    const a = metersOf(1), to = ([x, y]) => [(x - lngLat.lng) * east, (y - lngLat.lat) * north], back = (x, y) => [lngLat.lng + x / east, lngLat.lat + y / north];
    const all = round(p, FINGER + WIDE / a).map((f) => {
      const g = f.geometry, { z, ...says } = f.properties, layer = f.sourceLayer, from = sources[says.s].publisher;
      return g.type === "Point" ? { layer, from, says, spot: to(g.coordinates) } : { layer, from, says, hidden: !!z?.includes(show), paths: (g.type === "LineString" ? [g.coordinates] : g.coordinates).map((l) => l.map(to)) };
    });
    const b = belong(all, FINGER * a);
    if (!b) { mark(null); return places.includes(place()) ? null : undefined; }
    mark({ type: "FeatureCollection", features: [...(b.road ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: b.road.paths.find((x) => nearest(x).far <= b.road.far + 1e-6).map(([x, y]) => back(x, y)) } }] : []), { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: back(b.x, b.y) } }] });
    const word = (k) => b.found.find((f) => f.paths && f.says[k])?.says[k] || "";
    return { name: word("n"), ref: word("r"), from: [...new Set(b.found.map((f) => f.from))], says: b.found.flatMap(({ layer, says, way, spot }) => Object.entries(KINDS).filter(([k, [l, v]]) => l === layer && (says[v] !== undefined || k === "t" && (says.m !== undefined || says.p !== undefined))).map(([kind]) => ({ kind, source: sources[says.s], heading: spot ? null : says.d === "backward" ? (way + 180) % 360 : says.d === "forward" ? way : null, point: !!spot, ...says }))) };
  };
  const mark = (what) => { picked = what; map.getSource("streets-found")?.setData(what || FOUND); };
  return { squares: { places, every, late }, places, add, paint, at, mark, over: (p, r = 6) => round(p, r).length > 0 };
}
