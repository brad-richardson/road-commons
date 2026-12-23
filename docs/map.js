"use strict";
/* The outlines of countries and US states, one shade for each: the small map on the page of a place, and the Map view where the detailed map (roads.js) cannot run.
   What page.js passes in and expects back is in website/map.md of the repo that builds this site. */
(() => {
  const NS = "http://www.w3.org/2000/svg", M = window.OUTLINES, HOME = [250, 330, 9650, 5190];
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`), isState = (k) => k.startsWith("US-");

  const mount = (box, { places, none, attributes, any, show, pick, small = false }) => {
    /** 1 to 5 by share, o: only points, filled-in or modeled values, 0: nothing */
    const shade = (k) => { const p = places[k]?.[show]; return !p ? 0 : p[0] ? 1 + [0.01, 0.1, 0.3, 0.6].filter((s) => p[0] / places[k].r >= s).length : p[3] ? "o" : 0; };
    const svg = document.createElementNS(NS, "svg"), id = `${box.id}-hatch`, path = ([k, p]) => `<path data-k="${esc(k)}" d="${p.d}"/>`;
    const $ = (s) => svg.querySelector(s), { US, ...others } = M.countries;
    svg.setAttribute("class", "map"); svg.setAttribute("role", "img");
    svg.innerHTML = `<defs><pattern id="${id}" width="6" height="6" patternUnits="userSpaceOnUse"><rect class="pb" width="6" height="6"/><path class="pl" d="M-1 7L7-1M-1 1L1-1M5 7L7 5"/></pattern></defs><g class="land">${Object.entries(others).map(path).join("")}${Object.entries(M.states).map(path).join("")}</g><path class="us" d="${US.d}"/><g class="dots"></g><path class="pick" d=""/><g class="names" aria-hidden="true"></g>`;
    box.prepend(svg);
    const dots = $(".dots"), names = $(".names"), picked = $(".pick"), hatch = $("pattern");
    for (const [k, p] of Object.entries(M.countries)) if (p.s < 900 && places[k] && any(k)) { const c = document.createElementNS(NS, "circle"); c.dataset.k = k; c.setAttribute("cx", p.at[0]); c.setAttribute("cy", p.at[1]); dots.append(c); }
    const all = [...svg.querySelectorAll(".land path"), ...dots.children];
    let view = HOME, goal = HOME, u = 1, run = 0, key = "", first = true;
    const fit = ([x, y, w, h]) => { const W = svg.clientWidth || 1, H = svg.clientHeight || 1, k = Math.max(w / W, h / H); return [x + w / 2 - (k * W) / 2, y + h / 2 - (k * H) / 2, k * W, k * H]; };
    const put = (v) => {
      view = v; u = v[2] / (svg.clientWidth || 1);
      svg.setAttribute("viewBox", v.map((n) => n.toFixed(1)).join(" "));
      hatch.setAttribute("patternTransform", `scale(${u.toFixed(3)})`);
      for (const c of dots.children) c.setAttribute("r", Math.min(5 * u, 60).toFixed(1));
    };
    const write = () => { // names, the largest first, where they have room
      if (small) return;
      const taken = [], out = [], [x, y, w, h] = view, th = 12 * u, near = u < 1.8;
      const list = [...Object.entries(M.countries).filter(([k]) => k !== "US" || !near), ...(near ? Object.entries(M.states) : [])].filter(([k]) => places[k]).sort((a, b) => (b[0] === key) - (a[0] === key) || b[1].s - a[1].s);
      for (const [k, p] of list) {
        const n = places[k].n, tw = n.length * 6 * u, [cx, cy] = p.at, r = [cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2];
        if (k !== key && (p.bb[2] < tw * 1.05 || p.bb[3] < th * 1.6) || r[0] < x || r[2] > x + w || cy < y || cy > y + h || taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1])) continue;
        taken.push(r); out.push(`<text x="${cx}" y="${cy}" dy=".35em" font-size="${th.toFixed(1)}">${esc(n)}</text>`);
      }
      names.innerHTML = out.join("");
    };
    const fly = (to) => {
      goal = to; cancelAnimationFrame(run);
      const from = view, end = fit(to), t0 = performance.now();
      if (first || calm.matches || document.hidden) { put(end); write(); first = false; return; }
      names.innerHTML = "";
      const step = (t) => { const s = Math.min(Math.max(t - t0, 0) / 420, 1), e = 1 - (1 - s) ** 3; put(from.map((a, i) => a + (end[i] - a) * e)); if (s < 1) run = requestAnimationFrame(step); else write(); };
      run = requestAnimationFrame(step);
    };
    const zoom = (f) => { const [x, y, w, h] = view, W = Math.min(Math.max(w * f, 120), 11000), H = (h * W) / w; fly(f > 1 && W > 9000 ? HOME : [x + (w - W) / 2, y + (h - H) / 2, W, H]); };
    const at = (e) => { const k = e.target.closest?.("[data-k]")?.dataset.k; return k && isState(k) && view[2] > 5200 ? "US" : k; }; // the United States as one country from afar

    const tip = document.createElement("p");
    tip.className = "tip"; tip.hidden = true;
    if (!small) {
      box.append(tip);
      box.insertAdjacentHTML("beforeend", '<div class="zoom"><button type="button" aria-label="Zoom in">+</button><button type="button" aria-label="Zoom out">−</button></div>');
      box.querySelectorAll(".zoom button").forEach((b, i) => b.addEventListener("click", () => zoom(i ? 2 : 0.5)));
    }
    let drag = null;
    svg.addEventListener("pointermove", (e) => {
      if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 4 || drag.on) { drag.on = true; cancelAnimationFrame(run); put([drag.v[0] - dx * u, drag.v[1] - dy * u, drag.v[2], drag.v[3]]); goal = view; } return; }
      const k = e.pointerType === "mouse" && at(e), p = places[k];
      tip.hidden = !p && !none[k]; if (!p) tip.textContent = none[k] || ""; else tip.textContent = `${p.n}: ${p[show][1] || (p[show][3] ? "no share known" : "nothing yet")}`;
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; });
    if (!small) svg.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse" && e.button === 0) drag = { x: e.clientX, y: e.clientY, v: view }; });
    addEventListener("pointerup", () => { if (drag?.on) { write(); setTimeout(() => { drag = null; }); } else drag = null; });
    svg.addEventListener("click", (e) => { if (drag?.on) return; const k = at(e); if (places[k] || none[k]) pick(k === key ? null : { code: k }); });
    new ResizeObserver(() => { put(fit(goal)); write(); }).observe(svg);

    return {
      show(a) {
        show = a;
        for (const el of all) { const c = shade(el.dataset.k); el.setAttribute("class", `k${c}`); el.style.fill = c === "o" ? `url(#${id})` : ""; }
        svg.setAttribute("aria-label", `Map: share of road length with open ${attributes[a].name.toLowerCase()}, by country and US state. The list of gaps has the same figures.`);
      },
      select(k) {
        if (k === key && !first) return;
        key = k; const p = M.countries[k] || M.states[k], pad = small ? 0.2 : 0.12;
        picked.setAttribute("d", p ? p.d : "");
        if (!p) return fly(HOME);
        const [x, y, w, h] = p.bb, s = Math.max(w * pad, h * pad, ((isState(k) ? 300 : small ? 360 : 520) - w) / 2, 0);
        fly([x - s, y - s, w + 2 * s, h + 2 * s]);
      } };
  };
  window.RoadOutlines = { mount };
})();
