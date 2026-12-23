// Runs before the page is drawn, so that a light page never flashes dark. Dark unless chosen.
try {
  if (localStorage.getItem("theme") === "light") document.documentElement.dataset.theme = "light";
} catch {}  // private browsing
