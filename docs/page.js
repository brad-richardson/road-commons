"use strict";
/* All content is in index.html. This file shows one view at a time, switches between the attributes, filters the list of sources and puts together the page of a place.
   The address names what is shown: #places #gaps #states #map #sources, a place (#NO, #US-FL) or a source by its id, and then &show=traffic&data=l&license=pd&values=c&from=old&in=NO&file=1&q=toronto&at=NO */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement, DATA = JSON.parse($("#figures").textContent), PLACES = DATA.places, NONE = DATA.none, SHOW = DATA.attributes;
  const WORD = { l: "limits", v: "traffic", t: "trucks", n: "lanes", s: "surface", r: "attributes" }; // of an attribute, in the address; without one its letter is used
  const LAYERS = Object.fromEntries([...$("#layer").options].map((x) => [x.value, x.text])); // SHOW and what only the map has
  const VIEWS = ["places", "gaps", "states", "map", "sources"], LONG = 20, MILE = 1.609344;
  const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 44rem)");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const plain = (s) => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const isState = (k) => k.startsWith("US-"), inUS = (k) => k === "US" || isState(k);

  // ---- figures
  const share = (k, a) => Math.min(PLACES[k][a][0] / PLACES[k].r, 1);
  const any = (k) => Object.keys(SHOW).some((a) => PLACES[k][a][3]);
  const len = (km, k) => {
    const x = inUS(k) ? km / MILE : km, unit = inUS(k) ? "miles" : "km", step = x < 1000 ? 1 : x < 1e4 ? 100 : 1000;
    return x >= 1e6 ? `${(x / 1e6).toFixed(1)} million ${unit}` : `${(Math.round(x / step) * step).toLocaleString("en-US")} ${unit}`;
  };
  const percent = (part) => (part < 0.01 ? "under 1%" : `${Math.round(100 * part)}%`);
  /** What a place has of one attribute, in words. */
  const say = (k, a) => {
    const [km, , other, some] = PLACES[k][a], road = PLACES[k].r;
    const more = other ? `${len(other, k)} ${a === "l" ? "look filled in or modeled" : "are modeled or one value for a group of roads"}` : "", [kind, why] = DATA.more[`${k} ${a}`] || ["road"];
    const from = (DATA.from[`${k} ${a}`] ? ` ${DATA.from[`${k} ${a}`]}` : "") + (DATA.bare.includes(`${k} ${a}`) ? ' <span class="detailed">The data has no road lines, so the coverage map cannot show it.</span>' : "");
    if (km) return (km > road ? `${len(km, k)}, more than the official total of ${len(road, k)}.` : `${len(km, k)} of ${len(road, k)} of ${kind}.`) + (why ? ` ${why.replace("{}", len(other, k))}` : more ? ` Another ${more}, and are not counted.` : "") + from;
    return more ? `None that count: ${more}.${from}` : some ? "Only points along the road, without a length." : "Nothing open yet.";
  };

  /** What the agencies' limits add to those of OpenStreetMap, both measured on the map: two digits are as good as that is. */
  const about = (km, k) => { const x = inUS(k) ? km / MILE : km, unit = inUS(k) ? "miles" : "km"; return x < 100 ? `under 100 ${unit}` : `about ${x >= 1e6 ? `${(x / 1e6).toFixed(1)} million` : (+x.toPrecision(2)).toLocaleString("en-US")} ${unit}`; };
  const besideOsm = (k) => {
    const [there, added] = DATA.osm[k] || [];
    return there ? `<div class="beside"><p>OpenStreetMap, by way of Overture, has speed limits on ${about(there, k)} of road here; the agencies' data adds ${about(added, k)}.</p><p class="note">${$("#osm-credit").innerHTML}</p></div>` : "";
  };

  // ---- signs: build.py draws them, here they only change
  const setSign = (svg, k, a, text, p = PLACES[k][a], part = share(k, a)) => {
    const use = $("use", svg), shape = use.getAttribute("href").split("-")[0];
    use.setAttribute("href", shape + (p[0] ? "" : p[3] ? "-d" : "-n"));
    if (p[0]) svg.style.setProperty("--p", Math.max(100 * part, 3));
    if (text !== undefined) { $("text", svg).textContent = text; svg.setAttribute("class", `sign${text.length > 2 ? ` c${text.length}` : ""}`); }
    return svg;
  };
  const signs = new Map($$("#places .signs a").map((x) => [x.hash.slice(1), x])), WORLD = "world"; // the world is shown like a place
  PLACES[WORLD] = { n: "The world", r: DATA.road, ...Object.fromEntries(Object.keys(SHOW).map((a) => [a, SHOW[a].world])) };
  const newSign = (k, a, text, ...own) => setSign($("svg", signs.get(k) || $(".big")).cloneNode(true), k, a, text, ...own);
  const brief = (text) => text.replace("under ", "<"), short = (k, a) => brief(PLACES[k][a][1]);
  /** A sign for each attribute with the figures in words. */
  const pair = (k) => {
    const box = document.createElement("div");
    box.className = "pair";
    for (const a in SHOW) {
      const one = document.createElement("div");
      one.innerHTML = `<span><h2>${SHOW[a].name}</h2><p>${say(k, a)}</p></span>`;
      one.prepend(newSign(k, a, short(k, a))); box.append(one);
    }
    return box;
  };

  // ---- the address
  const blank = { view: "places", place: "", source: "", show: "l", kind: "", lic: "", says: "", age: "", in: "", file: "", q: "", at: "", roads: "a" };
  let state = { ...blank };
  const address = (s) => "#" + [s.source || s.place || s.view, s.show !== "l" && `show=${WORD[s.show] || s.show}`, s.at && `at=${s.at}`, s.roads !== "a" && "roads=main", s.kind && `data=${WORD[s.kind] || s.kind}`, s.lic && `license=${s.lic}`, s.says && `values=${s.says}`, s.age && `from=${s.age}`, s.in && `in=${s.in}`, s.file && "file=1", s.q && `q=${encodeURIComponent(s.q)}`].filter(Boolean).join("&");
  const code = (x) => { const k = x.toUpperCase().replace(/^GB$/, "UK").replace(/^PR$/, "US-PR"); return signs.has(k) ? k : ""; };
  const read = (hash) => {
    const s = { ...blank }, letter = (v) => Object.keys(WORD).find((a) => WORD[a] === v) || v;
    for (const part of hash.replace(/^#/, "").split("&").filter(Boolean)) {
      const [k, v] = part.split("=");
      if (v === undefined) {
        const item = document.getElementById(k);
        if (VIEWS.includes(k)) s.view = k;
        else if (code(k)) { s.place = code(k); s.view = "place"; }
        else if (NONE[k.toUpperCase()]) { s.view = "map"; s.at = k.toUpperCase(); }
        else if (item?.parentNode.id === "list") { s.source = k; s.view = "sources"; }
        else if (k !== "coverage") return null; // the old name of the first view
      }
      else if (k === "show" && LAYERS[letter(v)]) s.show = letter(v);
      else if (k === "roads") s.roads = v === "main" ? "m" : "a";
      else if (k === "data") s.kind = letter(v);
      else if (k === "license" || k === "values" || k === "from") s[{ license: "lic", values: "says", from: "age" }[k]] = v;
      else if (k === "in" || k === "at") s[k] = code(v) || (k === "at" && NONE[v.toUpperCase()] ? v.toUpperCase() : "");
      else if (k === "file") s.file = "1";
      else if (k === "q") try { s.q = decodeURIComponent(v); } catch { /* not ours */ }
    }
    return tidy(s);
  };
  /** Only the map has all layers and a choice of roads. */
  const tidy = (s) => (s.view === "map" ? s : { ...s, show: SHOW[s.show] ? s.show : "l", roads: "a" });
  /** Change something. Another view, place or source is a step for the Back button, a filter is not. */
  const go = (change) => {
    const was = state;
    state = tidy({ ...was, ...change });
    const step = ["view", "place", "source"].some((x) => state[x] !== was[x]);
    if (step) history.replaceState({ y: scrollY }, "");
    history[step ? "pushState" : "replaceState"](null, "", address(state));
    draw(was, step);
  };
  history.scrollRestoration = "manual";
  addEventListener("popstate", (e) => { const s = read(location.hash); if (s) { const was = state; state = s; draw(was, false); if (s.source) reach(s.source); else scrollTo(0, e.state?.y || 0); } });

  // ---- the views
  let shown = "l", all = {}, map, near;
  const wall = (a) => {
    for (const [k, x] of signs) {
      if (!any(k)) continue;
      setSign(x.firstElementChild, k, a);
      x.title = `${PLACES[k].n}: ${PLACES[k][a][1] || (PLACES[k][a][3] ? "no share known" : "nothing yet")}`;
    }
    for (const box of $$("#places .signs:not(.blanks)")) box.append(...[...box.children].sort((x, y) => { const [i, j] = [x, y].map((z) => z.hash.slice(1)); return share(j, a) - share(i, a) || any(j) - any(i) || PLACES[j].r - PLACES[i].r; }));
    const big = $(".big svg"), w = SHOW[a].world;
    big.style.setProperty("--p", w[0] / DATA.road * 100); $("text", big).textContent = w[1]; // the world, never more than three characters
  };
  const gaps = (a) => {
    const by = $("#order").value, gap = (k) => PLACES[k].r * (1 - share(k, a));
    for (const box of $$(".ledger")) {
      const rows = $$("tbody tr", box), name = (r) => PLACES[r.id].n;
      rows.sort((x, y) => (by === "gap" ? gap(y.id) - gap(x.id) : by === "share" ? share(y.id, a) - share(x.id, a) : 0) || name(x).localeCompare(name(y)));
      rows.forEach((r, i) => { r.hidden = !all[box.id] && i >= LONG; });
      $("tbody", box).append(...rows);
      const more = $("button", box);
      more.hidden = all[box.id] || rows.length <= LONG; more.textContent = `Show all ${rows.length}`;
    }
  };
  const place = (k) => {
    const what = $("#what");
    what.innerHTML = `<p class="crumbs"><a href="#places">All places</a>${isState(k) ? '<a href="#US">United States</a>' : k === "US" ? '<a href="#states">By state</a>' : ""}<button type="button" class="text" data-copy="address">Copy link</button></p><h1 tabindex="-1">${esc(PLACES[k].n)}</h1>`;
    what.append(pair(k));
    what.insertAdjacentHTML("beforeend", besideOsm(k));
  };

  const items = $$("#list > li").map((el) => { const places = el.dataset.p.split(" "); return { el, places, kinds: el.dataset.h.split(" "), lic: el.dataset.l.split(" "), says: el.dataset.s.split(" "), age: el.dataset.y, file: !!$(".get :is(.button, .files)", el), text: plain([$(".who", el).textContent, $(".lic", el).textContent, ...(places.length < 9 ? places.map((k) => PLACES[k]?.n) : [])].join(" ")) }; });
  const count = {};
  for (const i of items) for (const k of i.places) count[k] = (count[k] || 0) + 1;
  const find = ({ q = "", at = "", kind = "", lic = "", says = "", age = "", file = "" }) => { const words = plain(q).split(/\s+/).filter(Boolean); return items.filter((i) => (!at || i.places.includes(at)) && (!kind || i.kinds.includes(kind)) && (!lic || i.lic.includes(lic)) && (!says || i.says.includes(says)) && (!age || i.age === age) && (!file || i.file) && words.every((w) => i.text.includes(w))); };
  const list = () => {
    const { place: k, q, kind, lic, says, age, file } = state, at = k || state.in, fit = find({ q, at, kind, lic, says, age, file }), finer = lic || says || age, some = kind || finer || file, top = find({ at }).length, most = k ? 10 : 12;
    const seen = new Set(all.list ? fit : fit.slice(0, most));
    if (state.source) seen.add(items.find((i) => i.el.id === state.source));
    for (const i of items) {
      i.el.hidden = !seen.has(i);
      $(".own", i.el)?.remove(); // on the page of a state, its own files first
      const files = k && $(`.regions [data-a="${k}"]`, i.el);
      if (files) { const own = document.createElement("span"); own.className = "own files"; own.innerHTML = `<b>Download${$("b", files) ? ` ${esc(PLACES[k].n)}` : ""}:</b>`; own.append(...[...files.children].filter((x) => x.tagName !== "B").map((x) => x.cloneNode(true))); $(".get", i.el).prepend(own); }
      i.el.classList.toggle("wide-source", !!k && (isState(k) ? i.places.filter(isState).length > 1 : i.places.filter((x) => !isState(x)).length > 1));
    }
    if (k) $("#here").append($("#listing")); else $("#lengths").before($("#listing"));
    $("#listing").classList.toggle("few", !!k && top < 4 && !some);
    $("#found").innerHTML = `<b>${fit.length}</b> ${fit.length === 1 ? "source" : "sources"}${fit.length && (some || !k && (q || at)) ? ` of ${k ? top : items.length}` : ""}`;
    $("#found").parentNode.hidden = !fit.length;
    $("#none").hidden = !!fit.length;
    $("#none").firstChild.textContent = top && (some || q) ? "No source fits these filters. Know one? " : "Nothing here yet. Know a source? ";
    $("#more").hidden = seen.size >= fit.length; $("#more").textContent = `Show all ${fit.length}`;
    for (const [id, v] of [["words", q], ["in", state.in], ["kind", kind], ["lic", lic], ["says", says], ["age", age]]) if ($(`#${id}`) !== document.activeElement || id !== "words") $(`#${id}`).value = v;
    if ($("#file")) $("#file").checked = !!file;
    if (finer) $(".finer").open = true;
    const on = [!k && q, !k && state.in, kind, lic, says, age, file].filter(Boolean).length;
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
  /** The chosen attribute of a place out of the chosen roads: from the agencies' lengths where there are any, or else as the map measures it. */
  const sheet = (k) => {
    const { show: a, roads } = state, main = roads === "m", box = $("#sheet"), one = document.createElement("div"), agencies = SHOW[a] && !main && PLACES[k];
    box.innerHTML = `<h2 class="where">${esc(PLACES[k]?.n || NONE[k])}</h2>`;
    let note = "";
    if (SHOW[a] && !main && NONE[k]) note = `No share here: our reference for road totals, the CIA World Factbook, has no figure for this place.${k === "AX" ? " Its data is listed under Finland." : ""}`;
    else if (!agencies && !facts.km) note = "Loading the figures.";
    else {
      let p = agencies && PLACES[k][a], words = agencies && say(k, a), part = agencies && share(k, a);
      if (!agencies) {
        const n = facts.km[onMap(k)] || {}, all = n[roads] || 0, km = n[a + roads] || 0, fill = n[a + (main ? "y" : "x")] || 0, more = fill ? `${len(fill, k)} look filled in or modeled` : "";
        part = all && Math.min(km / all, 1); p = [km, km ? percent(part) : "", fill, km || fill];
        words = !all ? "No roads on the map here." : km ? `${len(km, k)} of ${len(all, k)} of ${main ? "main roads" : "road"}.${more ? ` Another ${more}, and are not counted.` : ""}` : more ? `None that count: ${more}.` : "Nothing open yet.";
      }
      one.innerHTML = `<span><h3>${LAYERS[a]}${main ? ", main roads" : ""}</h3><p>${words}</p></span>`;
      one.prepend(newSign(k, a, brief(p[1]), p, part));
      const pair = document.createElement("div"); pair.className = "pair"; pair.append(one); box.append(pair);
      note = agencies ? "This figure uses the agencies' own lengths. The map measures each square itself, so the two can differ." : "Measured on the map, out of the roads in Overture. It is not comparable with the figures of the other pages.";
    }
    box.insertAdjacentHTML("beforeend", `<p class="note${agencies ? " detailed" : ""}">${note}</p>`);
    if (k === WORLD) { box.insertAdjacentHTML("beforeend", "<p>Pick a country or US state for its own figures.</p>"); return; }
    const here = items.filter((i) => (SHOW[a] ? i.kinds.includes(a) && i.places.includes(k) : facts.by?.[a]?.[i.el.id]?.includes(k))), shown = here.slice(0, here.length > 5 ? 4 : 5);
    if (here.length) box.insertAdjacentHTML("beforeend", `<h3>Sources for ${LAYERS[a].toLowerCase()}</h3><ul class="sets">${shown.map(({ el }) => `<li><a href="#${el.id}">${esc($(".who p", el).textContent)}</a> <span>${esc($("h3", el).textContent)}</span></li>`).join("")}</ul>`);
    if (PLACES[k]) box.insertAdjacentHTML("beforeend", `<p><a class="button" href="#${k}">${count[k] ? `See ${count[k] === 1 ? "its source" : `all ${count[k]} sources`}` : "Open its page"}</a></p>`);
  };
  /** The figures of one square, which come from the map. */
  let spot = null;
  const square = () => {
    if (!spot) return;
    const { wide, numbers, place: k } = spot, { show, roads } = state, size = (km) => { const x = inUS(k || "") ? km / MILE : km; return (x < 10 ? Math.round(x * 10) / 10 : Math.round(x)).toLocaleString("en-US"); };
    const unit = inUS(k || "") ? "miles" : "km", all = numbers[roads] || 0, km = numbers[show + roads] || 0, fill = numbers[show + (roads === "a" ? "x" : "y")] || 0, p = (100 * km) / all;
    const what = roads === "m" ? "main roads" : "road", name = LAYERS[show].toLowerCase();
    $("#square").innerHTML = `<b>${PLACES[k] || NONE[k] ? `${esc(PLACES[k]?.n || NONE[k])}, square` : "Square"} about ${size(wide)} ${unit} wide:</b> ` + (!all ? `no ${what}.` : `${size(all)} ${unit} of ${what}, ` + (km ? `${size(km)} with open ${name} (${p < 1 ? "under 1" : p > 99 && p < 99.9 ? "over 99" : Math.round(p)}%).` : `none with open ${name}.`) + (fill > all / 200 ? ` On ${size(fill)} ${unit}${km ? " more" : ""} the values look filled in or modeled.` : ""));
  };
  /** The map by road, or the outlines where that cannot run: without WebGL, without the tiles, or opened as a file. */
  const bigMap = async () => {
    const box = $("#map-box"), options = { ...figures, names: LAYERS, tiles: box.dataset.tiles, show: state.show, roads: state.roads, pick: (x) => { if (!x || PLACES[x.code] || NONE[x.code]) go({ at: x?.code || "" }); }, square: (x) => { spot = x; if (x) square(); else $("#square").textContent = "No roads here."; } };
    let made;
    if (location.protocol !== "file:") try { made = await (await import("./roads.js")).mount(box, options); } catch (e) { console.info("The outlines stand in for the detailed map.", e); }
    if (!made) { await outlines(); made = RoadOutlines.mount(box, { ...options, show: SHOW[state.show] ? state.show : "l" }); }
    if (!made.detailed) $("#layer").replaceChildren(...[...$("#layer").options].filter((x) => SHOW[x.value])); // the outlines have only what has figures by place
    $(".wait", box).remove(); root.classList.add(made.detailed ? "detailed-map" : "simple-map");
    return made;
  };
  const drawMaps = async () => {
    const { view, place: k, show, at } = state;
    if (view === "map") {
      sheet(at || WORLD); square();
      const m = await (map ||= bigMap());
      if (state.view !== "map") return;
      if (!m.detailed && (!SHOW[state.show] || state.roads === "m")) return go({ show: SHOW[state.show] ? state.show : "l", roads: "a" });
      if (m.facts && facts !== m.facts) { facts = m.facts; sheet(state.at || WORLD); }
      m.show(state.show); m.roads?.(state.roads); m.select(m.facts ? onMap(state.at) : state.at);
    } else if (view === "place") {
      await outlines();
      if (view !== state.view || k !== state.place) return;
      const a = PLACES[k][show][3] ? show : Object.keys(SHOW).find((x) => PLACES[k][x][3]) || show; // what the place has
      near ||= RoadOutlines.mount($("#near"), { ...figures, show: a, small: true, pick: (x) => x && go({ ...blank, show: state.show, view: "place", place: x.code }) });
      near.show(a); near.select(k);
      $("#near-key").innerHTML = `Share of roads with open ${SHOW[a].name.toLowerCase()}: <span>none ${[0, 1, 2, 3, 4, 5].map((n) => `<i class="k${n}"></i>`).join("")} 60% or more</span>${PLACES[k][a][3] && !PLACES[k][a][0] ? ', <span><i class="ko"></i>only points, filled-in or modeled</span>' : ""}`;
    }
  };

  const draw = (was, moved) => {
    const { view, place: k, source, show } = state, at = view === "states" ? "gaps" : view;
    for (const x of $$(".view")) { x.classList.toggle("on", x.id === at); if (x.id === "place") x.hidden = at !== "place"; }
    root.classList.remove("deep");
    root.dataset.show = SHOW[show] ? show : "l";
    for (const x of $$(`.switch [value="${show}"]`)) x.checked = true;
    $("#layer").value = show; $("#main-roads").checked = state.roads === "m";
    for (const a of $$("nav a, .tabs a")) { const to = a.hash.slice(1); if (to === view || a.closest("nav") && to === at) a.setAttribute("aria-current", a.closest("nav") ? "page" : "true"); else a.removeAttribute("aria-current"); }
    if (shown !== show && SHOW[show]) wall(show);
    if (at === "gaps") { gaps(show); $("#countries").hidden = view === "states"; $("#states").hidden = view !== "states"; }
    if (k && (k !== was.place || moved)) place(k);
    if (k !== was.place || source !== was.source || view !== was.view) all = {};
    if (k || view === "sources") list();
    if (SHOW[show]) shown = show;
    drawMaps();
    const entry = source && $("h3", document.getElementById(source)).textContent;
    document.title = (k ? `${PLACES[k].n}: open speed limits and traffic volumes` : { places: "", gaps: "Biggest gaps", states: "Biggest gaps, US states", map: "Coverage map", sources: entry || "Sources" }[view]) + (k ? "" : view === "places" ? "Road Commons: open speed limits and traffic volumes" : " | Road Commons");
    if (source && source !== was.source) reach(source);
    else if (moved) { scrollTo(0, 0); $(`#${at} h1`).focus({ preventScroll: true }); }
  };

  // ---- search: one field for places and for the words of the sources
  const ALSO = { US: "usa america", UK: "gb great britain england scotland wales", NL: "holland", CZ: "czech republic", KR: "korea seoul", MM: "burma", CI: "ivory coast", AE: "uae dubai", CD: "congo kinshasa", TR: "turkiye", SZ: "swaziland" };
  const CITIES = Object.entries(DATA.cities).flatMap(([k, list]) => list.split("|").map((x) => ({ k, city: x.split("~")[0], names: x.split("~").map(plain) })));
  const keys = [...signs.keys()].sort((a, b) => PLACES[a].n.localeCompare(PLACES[b].n));
  const suggest = (text) => {
    const q = plain(text.trim());
    if (!q) return [];
    const rank = (k) => {
      const n = plain(PLACES[k].n);
      return n === q ? 0 : n.startsWith(q) || (inUS(k) || k === "UK") && k.replace("US-", "").toLowerCase() === q ? 1 : (ALSO[k] || "").split(" ").some((w) => q.length > 1 && w.startsWith(q)) ? 2 : n.split(/[\s(]+/).some((w) => w.startsWith(q)) ? 3 : 9;
    };
    const bare = Object.keys(NONE).filter((k) => plain(NONE[k]).split(/[\s(]+/).some((w) => w.startsWith(q)) || plain(NONE[k]).startsWith(q)).slice(0, 2).map((k) => ({ none: k }));
    const found = keys.map((k) => [rank(k), k]).filter(([r]) => r < 9).sort((a, b) => a[0] - b[0] || !!count[b[1]] - !!count[a[1]]).slice(0, 6).map(([, k]) => ({ k })), n = find({ q: text }).length;
    const cities = q.length < 2 ? [] : CITIES.map((c) => [c.names.includes(q) ? 0 : c.names.some((x) => x.startsWith(q)) ? 1 : 9, c]).filter(([r]) => r < 9).sort((a, b) => a[0] - b[0]).slice(0, 4).map(([, c]) => c);
    const first = cities[0]?.names.includes(q) && !found.some((x) => plain(PLACES[x.k].n) === q) ? [...cities, ...found] : [...found, ...cities]; // a city of just that name comes before places that only begin so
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
        li.innerHTML = x.none ? `${esc(NONE[x.none])} <span>no road total</span>` : x.city ? `${esc(x.city)} <span>${esc(PLACES[x.k].n)}</span>` : x.k ? `${esc(PLACES[x.k].n)}${isState(x.k) ? ", US" : ""} <span>${count[x.k] ? `${count[x.k]} source${count[x.k] > 1 ? "s" : ""}` : "nothing yet"}</span>` : `Sources that mention “${esc(x.q)}” <span>${x.n}</span>`;
        if (x.k) li.prepend(newSign(x.k, PLACES[x.k][state.show][3] ? state.show : Object.keys(SHOW).find((a) => PLACES[x.k][a][3]) || "l"));
        return li;
      }));
      if (!found.length) box.innerHTML = '<li class="none" role="option" aria-disabled="true">No place or source by that name. Try the state or country.</li>';
      box.hidden = !input.value.trim(); input.setAttribute("aria-expanded", String(!box.hidden)); mark(-1);
    };
    const asked = (new URLSearchParams(location.search).get("q") || "").trim(); // from the search field of license-request.html
    if (asked) { const x = suggest(asked)[0] || { q: asked }; history.replaceState(null, "", location.pathname + address({ ...blank, ...(x.none ? { view: "map", at: x.none } : x.k ? { view: "place", place: x.k } : { view: "sources", q: x.q }) })); }
    const take = (x) => { if (!x) return; close(); input.value = ""; input.blur(); go({ ...blank, show: state.show, ...(x.none ? { view: "map", at: x.none } : x.k ? { view: "place", place: x.k } : { view: "sources", q: x.q }) }); };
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
    else if (a && !(e.metaKey || e.ctrlKey || e.shiftKey)) { const s = read(a.hash); if (s) { e.preventDefault(); go({ ...s, show: state.show }); if (s.source) reach(s.source); } }
    if (!b) return;
    if (b.getAttribute("aria-controls") === "query") b.setAttribute("aria-expanded", $("#query").classList.toggle("open"));
    else if (b.dataset.copy) copy(b, b.dataset.copy === "address" ? location.href : b.dataset.copy === "example" ? $("#example").textContent : b.previousElementSibling.textContent);
    else if (b.id === "more") { const next = items.filter((i) => !i.el.hidden).length; all.list = true; list(); const el = items.filter((i) => !i.el.hidden)[next].el; $("a, summary", el).focus({ preventScroll: true }); }
    else if (b.parentNode.className === "ledger") { const box = b.parentNode; all[box.id] = true; gaps(state.show); $$("tbody a", box)[LONG].focus({ preventScroll: true }); }
  });
  document.addEventListener("change", (e) => { const x = e.target; if (x.id === "layer" || x.closest(".switch")) go({ show: x.value }); else if (x.id === "main-roads") go({ roads: x.checked ? "m" : "a" }); else if (x.id === "order") gaps(state.show); });
  const FILTER = { words: "q", in: "in", kind: "kind", lic: "lic", says: "says", age: "age", file: "file" };
  $(".find").addEventListener("submit", (e) => e.preventDefault());
  $(".find").addEventListener("input", (e) => { const t = e.target; all.list = false; const y = scrollY; state = { ...state, source: "" }; go({ [FILTER[t.id]]: t.id === "file" ? (t.checked ? "1" : "") : t.value.trim() }); scrollTo(0, y); });

  if (phone.matches) for (const x of $$(".rest, .filters")) x.open = false;
  phone.addEventListener("change", () => { if (!phone.matches) $(".filters").open = true; }); // its line is hidden there
  state = read(location.hash) || { ...blank };
  if (!calm.matches) root.classList.add("moves");
  draw(blank, false);
  if (state.source) reach(state.source);
})();
