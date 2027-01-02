/* "Download what the map shows". The browser reads the rows of the visible area out of the combined tables by itself; there is no server.
   It takes the list of files (combined.json), the files whose box touches the view, their footers, the row groups whose boxes touch it, then the bbox column of those, and only of groups that have a row there the other columns.
   plan() says what a view costs before anything large is read; read() gives a GeoJSON text. Rows are whole: a line that crosses the edge of the view is not cut. */
import { parquetMetadataAsync, parquetReadObjects, compressors } from "./coverage/lib/parquet.mjs";

export const MOST = { rows: 50_000, bytes: 150e6 }; // bytes: a group of rows is read whole, so a few rows of a wide country can cost 100 MB; smaller groups in the files would bring this down
const SAME = ["dataset", "publisher", "license", "license_url", "attribution", "names", "routes", "functional_class", "direction", "year", "quality_flags", "row_key", "geometry_hash", "source_file", "geometry"];
/** The kinds (folders of the combined tables), what a person calls them, and their own columns. */
export const KINDS = {
  speed_limits: { name: "speed limits", columns: ["speed_limit", "speed_limit_unit", "basis", "applies_when"] },
  traffic: { name: "traffic volumes", columns: ["aadt", "aadt_unit", "aadt_single_unit_trucks", "aadt_combination_trucks", "heavy_share_pct", "count_year", "basis"] },
  road_attributes: { name: "road attributes", columns: ["lane_count", "lane_count_forward", "lane_count_backward", "surface", "surface_original", "access_control", "median", "lane_width_m", "carriageway_width_m", "paved_width_m", "road_width_m", "iri_m_per_km"] },
};
/** What the switch of the map shows, and the kinds that have it. Surface and lanes are in the same tables, so both give the road attributes. */
export const FOR = { l: ["speed_limits"], v: ["traffic"], t: ["traffic"], s: ["road_attributes"], n: ["road_attributes"], u: Object.keys(KINDS) };
export const named = (types) => (types.length > 1 ? "all data" : KINDS[types[0]].name);
const SIDES = ["xmin", "ymin", "xmax", "ymax"];
const touches = (a, b) => a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1];
const lists = new Map(), feet = new Map();

/** Remembers a promise, but not a failure. */
const once = (map, key, make) => { if (!map.has(key)) map.set(key, make().catch((e) => { map.delete(key); throw e; })); return map.get(key); };
const json = (url) => once(lists, url, async () => { const r = await fetch(url); if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });

/** A file of which parts are asked for; a server that sends the whole file instead of the part is an error, not 700 MB. */
const parts = (url, byteLength, { signal, count = () => {} } = {}) => ({ byteLength, async slice(from, to = byteLength) {
  const stop = new AbortController(), r = await fetch(url, { headers: { Range: `bytes=${from}-${to - 1}` }, signal: signal ? AbortSignal.any([signal, stop.signal]) : stop.signal });
  if (r.status !== 206) { stop.abort(); throw new Error(`${url}: ${r.status}`); }
  const body = await r.arrayBuffer(); count(body.byteLength); return body;
} });

/** "a,b" and quotes inside quotes, for SOURCES.csv. */
export const csv = (text) => {
  const rows = [[]]; let cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === ",") { rows.at(-1).push(cell); cell = ""; }
    else if (c === "\n") { rows.at(-1).push(cell.replace(/\r$/, "")); cell = ""; rows.push([]); }
    else cell += c;
  }
  if (cell || rows.at(-1).length) rows.at(-1).push(cell); else rows.pop();
  const [head, ...rest] = rows; return rest.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ""])));
};

/** What lies in a view: { groups, rows, bytes }. rows: exactly those whose box touches it; bytes: what read() will ask for. types: keys of KINDS; box: west, south, east, north. */
export async function plan(list, types, box, { signal, count } = {}) {
  const all = await json(list), files = types.flatMap((type) => all.tables.find((t) => t.type === type).files.filter((f) => touches(f.box, box)).map((f) => ({ ...f, type })));
  const near = (await Promise.all(files.map(async (f) => {
    const metadata = await once(feet, f.url, () => parquetMetadataAsync(parts(f.url, f.bytes, { count }), { initialFetchSize: 1 << 21 })), file = parts(f.url, f.bytes, { signal, count });
    const columns = [...SAME, ...KINDS[f.type].columns]; let start = 0; const groups = [];
    for (const g of metadata.row_groups) {
      const from = start; start += Number(g.num_rows);
      const at = Object.fromEntries(g.columns.map((c) => [c.meta_data.path_in_schema.join("."), c.meta_data])), s = SIDES.map((k) => at[`bbox.${k}`].statistics);
      if (s[0]?.min_value === undefined || !touches([s[0].min_value, s[1].min_value, s[2].max_value, s[3].max_value], box)) continue; // a group without boxes has no lines
      groups.push({ url: f.url, size: f.bytes, type: f.type, columns, file, metadata, from, to: start, bytes: g.columns.reduce((n, { meta_data: m }) => n + (columns.includes(m.path_in_schema[0]) ? Number(m.total_compressed_size) : 0), 0) });
    }
    return groups;
  }))).flat();
  await Promise.all(near.map(async (g) => {
    const boxes = await parquetReadObjects({ file: g.file, metadata: g.metadata, compressors, columns: ["bbox"], rowStart: g.from, rowEnd: g.to });
    g.hits = boxes.flatMap(({ bbox: b }, i) => (b && touches(SIDES.map((k) => b[k]), box) ? [i] : []));
  }));
  const groups = near.filter((g) => g.hits.length);
  return { all, types, groups, box, rows: groups.reduce((n, g) => n + g.hits.length, 0), bytes: groups.reduce((n, g) => n + g.bytes, 0) };
}

