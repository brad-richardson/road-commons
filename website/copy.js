for (const button of document.querySelectorAll(".paste button")) {
  const text = button.nextElementSibling;
  button.hidden = false;
  button.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(text.textContent); button.textContent = "Copied"; }
    catch { getSelection().selectAllChildren(text); button.textContent = "Selected, now copy it"; }
    setTimeout(() => { button.textContent = "Copy"; }, 2500);
  });
}
