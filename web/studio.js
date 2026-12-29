// The Studio menu, and the light and dark switch.
function showStudio(open) {
  $("studio-menu").hidden = !open;
  $("studio-button").setAttribute("aria-expanded", String(open));
}

$("studio-button").addEventListener("click", () => showStudio($("studio-menu").hidden));
document.addEventListener("click", (event) => {
  if (!event.target.closest("#studio")) showStudio(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || $("studio-menu").hidden) return;
  showStudio(false);
  $("studio-button").focus();
});
$("quiz").addEventListener("click", () => {
  showStudio(false);
  openQuiz();
});
$("mock-button").addEventListener("click", () => {
  showStudio(false);
  openMock();
});
$("cards-button").addEventListener("click", () => {
  showStudio(false);
  openCards();
});
$("guide-button").addEventListener("click", () => {
  showStudio(false);
  openGuide();
});
$("sheet-button").addEventListener("click", () => {
  showStudio(false);
  openSheet();
});
$("notes-button").addEventListener("click", () => {
  showStudio(false);
  openList("notes", showNotePanel);
});
$("saved-button").addEventListener("click", () => {
  showStudio(false);
  openList("saved", showSaved);
});

function showThemeSwitch() {
  const light = document.documentElement.dataset.theme === "light";
  const name = light ? "Switch to dark" : "Switch to light";
  $("theme").setAttribute("aria-label", name);
  $("theme").title = name;
}

$("theme").addEventListener("click", () => {
  const to = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = to;
  try { localStorage.setItem("theme", to); } catch {}  // private browsing
  showThemeSwitch();
});
showThemeSwitch();