/** The rows of a plan as GeoJSON, with the sources, their credits and conditions at its head. A property without a value is left out. */
export async function read({ all, types, groups, box, rows }, { signal, count } = {}) {
  const words = fetch(all.sources, { signal }).then((r) => { if (!r.ok) throw new Error(`${all.sources}: ${r.status}`); return r.text(); });
  const features = [], used = new Set(), plain = (x) => (typeof x === "bigint" ? Number(x) : x);
  await Promise.all(groups.map(async (g) => {
    const first = g.hits[0], last = g.hits.at(-1) + 1, read = await parquetReadObjects({ file: parts(g.url, g.size, { signal, count }), metadata: g.metadata, compressors, columns: g.columns, rowStart: g.from + first, rowEnd: g.from + last });
    for (const i of g.hits) {
      const { geometry, names, routes, quality_flags, ...r } = read[i - first];
      used.add(r.dataset);
      const properties = { type: g.type, road_name: names?.primary, road_number: routes?.[0]?.ref, ...r, quality_flags: quality_flags?.join(",") };
      features.push({ type: "Feature", geometry, properties: Object.fromEntries(Object.entries(properties).flatMap(([k, x]) => (x === null || x === undefined || x === "" ? [] : [[k, plain(x)]]))) });
    }
  }));
  if (features.length !== rows) throw new Error(`${features.length} rows, not ${rows}`);
  const of = new Map(csv(await words).map((s) => [s.dataset, s]));
  const sources = [...used].sort().map((id) => { const s = of.get(id) || {}; return { dataset: id, title: s.title, publisher: s.publisher, license: s.license_name, license_url: s.license_url, credit: s.attribution, conditions: s.conditions || undefined, info_page: s.info_page }; });
  const text = JSON.stringify({ type: "FeatureCollection", name: `road_commons_${types.length > 1 ? "all" : types[0]}`, from: all.collection, release: all.release, view: box,
    changes: "Converted to one set of columns by Road Commons; rows chosen by place, lines not cut.",
    rows: "A row is what one agency says about one stretch of road, for one kind of data (type). Roads that two agencies have are there twice. Values that look filled in or general are there too: see quality_flags.",
    columns: all.columns, no_warranty: all.no_warranty, sources, features }, (_, x) => plain(x));
  return { text, rows, sources, release: all.release };
}

/** The button on the map. inner: the MapLibre map; near(): are single roads shown; show(): letter of what the switch shows. Gives back look(), to call when the switch changes. */
export function button(box, inner, { list, near, show }) {
  box.insertAdjacentHTML("beforeend", '<div class="take" hidden><button type="button"></button><p role="status" hidden></p></div>');
  const take = box.querySelector(".take"), press = take.querySelector("button"), says = take.querySelector("p");
  let busy = null, shown = "";
  const say = (text) => { says.textContent = text; says.hidden = !text; }, mb = (n) => `${Math.max(n / 1e6, 0.1).toFixed(n < 1e7 ? 1 : 0)} MB`;
  const look = () => {
    take.hidden = !busy && !(near() && FOR[show()]);
    if (!busy && FOR[show()]) { press.textContent = `Download ${named(FOR[show()])} in this view`; if (shown !== show()) { shown = show(); say(""); } }
  };
  inner.on("zoom", look); inner.on("idle", look); inner.on("movestart", () => { if (!busy) say(""); });
  press.addEventListener("click", async () => {
    if (busy) return busy.abort();
    const stop = busy = new AbortController(), b = inner.getBounds(), types = FOR[show()], what = named(types); let got = 0;
    press.textContent = "Cancel"; say("Looking up the roads…");
    try {
      const view = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((x) => Math.round(x * 1e5) / 1e5), p = await plan(list, types, view, { signal: stop.signal });
      stop.signal.throwIfAborted();
      if (!p.rows) return say(`No ${what === "all data" ? "data" : what} here.`);
      if (p.rows > MOST.rows || p.bytes > MOST.bytes) return say(`Too much for one download (${p.rows.toLocaleString("en-US")} rows). Zoom in${types.length > 1 ? ", or choose one kind of data above" : ""}.`);
      const { text, rows, sources, release } = await read(p, { signal: stop.signal, count: (n) => { got += n; say(`${p.rows.toLocaleString("en-US")} rows: ${mb(got)} of ${mb(p.bytes)}`); } });
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([text], { type: "application/geo+json" })), download: `road-commons-${what.replaceAll(" ", "-")}-${release}.geojson` });
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
      say(`Saved ${rows.toLocaleString("en-US")} rows from ${sources.length} source${sources.length === 1 ? "" : "s"}, as GeoJSON. Credits and licenses are in the file.`);
    } catch (e) { say(stop.signal.aborted ? "" : "That did not work. Please try again."); if (!stop.signal.aborted) console.error(e); } finally { busy = null; look(); }
  });
  look();
  return look;
}
