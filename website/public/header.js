// On a phone the head of every page is one line: the name, Map, Regions, a magnifying glass that opens the search field, and a button for the rest of the menu. On the narrowest ones Regions is in that menu too (style.css).
// Without this file, and on wider screens, menu and search field simply stand there. style.css has the rules under .folds.
(() => {
  const header = document.querySelector("header"), nav = header.querySelector("nav"), search = header.querySelector(".search");
  const button = (kind, label, controls, path) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "fold " + kind; b.setAttribute("aria-label", label); b.setAttribute("aria-expanded", "false"); b.setAttribute("aria-controls", controls);
    b.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
    return b;
  };
  const set = (b, open) => { header.classList.toggle(b.classList[1] + "-open", open); b.setAttribute("aria-expanded", open); };
  nav.id = "menu";
  const menu = button("menu", "More pages", "menu", "M3.5 6.5h17M3.5 12h17M3.5 17.5h17"), buttons = [menu];
  nav.querySelectorAll("a").forEach((a, i) => { if (i > 1) a.classList.add("later"); a.addEventListener("click", () => set(menu, false)); });
  if (search) {
    const input = search.querySelector("input"), find = button("seek", "Search", "q", "M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13zM15.3 15.3L20.5 20.5");
    buttons.unshift(find);
    find.addEventListener("click", () => { const open = find.getAttribute("aria-expanded") !== "true"; set(menu, false); set(find, open); if (open) input.focus(); });
    search.addEventListener("keydown", (e) => { if (e.key === "Escape" && !input.value) { set(find, false); find.focus(); } });
    if (new URLSearchParams(location.search).get("q")) set(find, true);
  }
  const seen = () => [...nav.querySelectorAll("a")].filter((a) => a.getClientRects().length);
  menu.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") !== "true", before = seen();
    if (buttons[1]) set(buttons[0], false);
    set(menu, open);
    if (open) seen().find((a) => !before.includes(a))?.focus(); // the new links stand before the button, so Tab would pass them by
  });
  header.addEventListener("keydown", (e) => { if (e.key === "Escape" && menu.getAttribute("aria-expanded") === "true") { set(menu, false); menu.focus(); } });
  nav.after(...buttons);
  header.classList.add("folds");
})();
