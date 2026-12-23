"use strict";
// The page works without this file: it switches the maps, reads out a place and filters the list.
const $ = (id) => document.getElementById(id);
const figures = JSON.parse($("figures").textContent), maps = document.querySelector(".maps");
const num = (x) => Math.round(x).toLocaleString("en-US"), THEME = { l: "Speed limits", v: "Traffic volumes" };
const picked = {};

function words(key, theme, unit, per) {
  const [km, share, other, any] = figures[key][theme];
  const extra = other ? `${num(other / per)} ${unit} ${theme === "l" ? "that look filled in or modeled" : "modeled or given to groups of roads"}` : "";
  if (km) return `${share} of road length, ${num(km / per)} ${unit}` + (extra ? `, plus ${extra}` : "");
  return extra ? `only ${extra}` : any ? "count points or signs, without a length" : "nothing open yet";
}

function read(map, el) {
  const out = $(map + "-read"), key = el.dataset.k, f = figures[key], us = map === "us";
  document.querySelectorAll(`#${map} .on`).forEach((x) => x.classList.remove("on"));
  el.classList.add("on");
  if (el.tagName === "path") el.parentNode.append(el, ...el.parentNode.querySelectorAll("circle")); // on top of its neighbors
  picked[map] = el;
  out.replaceChildren();
  const name = document.createElement("strong");
  name.textContent = f ? f.n : el.dataset.n;
  const theme = maps.dataset.show;
  out.append(name, `. ${THEME[theme]}: ${f ? words(key, theme, us ? "miles" : "km", us ? 1.609344 : 1) : "nothing open yet"}. `);
  if (f && [...$("place").options].some((o) => o.value === key)) {
    const go = document.createElement("button");
    go.type = "button";
    go.textContent = "See its sources";
    go.onclick = () => { $("place").value = key; $("words").value = ""; filter(); $("sources").scrollIntoView(); $("place").focus({ preventScroll: true }); };
    out.append(go);
  }
}

for (const map of ["world", "us"]) {
  let held = false; // after a click the place stays, so that its button can be reached
  const at = (e) => e.target.closest("[data-k]");
  $(map).addEventListener("pointermove", (e) => { const el = at(e); if (el && !held && e.pointerType === "mouse" && el !== picked[map]) read(map, el); });
  $(map).addEventListener("click", (e) => { const el = at(e); held = !!el && !(held && el === picked[map]); if (el) read(map, el); });
}

function show() {
  maps.dataset.show = document.querySelector("[name=theme]:checked").value;
  for (const map in picked) read(map, picked[map]);
}
document.querySelectorAll("[name=theme]").forEach((x) => x.addEventListener("change", show));

const items = [...$("list").children].map((el) => ({ el, places: el.dataset.p.split(" "), text: el.textContent.toLowerCase() }));
const FIRST = 8;
let all = false;
function filter() {
  const place = $("place").value, find = $("words").value.trim().toLowerCase().split(/\s+/);
  const fit = items.filter((i) => (!place || i.places.includes(place)) && find.every((w) => i.text.includes(w)));
  const shown = new Set(all ? fit : fit.slice(0, FIRST));
  for (const i of items) i.el.hidden = !shown.has(i);
  $("found").textContent = fit.length ? `${fit.length} data set${fit.length === 1 ? "" : "s"}${shown.size < fit.length ? `, first ${shown.size} shown` : ""}` : "None found. Try another place or word.";
  $("more").hidden = shown.size >= fit.length;
  $("more").textContent = `Show all ${fit.length}`;
}
for (const id of ["place", "words"]) $(id).addEventListener("input", () => { all = false; filter(); });
$("more").onclick = () => { const next = items.find((i) => i.el.hidden); all = true; filter(); next?.el.querySelector("summary")?.focus({ preventScroll: true }); };
show();
filter();
