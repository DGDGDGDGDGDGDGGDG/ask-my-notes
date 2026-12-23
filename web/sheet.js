// Cheat sheet: items quoted from the pages (no model), changed by the student and laid out on
// A4 pages in columns. The pages shown are the pages printed; what does not fit is said.
const SHEET_KEY = "cheat-sheet";
const sheet = { items: [], made: false, changed: false, run: 0 };

function keepSheet() {
  try {
    localStorage.setItem(SHEET_KEY, JSON.stringify({ items: sheet.items, made: sheet.made,
      changed: sheet.changed, pages: $("sheet-pages").value, columns: $("sheet-columns").value,
      size: $("sheet-size").value }));
  } catch {}  // private browsing or no room: the sheet lasts until the page is closed
}

try {
  const held = JSON.parse(localStorage.getItem(SHEET_KEY));
  if (held) {
    Object.assign(sheet, { items: held.items, made: held.made, changed: held.changed });
    $("sheet-pages").value = held.pages;
    $("sheet-columns").value = held.columns;
    $("sheet-size").value = held.size;
  }
} catch {}

const sheetRef = (item) => `${shortName(item.source)} p.\u00a0${item.page}`;
// What the reader of the printed sheet should know about an item.
const sheetMarks = (item) => [item.edited && "✎", item.picture && "†", item.needs_check && "‡",
  item.cut && !item.edited && "(cut\u00a0off?)"].filter(Boolean).map((mark) => `\u00a0${mark}`).join("");

function sheetPage(columns) {
  const page = element("div", "sheet-page");
  const row = element("div", "sheet-columns");
  for (let n = 0; n < columns; n += 1) {
    const column = element("div", "sheet-column");
    column.style.fontSize = `${$("sheet-size").value}pt`;
    row.append(column);
  }
  page.append(row, element("p", "sheet-foot",
    "Quoted from the pages named. ✎ edited by you · † read from a picture · ‡ page not yet checked · (cut off?) may be only part of it"));
  $("sheet-preview").append(page);
  return [...row.children];
}

// Fill the columns in order up to the page limit. Returns why each item left off was left off.
function layOutSheet() {
  const limit = Math.min(20, Math.max(1, Math.floor(Number($("sheet-pages").value)) || 1));
  const count = Number($("sheet-columns").value);
  $("sheet-preview").replaceChildren();
  const out = new Map();
  if (!sheet.items.length) return out;
  let columns = sheetPage(count);
  let at = 0;
  let pages = 1;
  let full = false;
  for (const item of sheet.items) {
    if (!item.text.trim()) continue;
    if (full) {
      out.set(item, "Does not fit: not printed");
      continue;
    }
    const node = element("p", "sheet-item", item.text);
    node.append(" ", element("span", "ref", `[${sheetRef(item)}]${sheetMarks(item)}`));
    const fits = () => {
      const column = columns[at];
      column.append(node);
      return column.scrollHeight <= column.clientHeight;
    };
    if (fits()) continue;
    // Taller than a whole column: no later column can hold it either.
    if (columns[at].children.length === 1) {
      node.remove();
      out.set(item, "Longer than a column: not printed. Shorten it, or use fewer columns or smaller text");
      continue;
    }
    node.remove();
    if (at + 1 < count) at += 1;
    else if (pages < limit) {
      columns = sheetPage(count);
      at = 0;
      pages += 1;
    } else {
      full = true;
      out.set(item, "Does not fit: not printed");
      continue;
    }
    if (!fits()) {
      node.remove();
      out.set(item, "Longer than a column: not printed. Shorten it, or use fewer columns or smaller text");
    }
  }
  return out;
}

// Show on each row, and above the list, what is left off the printed pages.
function fitSheet() {
  const out = layOutSheet();
  [...$("sheet-items").children].forEach((row, n) => {
    const why = out.get(sheet.items[n]) ?? "";
    row.classList.toggle("over", Boolean(why));
    row.querySelector(".sheet-over").textContent = why;
  });
  const pages = $("sheet-preview").children.length;
  const fit = $("sheet-fit");
  fit.className = out.size ? "check" : "muted";
  fit.textContent = !sheet.items.length ? ""
    : out.size ? `${out.size} of ${sheet.items.length} items do not fit and will not be printed. `
      + "Allow more pages, use smaller text or more columns, or remove items."
      : `All ${sheet.items.length} items fit on ${pages} A4 ${pages === 1 ? "page" : "pages"}.`;
  $("sheet-print").disabled = !pages || out.size === sheet.items.length;
  keepSheet();
}

function moveSheetItem(from, to) {
  sheet.items.splice(to, 0, ...sheet.items.splice(from, 1));
  sheet.changed = true;
  drawSheet();
}

