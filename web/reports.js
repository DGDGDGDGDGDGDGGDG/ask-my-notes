// Answers reported as wrong: the button under each answer, and the list in the right panel.
// They are kept in the data folder on this computer and sent nowhere.
function reportWrong(report, words = "Report as wrong") {
  const box = element("div", "report");
  const open = element("button", "report-open", words);
  open.type = "button";
  const form = element("form", "report-form");
  form.hidden = true;
  const note = element("input");
  note.maxLength = 2000;
  note.autocomplete = "off";
  note.placeholder = "What was wrong? (optional)";
  note.setAttribute("aria-label", "What was wrong (optional)");
  const save = element("button", "", "Save report");
  const cancel = textButton("Cancel", () => {
    form.hidden = true;
    open.hidden = false;
    open.focus();
  });
  const status = element("p", "muted");
  status.setAttribute("role", "status");
  form.append(note, save, cancel);
  open.addEventListener("click", () => {
    open.hidden = true;
    form.hidden = false;
    note.focus();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    save.disabled = true;
    try {
      await api("/api/reports", { method: "POST", body: JSON.stringify({ ...report, note: note.value }) });
      form.hidden = true;
      status.textContent = "Reported. It is saved only on this computer, under Studio, Wrong answers.";
      if (panelMode === "reports") showReports();
    } catch (error) {
      save.disabled = false;
      status.textContent = `The report was not saved: ${error.message}`;
    }
  });
  box.append(open, form, status);
  return box;
}

function reportItem(report) {
  const item = element("li");
  const label = element("p");
  labelNote(label, report);
  item.append(element("p", "report-question", report.question), label);
  if (report.label !== "not found") item.append(element("p", "report-answer", report.answer));
  for (const code of report.reasons ?? []) {
    if (REASONS[code]) item.append(element("p", "check", REASONS[code]));
  }
  if (report.label === "unverified" && report.cites.length) {
    item.append(element("p", "muted", "Pages searched"));
  }
  if (report.better) {
    item.append(element("p", "muted", `You said the ${ordinal(report.better.rank)} passage found is the right one`),
      element("blockquote", "ranked-text", report.better.quote));
  }
  if (report.note) item.append(element("blockquote", "", report.note));
  const foot = element("div", "note-foot");
  const shown = [...report.cites];
  if (report.better && !shown.some((c) => c.source === report.better.source && c.page === report.better.page)) {
    shown.push(report.better);
  }
  for (const cite of shown) {
    foot.append(textButton(`${cite.source} ${placeText(cite, true)}`, () => openCitation(cite)));
  }
  foot.append(element("span", "muted", report.time));
  const remove = iconButton("trash", "Delete report", "danger");
  remove.addEventListener("click", () => {
    const dialog = $("confirm-report");
    $("confirm-report-text").textContent = report.question;
    dialog.returnValue = "";
    dialog.onclose = async () => {
      if (dialog.returnValue !== "delete") return;
      try {
        await api(`/api/reports/${report.id}`, { method: "DELETE" });
        showReports();
      } catch (error) {
        $("reports-status").textContent = error.message;
      }
    };
    dialog.showModal();
  });
  foot.append(remove);
  item.append(foot);
  return item;
}

async function showReports() {
  try {
    const reports = await api("/api/reports");
    $("reports-status").textContent = reports.length ? "" : "No answers reported.";
    $("reports-list").replaceChildren(...reports.reverse().map(reportItem));
  } catch (error) {
    $("reports-list").replaceChildren();
    $("reports-status").textContent = error.message;
  }
}

$("reports-button").addEventListener("click", () => {
  showStudio(false);
  openList("reports", showReports);
});
