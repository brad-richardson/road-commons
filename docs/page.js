"use strict";
/* All content is in index.html. This file shows one view at a time, switches between the attributes, filters the list of sources and puts together the page of a region.
   The address names what is shown: nothing for the front page, #map for the map on it, #regions #sources #openstreetmap (which belongs to the regions), a region (#NO, #US-FL) or a source by its id, and then &show=traffic&order=missing&data=l&license=pd&values=c&from=old&in=NO&file=1&sharealike=hide&osm=yes&q=toronto&at=NO
   Until December 2026 #regions was the front page, #map a view of its own, and so was #gaps or #states, which leads to the regions in the order "Most missing first" */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement, DATA = JSON.parse($("#figures").textContent), PLACES = DATA.places, NONE = DATA.none, SHOW = DATA.attributes;
  const WORD = { l: "limits", v: "traffic", t: "trucks", n: "lanes", s: "surface", w: "width", u: "any", r: "attributes" }; // of an attribute, in the address; without one its letter is used
  const LAYERS = Object.fromEntries($$("#layer input").map((x) => [x.value, x.parentNode.textContent])); // what the map has: truck volumes only there, and no road width
  const ANY = "u", KINDS = Object.keys(SHOW).filter((a) => a !== ANY); // any data, and the kinds that it is made of: one_count() in website/figures.py
  const START = root.dataset.show; // what the page shows first, from build.py
  const OPEN = { t: "truck volumes from agencies", ...Object.fromEntries(Object.entries(SHOW).map(([a, x]) => [a, x.open])) };
  const VIEWS = ["home", "regions", "sources", "openstreetmap"], OLD = ["places", "coverage"], MILE = 1.609344, OPEN_FROM = 0.01;
  const HOME = document.title;
  const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 44rem)");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const plain = (s) => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const isState = (k) => k.startsWith("US-"), inUS = (k) => k === "US" || isState(k);

  // ---- figures
  const share = (k, a) => Math.min(PLACES[k][a][0] / PLACES[k].road, 1);
  const any = (k) => KINDS.some((a) => PLACES[k][a][3]);
  const len = (km, k) => {
    const x = inUS(k) ? km / MILE : km, unit = inUS(k) ? "miles" : "km", step = x < 1000 ? 1 : x < 1e4 ? 100 : 1000;
    return x >= 1e6 ? `${(x / 1e6).toFixed(1)} million ${unit}` : `${(Math.round(x / step) * step).toLocaleString("en-US")} ${unit}`;
  };
  const percent = (part) => (part < 0.01 ? "under 1%" : `${Math.round(100 * part)}%`);
  /** What a place has of one attribute, in words. DATA.remarks: sentences on it, {} or {km} standing for a length. DATA.own: why a figure is the length in the agency's file and not what the map finds; said: the reasons that the page gave already. */
  const say = (k, a, said = new Set()) => { // what does not count is left out under 0.1% of the roads: mostly a road across the border
    const [km, , other, some] = PLACES[k][a], road = PLACES[k].road, own = DATA.remarks[`${k} ${a}`] || [], why = DATA.own[`${k} ${a}`], file = why && (said.has(why) ? "This, too, is the length in the agency’s file." : `This is the length in the agency’s file: ${why}.`);
    said.add(why);
    const more = other > (km && road / 1000) && !own.some(([x]) => x.includes("{}")) ? `${len(other, k)} ${a === "l" ? "are general limits or look filled in or modeled" : a === "v" ? "are modeled or one value for a group of roads" : a === ANY ? "have only general limits or values that look filled in or modeled" : a === "w" && own.some(([x]) => x.startsWith("A class is")) ? "are only a class or look filled in by a rule" : "look filled in by a rule"}` : "";
    const rest = [...own.map(([x, n]) => x.replace(/\{(km)?\}/, len(n, k))), DATA.from[`${k} ${a}`], file].filter(Boolean).map((x) => ` ${x}`).join("");
    if (km) return (km > road ? `${len(km, k)}, more than the total of ${len(road, k)}.` : `${len(km, k)} of ${len(road, k)} of road.`) + (more ? ` Another ${more}, and are not counted.` : "") + rest;
    return more ? `None that count: ${more}.${rest}` : rest ? `None that count.${rest}` : some ? "Only points along the road, without a length." : "No agency data here yet.";
  };

  // ---- speed limits of agencies beside those of OpenStreetMap: the figures of build.py, for all roads and for main roads, in the rows that it wrote
  const OSM = DATA.osm, osmTables = $$("#openstreetmap .osm").map((box) => ({ box, all: false, rows: new Map($$("[data-k]", box).map((r) => [r.dataset.k, r])) }));
  const thin = (p) => p[5] == null || p[4] < 0.01 * p[0]; // too little compared to speak for the region: THIN in build.py
  const osmCells = [
    ([road, both, agency, osm], k) => [both + agency + osm, both + agency, both + osm].map((km) => `${!km ? "" : k === "world" ? `${((100 * km) / road).toFixed(1)}%` : percent(km / road)}<i style="--x:${(100 * km) / road}"></i>`),
    (p, k) => {
      if (p[5] == null) return ["", "", "", "too little for a comparison"];
      const parts = [p[5], p[6] - p[5], 100 - p[6]];
      return [...parts.map((x) => `${x}%`), `${len(p[4], k)} compared${thin(p) ? "<span>, under 1% of its roads</span>" : `<span class="mix">${parts.map((x) => `<i style="--x:${x}"></i>`).join("")}</span>`}`];
    },
  ];
  const osmRow = (n, row, k, i) => { const cells = osmCells[n](OSM[k][i], k); $$("td", row).forEach((td, j) => { td.innerHTML = cells[j]; }); if (n) row.classList.toggle("thin", thin(OSM[k][i])); return row; };
  let osmRoads = "a", osmBy = "most";
  const osmList = () => {
    const { roads } = state, i = roads === "m" ? 1 : 0, by = $("#osm-order").value, name = (k) => $("b", osmTables[0].rows.get(k)).textContent;
    const part = (k) => isState(k) || k.includes("-"), agency = (k) => OSM[k][i][1] + OSM[k][i][2], same = (k) => (thin(OSM[k][i]) ? 101 : OSM[k][i][5]);
    const order = Object.keys(OSM).filter((k) => k !== "world").sort((x, y) => (by === "name" ? 0 : by === "same" ? same(x) - same(y) : part(x) - part(y) || agency(y) - agency(x)) || name(x).localeCompare(name(y)));
    osmTables.forEach(({ box, all, rows }, n) => {
      if (roads !== osmRoads) for (const [k, row] of rows) osmRow(n, row, k, i);
      $("tbody", box).append(rows.get("world"), ...order.map((k) => rows.get(k)));
      order.forEach((k, at) => { rows.get(k).hidden = !all && at >= 10; });
      $("button", box).hidden = all;
    });
    $("#osm-main").checked = i === 1; osmRoads = roads; osmBy = by;
  };
  /** The same two answers on the page of a region, on all roads. */
  const besideOsm = (k) => {
    if (!OSM[k]) return "";
    const both = osmTables.map(({ box, rows }, n) => {
      const one = box.cloneNode(true), row = osmRow(n, rows.get(k).cloneNode(true), k, 0);
      one.removeAttribute("id"); $("button", one).remove(); row.hidden = false; $("b", row).textContent = PLACES[k].name; $("tbody", one).replaceChildren(row);
      return one.outerHTML;
    });
    return `<div class="beside"><h2>Speed limits compared with OpenStreetMap</h2><p>Only speed limits are compared so far.</p><div class="two">${both.join("")}</div><p><a href="#openstreetmap">Compare all regions</a></p></div>`;
  };

  // ---- signs: build.py draws them, here they only change
  const setSign = (svg, k, a, text, p = PLACES[k][a], part = share(k, a)) => {
    const use = $("use", svg), shape = use.getAttribute("href").split("-")[0];
    use.setAttribute("href", shape + (p[0] ? "" : p[3] ? "-d" : "-n"));
    if (p[0]) svg.style.setProperty("--p", Math.max(100 * part, 3));
    if (text !== undefined) { $("text", svg).textContent = text; svg.setAttribute("class", `sign${text.length > 2 ? ` c${text.length}` : ""}`); }
    return svg;
  };
  const signs = new Map($$(".lands .signs a").map((x) => [x.hash.slice(1), x])), few = $$(".row a:not(.all)"), WORLD = "world"; // the world is shown like a place
  PLACES[WORLD] = { name: "The world", road: DATA.road, ...Object.fromEntries(Object.keys(SHOW).map((a) => [a, SHOW[a].world])) };
  const newSign = (k, a, text, ...own) => setSign($("svg", signs.get(k) || $(".big")).cloneNode(true), k, a, text, ...own);
  const brief = (text) => text.replace("under ", "<"), short = (k, a) => brief(PLACES[k][a][1]);
  /** Why the ground of the signs is yellow, once beside the first one: the signs themselves are hidden from screen readers. */
  const ground = (k) => DATA.yellow[k] ? `<p class="yellow">${esc(DATA.yellow[k])}</p>` : "";
  /** A sign for each attribute with the figures in words. What has nothing at all shares one line. */
  const pair = (k) => {
    const box = document.createElement("div"), has = KINDS.filter((a) => PLACES[k][a][3]), not = KINDS.filter((a) => !has.includes(a)).map((a) => SHOW[a].name.toLowerCase()), said = new Set();
    box.className = "pair";
    for (const a of has) {
      const one = document.createElement("div");
      one.innerHTML = `<span><h2>${SHOW[a].name}</h2><p>${say(k, a, said)}</p></span>`;
      one.prepend(newSign(k, a, short(k, a))); box.append(one);
    }
    if (!has.length) {
      const one = document.createElement("div"); one.className = "nothing";
      one.innerHTML = `<span><h2>Nothing yet</h2><p>We have no agency data here yet. That does not mean none exists. If you know a source, <a href="${$("#none a").href}">file an issue on GitHub</a>.</p></span>`;
      one.prepend(newSign(k, START)); box.append(one);
    } else if (not.length) box.insertAdjacentHTML("beforeend", `<p class="no-more">No agency data on ${not.length > 1 ? `${not.slice(0, -1).join(", ")} or ` : ""}${not.at(-1)} here yet.</p>`);
    if (has.length) $("span", box).insertAdjacentHTML("beforeend", ground(k));
    return box;
  };

  // ---- the address
  const blank = { view: "home", place: "", source: "", show: START, kind: "", lic: "", says: "", age: "", in: "", file: "", alike: "", osm: "", q: "", at: "", roads: "a", by: "", to: "" }; // to: where to scroll, once
  let state = { ...blank };
  const address = (s) => { const parts = [s.source || s.place || (s.view === "home" ? "map" : s.view), s.show !== START && `show=${WORD[s.show] || s.show}`, s.by && `order=${s.by}`, s.at && `at=${s.at}`, s.roads !== "a" && "roads=main", s.kind && `data=${WORD[s.kind] || s.kind}`, s.lic && `license=${s.lic}`, s.says && `values=${s.says}`, s.age && `from=${s.age}`, s.in && `in=${s.in}`, s.file && "file=1", s.alike && "sharealike=hide", s.osm && "osm=yes", s.q && `q=${encodeURIComponent(s.q)}`].filter(Boolean); return parts.length === 1 && parts[0] === "map" ? location.pathname : `#${parts.join("&")}`; }; // the front page as it starts has the plain address
  const code = (x) => { const k = x.toUpperCase().replace(/^GB$/, "UK").replace(/^PR$/, "US-PR"); return signs.has(k) ? k : ""; };
  const read = (hash) => {
    const s = { ...blank }, letter = (v) => Object.keys(WORD).find((a) => WORD[a] === v) || v;
    for (const part of hash.replace(/^#/, "").split("&").filter(Boolean)) {
      const [k, v] = part.split("=");
      if (v === undefined) {
        const item = document.getElementById(k);
        if (VIEWS.includes(k)) s.view = k;
        else if (k === "map") s.to = "map";
        else if (k === "gaps" || k === "states") { s.view = "regions"; s.by = "missing"; s.to = k === "states" ? "missing-states" : "key"; }
        else if (code(k)) { s.place = code(k); s.view = "place"; }
        else if (NONE[k.toUpperCase()]) { s.at = k.toUpperCase(); s.to = "map"; }
        else if (item?.closest("#list > li")) { s.source = item.closest("#list > li").id; s.view = "sources"; } // also the id of a data set that stands in the entry of another
        else if (OLD.includes(k)) s.view = "regions"; // old names of the signs
        else return null;
      }
      else if (k === "show" && OPEN[letter(v)]) s.show = letter(v);
      else if (k === "order" && v === "missing") { s.by = v; s.to ||= "key"; }
      else if (k === "roads") s.roads = v === "main" ? "m" : "a";
      else if (k === "data") s.kind = letter(v);
      else if (k === "license" || k === "values" || k === "from") s[{ license: "lic", values: "says", from: "age" }[k]] = v;
      else if (k === "in" || k === "at") s[k] = code(v) || (k === "at" && NONE[v.toUpperCase()] ? v.toUpperCase() : "");
      else if (k === "file") s.file = "1";
      else if (k === "sharealike" && v === "hide") s.alike = "1";
      else if (k === "osm" && v === "yes") s.osm = "1";
      else if (k === "q") try { s.q = decodeURIComponent(v); } catch { /* not ours */ }
    }
    if (s.view === "regions" && s.roads === "m") s.view = "openstreetmap"; // the comparison stood there until December 2026
    return tidy(s);
  };
  /** The map, and so the front page, has other choices than the rest of the site. A choice of roads has the map and the comparison with OpenStreetMap. */
  const tidy = (s) => ({ ...s, show: (s.view === "home" ? LAYERS : SHOW)[s.show] ? s.show : s.view === "home" && !LAYERS[START] ? "l" : s.view === "home" ? START : shown, roads: ["home", "openstreetmap"].includes(s.view) ? s.roads : "a", by: s.view === "regions" ? s.by : "" });
  /** Change something. Another view, place or source is a step for the Back button, a filter is not. */
  const go = (change) => {
    const was = state;
    state = tidy({ ...was, ...change });
    const step = ["view", "place", "source"].some((x) => state[x] !== was[x]);
    if (step) history.replaceState({ y: scrollY, link: via }, "");
    via = "";
    history[step ? "pushState" : "replaceState"](null, "", address(state));
    draw(was, step);
  };
  history.scrollRestoration = "manual";
  let via = ""; // the link that was followed: Back returns the focus to it
  const refocus = (link) => { const view = $(`#${state.view}`); ([...$$("a", view)].find((x) => link && x.getAttribute("href") === link && x.getClientRects().length) || $("h1", view)).focus({ preventScroll: true }); };
  addEventListener("popstate", (e) => { const s = read(location.hash); if (s) { const was = state; state = s; draw(was, false); if (s.source) reach(s.source); else { if (e.state || !s.to) scrollTo(0, e.state?.y || 0); if (["view", "place", "source"].some((x) => s[x] !== was[x])) refocus(e.state?.link); } } });

  // ---- the views
  let shown = START, all = {}, map, near;
  const wall = (a) => {
    for (const [k, x] of [...signs, ...few.map((x) => [x.hash.slice(1), x])]) {
      setSign(x.firstElementChild, k, a);
      x.title = `${PLACES[k].name}: ${PLACES[k][a][1] || (PLACES[k][a][3] ? "no share known" : "nothing yet")}${DATA.yellow[k] && PLACES[k][a][3] ? `. ${DATA.yellow[k]}` : ""}`; // a thin sign has no ground
      if (few.includes(x)) x.setAttribute("aria-label", x.title);
    }
    const its = (x) => x.hash.slice(1), some = (x) => PLACES[its(x)][a][3], order = (x, y) => share(its(y), a) - share(its(x), a) || some(y) - some(x) || PLACES[its(x)].name.localeCompare(PLACES[its(y)].name);
    for (const land of $$(".lands section")) { // OPEN_FROM of the road length or more stands open, the rest is behind one fold: as wall() in build.py
      const fold = $(".rest", land), states = $(".by-state .signs", land), both = [...$$(".open > a, .rest .signs > a", land)].sort(order), rest = both.filter((x) => share(its(x), a) < OPEN_FROM);
      $(".open", land).replaceChildren(...both.slice(0, both.length - rest.length)); $(".signs", fold).replaceChildren(...rest);
      if (states) states.append(...[...states.children].sort(order));
      fold.hidden = !rest.length;
      $("summary", fold).textContent = rest.length === both.length ? `All ${rest.length} regions have minimal or no coverage` : `${rest.length} region${rest.length === 1 ? "" : "s"} with minimal or no coverage`;
      const kinds = [0, 0, 0]; for (const x of rest) kinds[PLACES[its(x)][a][0] ? 0 : some(x) ? 1 : 2]++;
      $$(".kinds li", fold).forEach((li, i) => { li.hidden = !kinds[i]; $("b", li).textContent = kinds[i]; });
    }
    const big = $(".big svg"), w = SHOW[a].world;
    big.style.setProperty("--p", w[0] / DATA.road * 100); $("text", big).textContent = brief(w[1]); // the world, never more than three characters
  };
  /** The other order of the signs: over all continents, by the length of road without agency data, in km so that countries can be compared. The states stand apart, in miles, as they are a part of their country. */
  const missing = (a) => {
    const gap = (k) => PLACES[k].road * (1 - share(k, a));
    for (const x of $$("#missing .what")) x.textContent = `${SHOW[a].open} here`;
    for (const box of $$("#missing section")) {
      const states = !!box.id, few = states ? 12 : 24, keys = [...signs.keys()].filter((k) => isState(k) === states && gap(k) >= 1).sort((x, y) => gap(y) - gap(x) || PLACES[x].name.localeCompare(PLACES[y].name));
      $(".signs", box).replaceChildren(...keys.slice(0, all[`missing${states}`] ? keys.length : few).map((k) => {
        const x = document.createElement("a");
        x.href = `#${k}`; x.innerHTML = `${esc(PLACES[k].name)}<b>${len(gap(k), states ? k : "")}</b>`; x.prepend(newSign(k, a)); return x;
      }));
      const more = $("button", box); more.hidden = !!all[`missing${states}`]; more.textContent = `Show all ${keys.length}`;
    }
  };
  const place = (k) => {
    const what = $("#what");
    what.innerHTML = `<p class="crumbs"><a href="#regions">All regions</a>${isState(k) ? '<a href="#US">United States</a>' : k === "US" ? '<a href="#states">By state</a>' : ""}<button type="button" class="text" data-copy="address">Copy link</button></p><h1 tabindex="-1">${esc(PLACES[k].name)}</h1>`;
    what.append(pair(k));
    what.insertAdjacentHTML("beforeend", besideOsm(k));
  };

  // each kind of data has its own places where an entry is made of several data sets: `data-apart`
  const items = $$("#list > li").map((el) => {
    const places = el.dataset.p.split(" "), apart = Object.fromEntries(Object.entries(JSON.parse(el.dataset.apart || "{}")).map(([a, x]) => [a, x.split(" ")]));
    return { el, places, kinds: el.dataset.h.split(" "), at: (a, k) => (apart[a] || places).includes(k), ids: [el.id, ...$$(":scope > span[id]", el).map((x) => x.id)], lic: el.dataset.l.split(" "), says: el.dataset.s.split(" "), age: el.dataset.y, file: !!$(".get :is(.button, .files)", el), alike: el.dataset.a.includes("true"), osm: el.dataset.o.split(" ").every((x) => x === "yes" || x === "permission"),
      text: plain([$(".who", el).textContent, $(".lic", el).textContent, ...$$(".more dl > div:first-child .part", el).map((x) => x.textContent), ...(places.length < 9 ? places.map((k) => PLACES[k]?.name) : [])].join(" ")) };
  });
  const count = {};
  for (const i of items) for (const k of i.places) count[k] = (count[k] || 0) + 1;
  const find = ({ q = "", at = "", kind = "", lic = "", says = "", age = "", file = "", alike = "", osm = "" }) => { const words = plain(q).split(/\s+/).filter(Boolean); return items.filter((i) => (!at || i.places.includes(at)) && (!kind || i.kinds.includes(kind) && (!at || i.at(kind, at))) && (!lic || i.lic.includes(lic)) && (!says || i.says.includes(says)) && (!age || i.age === age) && (!file || i.file) && (!alike || !i.alike) && (!osm || i.osm) && words.every((w) => i.text.includes(w))); };
  const list = () => {
    const { place: k, q, kind, lic, says, age, file, alike, osm } = state, at = k || state.in, fit = find({ q, at, kind, lic, says, age, file, alike, osm }), finer = lic || says || age, some = kind || finer || file || alike || osm, top = find({ at }).length, most = k ? 10 : 12;
    const seen = new Set(all.list ? fit : fit.slice(0, most));
    if (state.source) seen.add(items.find((i) => i.el.id === state.source));
    for (const i of items) {
      i.el.hidden = !seen.has(i);
      $(".own", i.el)?.remove(); // on the page of a state, its own files first
      const files = k && $(`.areas [data-a="${k}"]`, i.el);
      if (files) { const own = document.createElement("span"); own.className = "own files"; own.innerHTML = `<b>Download${$("b", files) ? ` ${esc(PLACES[k].name)}` : ""}:</b>`; own.append(...[...files.children].filter((x) => x.tagName !== "B").map((x) => x.cloneNode(true))); $(".get", i.el).prepend(own); }
      i.el.classList.toggle("wide-source", !!k && (isState(k) ? i.places.filter(isState).length > 1 : i.places.filter((x) => !isState(x)).length > 1));
    }
    if (k) $("#here").append($("#listing")); else $("#lengths").before($("#listing"));
    $("#listing").classList.toggle("few", !!k && top < 4 && !some);
    $("#found").innerHTML = `<b>${fit.length}</b> ${fit.length === 1 ? "source" : "sources"}${fit.length && (some || !k && (q || at)) ? ` of ${k ? top : items.length}` : ""}`;
    $("#found").parentNode.hidden = !fit.length;
    $("#here").hidden = !!k && !fit.length && !any(k) && !top;
    $("#none").hidden = !!fit.length || !!k && !any(k) && !top; // the page of such a region says it at the top
    $("#none").firstChild.textContent = top && (some || q) ? "No source fits these filters. Know one? " : "Nothing here yet. Know a source? ";
    $("#more").hidden = seen.size >= fit.length; $("#more").textContent = `Show all ${fit.length}`;
    for (const [id, v] of [["words", q], ["in", state.in], ["kind", kind], ["lic", lic], ["says", says], ["age", age]]) if ($(`#${id}`) !== document.activeElement || id !== "words") $(`#${id}`).value = v;
    for (const [id, v] of [["file", file], ["no-alike", alike], ["to-osm", osm]]) if ($(`#${id}`)) $(`#${id}`).checked = !!v;
    if (finer) $(".finer").open = true;
    const on = [!k && q, !k && state.in, kind, lic, says, age, file, alike, osm].filter(Boolean).length;
    $("#filters-on").textContent = on ? ` (${on} on)` : "";
  };
  const reach = (id) => { const el = document.getElementById(id); $(".more", el).open = true; el.tabIndex = -1; el.scrollIntoView(); el.focus({ preventScroll: true }); };

  // ---- the maps. What map.js gets and gives: website/map.md
  let coming;
  const load = (src) => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = no; document.head.append(s); });
  const outlines = () => (coming ||= load("outlines.js").then(() => load("map.js")));
  const figures = { places: PLACES, none: NONE, attributes: SHOW, any };
  const onMap = (k) => k.replace(/^US-PR$/, "PR"); // Puerto Rico stands with the US states here, and with the countries on the map
  let facts = {}; // the map's own km by place and its sources, once it is there: `km` and `by` in coverage/coverage.json
  /** The chosen attribute of the picked place out of the chosen roads: the figure of its page where there is one, or else, for trucks and main roads, what the map measures there. For the world the sign says it. */
  const sheet = (k) => {
    $(".atlas").classList.toggle("picked", !!k);
    if (!k) return $("#sheet").replaceChildren();
    const { show: a, roads } = state, main = roads === "m", box = $("#sheet"), one = document.createElement("div"), agencies = SHOW[a] && !main && PLACES[k];
    box.innerHTML = `<h2 class="where">${esc(PLACES[k]?.name || NONE[k])}</h2>`;
    let note = "";
    if (SHOW[a] && !main && NONE[k]) note = `This area has no page here.${k === "AX" ? " Its data is listed under Finland." : ""}`;
    else if (!agencies && !facts.km) note = "Loading the figures.";
    else {
      let p = agencies && PLACES[k][a], words = agencies && say(k, a), part = agencies && share(k, a);
      if (!agencies) {
        const own = SHOW[a] && PLACES[k]?.[a], n = facts.km[onMap(k)] || {}, all = n[roads] || 0, real = n[a + roads] || 0, km = own && !own[0] ? 0 : real; // what no source of the place has lies across the border, and none of it counts if none of it does on all roads
        const fill = own && !own[3] ? 0 : (n[a + (main ? "y" : "x")] || 0) + real - km, more = fill > (km && all / 1000) ? `${len(fill, k)} are general limits or look filled in or modeled` : "";
        part = all && Math.min(km / all, 1); p = [km, km ? percent(part) : "", fill, km || fill];
        words = !all ? "No roads on the map here." : km ? `${len(km, k)} of ${len(all, k)} of ${main ? "main roads" : "road"}.${more ? ` Another ${more}, and are not counted.` : ""}` : more ? `None that count: ${more}.` : "Nothing here yet.";
      }
      one.innerHTML = `<span><h3>${LAYERS[a]}${main ? ", main roads" : ""}</h3><p>${words}</p>${p[0] || p[3] ? ground(k) : ""}</span>`;
      one.prepend(newSign(k, a, brief(p[1]), p, part));
      const pair = document.createElement("div"); pair.className = "pair"; pair.append(one); box.append(pair);
      if (!agencies && DATA.own[`${k} ${a}`]) note = `The map finds less than the agency’s file has: ${DATA.own[`${k} ${a}`]}.`;
    }
    if (note) box.insertAdjacentHTML("beforeend", `<p class="note">${note}</p>`);
    const here = items.filter((i) => (a === ANY ? KINDS.some((x) => i.kinds.includes(x) && i.at(x, k)) : SHOW[a] ? i.kinds.includes(a) && i.at(a, k) : i.ids.some((id) => facts.by?.[a]?.[id]?.includes(k)))), shown = here.slice(0, here.length > 5 ? 4 : 5);
    if (here.length) box.insertAdjacentHTML("beforeend", `<h3>Sources${a === ANY ? "" : ` for ${LAYERS[a].toLowerCase()}`}</h3><ul class="sets">${shown.map(({ el }) => `<li><a href="#${el.id}">${esc($(".who p", el).textContent)}</a> <span>${esc($("h3", el).textContent)}</span></li>`).join("")}</ul>`);
    if (PLACES[k]) box.insertAdjacentHTML("beforeend", `<p><a class="button" href="#${k}">${count[k] ? `See ${count[k] === 1 ? "its source" : `all ${count[k]} sources`}` : "Open its page"}</a></p>`);
  };
  /** The figures of one square, which come from the map. */
  let spot = null;
  const square = () => {
    if (!spot) return;
    const { wide, numbers, place: k } = spot, { show, roads } = state, size = (km) => { const x = inUS(k || "") ? km / MILE : km; return (x < 10 ? Math.round(x * 10) / 10 : Math.round(x)).toLocaleString("en-US"); };
    const unit = inUS(k || "") ? "miles" : "km", all = numbers[roads] || 0, km = numbers[show + roads] || 0, fill = numbers[show + (roads === "a" ? "x" : "y")] || 0, p = (100 * km) / all;
    const what = roads === "m" ? "main roads" : "road", name = OPEN[show];
    $("#square").innerHTML = `<b>${PLACES[k] || NONE[k] ? `${esc(PLACES[k]?.name || NONE[k])}, square` : "Square"} about ${size(wide)} ${unit} wide:</b> ` + (!all ? `no ${what}.` : `${size(all)} ${unit} of ${what}, ` + (km ? `${size(km)} with ${name} (${p < 1 ? "under 1" : p > 99 && p < 99.9 ? "over 99" : Math.round(p)}%).` : `none with ${name}.`) + (fill > all / 200 ? ` On ${size(fill)} ${unit}${km ? " more" : ""} the values are general limits or look filled in or modeled.` : ""));
  };
  /** What the sign beside the headline cannot show: it keeps the last kind that it had, and all roads. */
  const signNote = () => {
    const { show, roads } = state, note = $("#sign-note");
    note.textContent = [!SHOW[show] && `${LAYERS[show]} are only on the map. The signs still show ${SHOW[shown].name.toLowerCase()}.`, roads === "m" && "The signs count all roads."].filter(Boolean).join(" ");
    note.hidden = !note.textContent;
  };
  /** After the text and the signs are on the screen. */
  const painted = () => new Promise((ok) => requestAnimationFrame(() => setTimeout(ok)));
  /** The map by road, or the outlines where that cannot run: without WebGL, without the tiles, or opened as a file. */
  const bigMap = async () => {
    const box = $("#map-box"), options = { ...figures, open: OPEN, tiles: box.dataset.tiles, show: state.show, roads: state.roads, pick: (x) => { if (!x || PLACES[x.code] || NONE[x.code]) go({ at: x?.code || "" }); }, square: (x) => { spot = x; if (x) square(); else $("#square").textContent = "No roads here."; } };
    let made;
    if (location.protocol !== "file:") try { made = await (await import("./roads.js")).mount(box, options); } catch (e) { console.info("The outlines stand in for the detailed map.", e); }
    if (!made) { await outlines(); made = RoadOutlines.mount(box, { ...options, show: SHOW[state.show] ? state.show : START }); }
    if (!made.detailed) { // the outlines have only what has figures by place
      for (const x of $$("#layer input")) x.parentNode.hidden = !SHOW[x.value];
      $("#square").textContent = "This simple map has one shade for each country and US state.";
    }
    $(".wait", box).remove(); root.classList.add(made.detailed ? "detailed-map" : "simple-map");
    return made;
  };
  const drawMaps = async () => {
    const { view, place: k, show, at } = state;
    if (view === "home") {
      sheet(at); square();
      let m;
      try { m = await (map ||= painted().then(bigMap)); } catch (e) {
        console.info("No map.", e);
        $("#square").textContent = ""; $("#map-box").innerHTML = '<p class="wait">The map did not load. The <a href="#regions">regions</a> have the shares by country and US state.</p>';
        return;
      }
      if (state.view !== "home") return;
      if (!m.detailed && (!SHOW[state.show] || state.roads === "m")) return go({ show: SHOW[state.show] ? state.show : START, roads: "a" });
      if (m.facts && facts !== m.facts) { facts = m.facts; sheet(state.at); }
      m.show(state.show); m.roads?.(state.roads); m.select(m.facts ? onMap(state.at) : state.at);
    } else if (view === "place") {
      await outlines();
      if (view !== state.view || k !== state.place) return;
      const a = PLACES[k][show][3] ? show : KINDS.find((x) => PLACES[k][x][3]) || show; // what the place has
      near ||= RoadOutlines.mount($("#near"), { ...figures, show: a, small: true, pick: (x) => x && go({ ...blank, show: state.show, view: "place", place: x.code }) });
      near.show(a); near.select(k);
      $("#near-key").innerHTML = `Share of roads with ${SHOW[a].open}: <span>none ${[0, 1, 2, 3, 4, 5].map((n) => `<i class="k${n}"></i>`).join("")} 60% or more</span>${PLACES[k][a][3] && !PLACES[k][a][0] ? ', <span><i class="ko"></i>only points, filled-in or modeled</span>' : ""}`;
    }
  };

  const draw = (was, moved) => {
    const { view, place: k, source, show, by } = state;
    for (const x of $$(".view")) { x.classList.toggle("on", x.id === view); if (x.id === "place") x.hidden = view !== "place"; }
    root.classList.remove("deep");
    root.dataset.show = SHOW[show] ? show : shown;
    for (const x of $$(`.switch [value="${show}"]`)) x.checked = true;
    $("#main-roads").checked = state.roads === "m";
    const tab = ["openstreetmap", "place"].includes(view) ? "regions" : view === "home" ? "map" : view; // what stands under a tab marks it too
    for (const a of $$("nav a")) if (a.hash === `#${tab}`) a.setAttribute("aria-current", tab === view ? "page" : "true"); else a.removeAttribute("aria-current");
    if (shown !== show && SHOW[show]) wall(show);
    if (view === "openstreetmap" && (state.roads !== osmRoads || $("#osm-order").value !== osmBy)) osmList();
    if (k && (k !== was.place || moved)) place(k);
    if (k !== was.place || source !== was.source || view !== was.view) all = {};
    if (k || view === "sources") list();
    if (view === "regions") { $("#order").value = by; $("#key").classList.toggle("all", !!by); $(".lands").hidden = !!by; $("#missing").hidden = !by; if (by) missing(show); }
    if (SHOW[show]) shown = show;
    if (view === "home") signNote();
    drawMaps();
    const entry = source && $("h3", document.getElementById(source)).textContent;
    document.title = (k ? `${PLACES[k].name}: road data from agencies` : { home: "", regions: "Regions", sources: entry || "Sources", openstreetmap: "Speed limits compared with OpenStreetMap" }[view]) + (k ? "" : view === "home" ? HOME : " | Road Commons");
    if (source && source !== was.source) reach(source);
    else if (moved) { scrollTo(0, 0); $(`#${view} h1`).focus({ preventScroll: true }); }
    if (state.to) { document.getElementById(state.to).scrollIntoView(); state.to = ""; }
  };

  // ---- search: one field for regions and for the words of the sources
  const ALSO = { US: "usa america", UK: "gb great britain england scotland wales", NL: "holland", CZ: "czech republic", KR: "korea seoul", MM: "burma", CI: "ivory coast", AE: "uae dubai", CD: "congo kinshasa", TR: "turkiye", SZ: "swaziland" };
  const cityName = (x) => plain(x).replace(/\bsaint\b/g, "st").replace(/[.']/g, "").replace(/(?<=.{4}) city$/, ""); // St. Louis and Saint Louis, New York and New York City
  const CITIES = Object.entries(DATA.cities).flatMap(([k, list]) => list.split("|").map((x) => ({ k, city: x.split("~")[0], names: x.split("~").map(cityName) })));
  const keys = [...signs.keys()].sort((a, b) => PLACES[a].name.localeCompare(PLACES[b].name));
  const suggest = (text) => {
    const q = plain(text.trim());
    if (!q) return [];
    const rank = (k) => {
      const n = plain(PLACES[k].name);
      return n === q ? 0 : n.startsWith(q) || (inUS(k) || k === "UK") && k.replace("US-", "").toLowerCase() === q ? 1 : (ALSO[k] || "").split(" ").some((w) => q.length > 1 && w.startsWith(q)) ? 2 : n.split(/[\s(]+/).some((w) => w.startsWith(q)) ? 3 : 9;
    };
    const bare = Object.keys(NONE).filter((k) => plain(NONE[k]).split(/[\s(]+/).some((w) => w.startsWith(q)) || plain(NONE[k]).startsWith(q)).slice(0, 2).map((k) => ({ none: k }));
    const found = keys.map((k) => [rank(k), k]).filter(([r]) => r < 9).sort((a, b) => a[0] - b[0] || !!count[b[1]] - !!count[a[1]]).slice(0, 6).map(([, k]) => ({ k })), n = find({ q: text }).length;
    const like = cityName(text.trim()), cities = q.length < 2 ? [] : CITIES.map((c) => [c.names.includes(like) ? 0 : c.names.some((x) => x.startsWith(like)) ? 1 : 9, c]).filter(([r]) => r < 9).sort((a, b) => a[0] - b[0]).slice(0, 4).map(([, c]) => c);
    const first = cities[0]?.names.includes(like) && !found.some((x) => plain(PLACES[x.k].name) === q) ? [...cities, ...found] : [...found, ...cities]; // a city of just that name comes before places that only begin so
    return [...first, ...bare, ...(n ? [{ q: text.trim(), n }] : [])];
  };
  {
    const input = $("#q"), box = document.createElement("ul");
    box.className = "suggest"; box.id = "q-list"; box.hidden = true; box.setAttribute("role", "listbox"); box.setAttribute("aria-label", "Suggestions");
    input.after(box);
    for (const [k, v] of Object.entries({ role: "combobox", "aria-expanded": "false", "aria-controls": box.id, "aria-autocomplete": "list", autocomplete: "off", spellcheck: "false" })) input.setAttribute(k, v);
    let found = [], at = -1;
    const mark = (i) => { at = i; $$("[role=option]", box).forEach((x, j) => x.setAttribute("aria-selected", j === at)); if (i >= 0) input.setAttribute("aria-activedescendant", box.children[i].id); else input.removeAttribute("aria-activedescendant"); };
    const close = () => { box.hidden = true; input.setAttribute("aria-expanded", "false"); mark(-1); };
    const open = () => {
      found = suggest(input.value);
      box.replaceChildren(...found.map((x, i) => {
        const li = document.createElement("li"); li.setAttribute("role", "option"); li.id = `q-${i}`;
        li.innerHTML = x.none ? `${esc(NONE[x.none])} <span>on the map</span>` : x.city ? `${esc(x.city)} <span>${esc(PLACES[x.k].name)}</span>` : x.k ? `${esc(PLACES[x.k].name)}${isState(x.k) ? ", US" : ""} <span>${count[x.k] ? `${count[x.k]} source${count[x.k] > 1 ? "s" : ""}` : "nothing yet"}</span>` : `Sources that mention “${esc(x.q)}” <span>${x.n}</span>`;
        if (x.k) li.prepend(newSign(x.k, PLACES[x.k][state.show][3] ? state.show : KINDS.find((a) => PLACES[x.k][a][3]) || START));
        return li;
      }));
      if (!found.length) box.innerHTML = '<li class="none" role="option" aria-disabled="true">No region or source by that name. Try the state or country.</li>';
      box.hidden = !input.value.trim(); input.setAttribute("aria-expanded", String(!box.hidden)); mark(-1);
    };
    const asked = (new URLSearchParams(location.search).get("q") || "").trim(); // from the search field of license-request.html
    if (asked) { const x = suggest(asked)[0] || { q: asked }; history.replaceState(null, "", location.pathname + address({ ...blank, ...(x.none ? { at: x.none, to: "map" } : x.k ? { view: "place", place: x.k } : { view: "sources", q: x.q }) })); }
    const take = (x) => { if (!x) return; close(); input.value = ""; input.blur(); go({ ...blank, show: state.show, ...(x.none ? { at: x.none, to: "map" } : x.k ? { view: "place", place: x.k } : { view: "sources", q: x.q }) }); };
    input.addEventListener("input", open);
    input.addEventListener("focus", () => input.value && open());
    input.addEventListener("blur", () => setTimeout(close, 120));
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (box.hidden) open(); if (found.length) mark((at + (e.key === "ArrowDown" ? 1 : at < 0 ? 0 : -1) + found.length) % found.length); }
      else if (e.key === "Enter") { e.preventDefault(); if (box.hidden) open(); take(found[Math.max(at, 0)]); }
      else if (e.key === "Escape") { close(); input.value = ""; }
    });
    box.addEventListener("mousedown", (e) => e.preventDefault()); // the field keeps the focus until the click, so that no tap falls through to what lies below
    box.addEventListener("click", (e) => take(found[[...box.children].indexOf(e.target.closest("li"))]));
  }

  // ---- clicks and choices
  const copy = async (button, text) => {
    const was = button.textContent;
    try { await navigator.clipboard.writeText(text); button.textContent = "Copied"; } catch { prompt("Copy this:", text); }
    setTimeout(() => { button.textContent = was; }, 1600);
  };
  for (const line of $$("#list dl .credit-line")) line.insertAdjacentHTML("afterend", ' <button type="button" class="text" data-copy="credit">Copy</button>');
  document.addEventListener("click", (e) => {
    const a = e.target.closest('a[href^="#"]'), b = e.target.closest("button");
    if (a?.className === "skip") { e.preventDefault(); $("#main").focus(); }
    else if (a && !(e.metaKey || e.ctrlKey || e.shiftKey)) { const s = read(a.hash); if (s) { e.preventDefault(); if (!a.hash) scrollTo(0, 0); via = a.getAttribute("href"); go({ ...s, show: state.show }); if (s.source) reach(s.source); } }
    if (!b) return;
    if (b.dataset.copy) copy(b, b.dataset.copy === "address" ? location.href : b.previousElementSibling.textContent);
    else if (b.closest(".osm")) { const t = osmTables.find((x) => x.box.contains(b)), top = t.box.offsetTop; for (const x of osmTables) if (x.box.offsetTop === top) x.all = true; osmList(); const row = $$("tbody tr", t.box)[11]; row.tabIndex = -1; row.focus({ preventScroll: true }); }
    else if (b.id === "more") { const next = items.filter((i) => !i.el.hidden).length; all.list = true; list(); const el = items.filter((i) => !i.el.hidden)[next].el; $("a, summary", el).focus({ preventScroll: true }); }
    else if (b.closest("#missing")) { const box = b.parentNode, next = $$(".signs a", box).length; all[`missing${!!box.id}`] = true; missing(state.show); $$(".signs a", box)[next].focus({ preventScroll: true }); }
  });
  document.addEventListener("change", (e) => { const x = e.target; if (x.closest(".switch")) go({ show: x.value }); else if (x.id === "main-roads" || x.id === "osm-main") go({ roads: x.checked ? "m" : "a" }); else if (x.id === "order") go({ by: x.value }); else if (x.id === "osm-order") osmList(); });
  const FILTER = { words: "q", in: "in", kind: "kind", lic: "lic", says: "says", age: "age", file: "file", "no-alike": "alike", "to-osm": "osm" };
  $(".find").addEventListener("submit", (e) => e.preventDefault());
  $(".find").addEventListener("input", (e) => { const t = e.target; all.list = false; const y = scrollY; state = { ...state, source: "" }; go({ [FILTER[t.id]]: t.type === "checkbox" ? (t.checked ? "1" : "") : t.value.trim() }); scrollTo(0, y); });

  if (phone.matches) for (const x of $$(".filters")) x.open = false;
  phone.addEventListener("change", () => { if (!phone.matches) $(".filters").open = true; }); // its line is hidden there
  state = read(location.hash) || { ...blank };
  if (!calm.matches) root.classList.add("moves");
  draw(blank, false);
  if (state.source) reach(state.source);
})();
