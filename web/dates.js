// Important dates: the dates written in the notes, in the right panel. No model is used: each is
// shown as written, with its line, and opens the page it is on.
let datesRun = 0;  // so that a slow reply cannot replace a newer one

const DATE_GROUPS = [
  ["upcoming", "Coming up", true],
  ["check", "No full date: check these", true],
  ["past", "Past", false],
  ["other", "Other dates, with no deadline or test named", false],
];

function dateItem(found, mode = "dates") {
  const button = element("button", "hit");
  button.type = "button";
  button.setAttribute("aria-pressed", "false");
  const subject = !subjectId && subjectList.find((s) => s.id === found.subject)?.name;
  const where = [found.source, placeText(found), ...(subject ? [subject] : [])].join(" · ");
  const quote = element("span", "snippet");
  // The date is marked where it stands in its line.
  const at = found.quote.lastIndexOf(found.written);
  if (at < 0) quote.textContent = found.quote;
  else quote.append(found.quote.slice(0, at), element("mark", "", found.written),
    found.quote.slice(at + found.written.length));
  button.append(element("strong", "date-written", found.written), element("span", "muted", where), quote,
    ...found.flags.map((flag) => element("span", "check", flag)),
    ...found.conflicts.map((other) => element("span", "check",
      `Another date is written for ${found.item}: ${other.written}, in ${other.source} `
      + `(${placeText(other)}). ${/\d/.test(found.item) ? "Check which is right."
        : "It may be for a different one: check."}`)));
  button.addEventListener("click", () => {
    showPage({ source: found.source, page: found.page, start: found.start, text: found.quote,
      needs_check: found.needs_check, quote: found.quote }, button, mode, true);
    $("page-view").scrollIntoView({ block: "start" });
  });
  const item = element("li");
  item.append(button);
  return item;
}

function drawDates(reply) {
  const groups = DATE_GROUPS.map(([key, title, open]) => {
    const items = reply.items.filter((found) => (found.other ? "other" : found.when) === key);
    if (!items.length) return null;
    const group = element("details");
    group.open = open || $("dates-list").querySelector(`[data-group="${key}"]`)?.open || false;
    group.dataset.group = key;
    const list = element("ul", "hits");
    list.append(...items.map((found) => dateItem(found)));
    group.append(element("summary", "", `${title} (${items.length})`), list);
    return group;
  }).filter(Boolean);
  $("dates-list").replaceChildren(...groups);
  $("dates-save").hidden = !reply.items.length;
  $("dates-saved").textContent = "";
  const scope = subjectList.find((s) => s.id === subjectId)?.name;
  $("dates-status").textContent = reply.items.length
    ? `From all ${reply.files} sources ${scope ? `in ${scope}` : "added"}, ticked or not.`
    : reply.files ? "No dates were found in the text of these sources." : "No sources added.";
  const hard = reply.hard.map(({ source, pages }) =>
    `${source} (${pages.length === 1 ? "page" : "pages"} ${pages.join(", ")})`);
  $("dates-hard").textContent = [...(reply.warnings ?? []), ...(hard.length
    ? [`Look through these hard-to-read pages yourself: ${hard.join("; ")}.`] : [])].join(" ");
}

async function showDates() {
  const run = ++datesRun;
  try {
    const reply = await api(`/api/dates${subjectId ? `?subject=${encodeURIComponent(subjectId)}` : ""}`);
    if (run === datesRun) drawDates(reply);
  } catch (error) {
    if (run !== datesRun) return;
    $("dates-list").replaceChildren();
    $("dates-hard").textContent = "";
    $("dates-save").hidden = true;
    $("dates-saved").textContent = "";
    $("dates-status").textContent = error.message;
  }
}

async function saveCalendar() {
  const status = $("dates-saved");
  status.textContent = "Making the file…";
  try {
    const made = await api(`/api/calendar${subjectId ? `?subject=${encodeURIComponent(subjectId)}` : ""}`);
    const left = [[made.check, "needing a check"], [made.other, "with no deadline or test named"]]
      .filter(([count]) => count).map(([count, why]) => `${count} ${why}`).join(" and ");
    const count = `${made.saved} ${made.saved === 1 ? "date" : "dates"}`;
    if (made.saved) saveFile(made);
    status.textContent = (made.saved ? `Saved ${count} to ${made.name} in your downloads.`
      : "No file was saved: no date could go in it without a check.")
      + (left ? ` Left out ${left}.` : "");
  } catch (error) {
    status.textContent = error.message;
  }
}

$("dates-save").addEventListener("click", saveCalendar);
$("dates-button").addEventListener("click", () => {
  showStudio(false);
  openList("dates", showDates);
});