function sheetRow(item, n) {
  const row = element("li");
  const text = element("textarea");
  text.value = item.text;
  text.rows = Math.min(8, item.text.split("\n").length + 1);
  text.setAttribute("aria-label", `Item ${n + 1}, ${sheetRef(item)}`);
  text.addEventListener("input", () => {
    item.text = text.value;
    item.edited = item.text !== item.quote;
    sheet.changed = true;
    fitSheet();
  });
  const actions = element("div", "sheet-actions");
  const ref = element("button", "ref", sheetRef(item));
  ref.type = "button";
  ref.title = `Open ${item.source}, page ${item.page}`;
  ref.addEventListener("click", () => {
    closeSheet();
    showPage({ source: item.source, page: item.page, quote: item.quote }, undefined, "page", true);
  });
  const button = (label, name, run, disabled = false) => {
    const made = element("button", "", label);
    made.type = "button";
    made.title = name;
    made.setAttribute("aria-label", `${name}: item ${n + 1}`);
    made.disabled = disabled;
    made.addEventListener("click", run);
    return made;
  };
  actions.append(ref,
    button("↑", "Move up", () => moveSheetItem(n, n - 1), n === 0),
    button("↓", "Move down", () => moveSheetItem(n, n + 1), n === sheet.items.length - 1),
    button("Top", "Move to the top", () => moveSheetItem(n, 0), n === 0),
    button("Remove", "Remove", () => {
      sheet.items.splice(n, 1);
      sheet.changed = true;
      drawSheet();
    }));
  const notes = [item.cut && !item.edited && "May be cut off: check the page and complete it",
    item.picture && "† Read from a picture: check the page",
    item.needs_check && "‡ This page is not checked yet", item.corrected && "You corrected this page’s text",
    item.stale && "The page’s text changed since this was quoted: make the sheet again"].filter(Boolean);
  row.append(text, actions, ...notes.map((note) => element("p", "muted", note)), element("p", "sheet-over"));
  return row;
}

function drawSheet() {
  const scrolled = $("sheet-items").parentElement.scrollTop;
  $("sheet-items").replaceChildren(...sheet.items.map(sheetRow));
  $("sheet-items").parentElement.scrollTop = scrolled;
  fitSheet();
}

async function makeSheet() {
  if (sheet.changed && !confirm("Make the sheet again? Your edits, order and removals are lost.")) return;
  const run = ++sheet.run;
  $("sheet-status").textContent = "Reading your pages…";
  try {
    const reply = await api("/api/cheatsheet", { method: "POST", body: JSON.stringify({
      sources: tickedSources(), scope: currentScope(), subject: subjectId || null }) });
    if (run !== sheet.run) return;
    const items = (reply.items ?? []).map((item) => ({ ...item, quote: item.text }));
    Object.assign(sheet, { items, made: true, changed: false });
    const skipped = reply.transcripts?.length
      ? ` Not used, being recordings or captions: ${reply.transcripts.map(shortName).join(", ")}.` : "";
    $("sheet-status").textContent = (reply.scope_empty ? "Nothing in that scope."
      : items.length ? `From ${reply.scope_text || "all ticked sources"}.`
        : "No definition, formula or list was found in this scope.") + skipped
      + (reply.warnings ? ` ${reply.warnings.join(" ")}` : "");
    drawSheet();
  } catch (error) {
    if (run === sheet.run) $("sheet-status").textContent = error.message;
  }
}

function openSheet() {
  $("sheet-view").hidden = false;
  $("sheet-close").focus();
  if (!sheet.made) return makeSheet();
  const gone = sheet.items.some((item) => !inUse(item.source));
  $("sheet-status").textContent = gone
    ? "Some items are from a source that is removed or not in this subject. Make the sheet again to drop them."
    : "This is the sheet as you left it. Make it again after changing sources or filters.";
  drawSheet();
}

function closeSheet() {
  $("sheet-view").hidden = true;
  $("studio-button").focus();
}

// A corrected page: what was quoted from it is marked, and kept as the student may have edited it.
function forgetSheet(source, page) {
  for (const item of sheet.items) if (item.source === source && item.page === page) item.stale = true;
  keepSheet();
}

$("sheet-make").addEventListener("click", makeSheet);
$("sheet-close").addEventListener("click", closeSheet);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("sheet-view").hidden) closeSheet();
});
for (const id of ["sheet-pages", "sheet-columns", "sheet-size"]) $(id).addEventListener("input", fitSheet);
$("sheet-print").addEventListener("click", () => window.print());
// Lines measured before a font arrived may be a different height after.
document.fonts.addEventListener("loadingdone", () => { if (!$("sheet-view").hidden) fitSheet(); });
// Also when printed from the browser's own menu while the sheet is open.
window.addEventListener("beforeprint", () => document.body.classList.toggle("printing-sheet", !$("sheet-view").hidden));
window.addEventListener("afterprint", () => document.body.classList.remove("printing-sheet"));
