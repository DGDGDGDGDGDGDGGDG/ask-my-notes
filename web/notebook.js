// Notes saved from answers, and the list of saved questions. Both show in the right panel.
function openList(mode, show) {
  clearPage();
  markPressed();
  openPanel(mode, true);
  show();
}

// Open the page a note cites, with the quoted line marked if the page still holds it.
async function openCitation(cite) {
  try {
    const context = await contextOf(cite.source, cite.page);
    showPage({ ...context, quote: cite.quote }, undefined, "page", true);
  } catch (error) {  // the source was removed since
    openPanel("page", true);
    clearPage();
    $("page-view").hidden = false;
    $("viewer-hint").textContent = `${cite.source}, ${placeText(cite)}: ${error.message}`;
    if (cite.quote) showMarks(cite.quote, [], false);
  }
}

function saveToNote(note) {
  const button = element("button", "save-note", "Save to note");
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await api("/api/notebook", { method: "POST", body: JSON.stringify(note) });
      button.textContent = "Saved to note";
      if (panelMode === "notes") showNotePanel();
    } catch (error) {
      button.disabled = false;
      button.textContent = `Save to note failed: ${error.message}`;
    }
  });
  return button;
}

let saving = Promise.resolve();  // edits are sent one at a time, so that the last one wins
// Edits the server has not confirmed, by note id. They outlive the list, so none is dropped.
const drafts = new Map();
const views = new Map();  // how to redraw each listed note, by id
const editor = crypto.randomUUID();  // tells this tab's edits from another's
let edits = 0;

function labelNote(line, note) {
  const cited = (note.cites ?? []).map((cite) => cite.source);
  let words = labelWords(note.label, cited);
  // A note with no citation does not say whether pages were searched beside the transcript.
  if (!cited.length && note.transcript) words = words.replace("the page", "the source");
  const [style, text] = note.edited ? ["edited", "Edited by you, not checked"] : [LABELS[note.label]?.[0] ?? "", words];
  line.className = `note-label ${style}`;
  line.textContent = text;
}

function putNote(id, draft, options) {
  const { title, text, version } = draft;
  const body = JSON.stringify({ title, text, version, editor, seq: ++edits });
  return api(`/api/notebook/${id}`, { method: "PUT", body, ...options });
}

function sendDraft(id) {
  clearTimeout(drafts.get(id)?.timer);
  saving = saving.then(async () => {
    const draft = drafts.get(id);
    if (!draft || draft.conflict) return;  // a conflict waits for the student to choose
    const { title, text } = draft;
    let note;
    try {
      note = await putNote(id, draft);
      draft.version = note.version ?? 0;
      draft.problem = "";
      if (draft.title === title && draft.text === text) drafts.delete(id);
    } catch (error) {
      draft.problem = `Your change was not saved: ${error.message}`;
      if (error.status === 409) draft.conflict = error.body.note;
    }
    views.get(id)?.(note);
  });
}

function textButton(text, run) {
  const button = element("button", "", text);
  button.type = "button";
  button.addEventListener("click", run);
  return button;
}

function noteItem(note) {
  let stored = note;  // as the server last had it
  const item = element("li");
  const title = element("input");
  title.value = drafts.get(note.id)?.title ?? note.title;
  title.maxLength = 1000;
  title.setAttribute("aria-label", "Note title");
  const text = element("textarea");
  text.value = drafts.get(note.id)?.text ?? note.text;
  text.maxLength = 20000;
  text.setAttribute("aria-label", "Note text");
  const label = element("p");
  const problem = element("div", "note-problem");
  problem.setAttribute("role", "status");

  // The label describes the text in the box, saved or not.
  const draw = (saved) => {
    if (saved) stored = saved;
    const draft = drafts.get(note.id);
    const changed = draft && (draft.title !== stored.title || draft.text !== stored.text);
    labelNote(label, changed ? { edited: true } : stored);
    problem.replaceChildren();
    if (draft?.problem) problem.append(element("p", "check", draft.problem));
    const other = draft?.conflict;
    if (!other) return;
    problem.append(element("p", "muted", "The other tab's version:"),
      element("blockquote", "", `${other.title}\n${other.text}`),
      textButton("Keep what is in the box", () => {
        draft.version = other.version ?? 0;
        draft.conflict = undefined;
        sendDraft(note.id);
      }),
      textButton("Use the other version", () => {
        drafts.delete(note.id);
        showNotePanel();
      }));
  };
  views.set(note.id, draw);
  draw();

  const typed = () => {
    const draft = drafts.get(note.id) ?? { version: stored.version ?? 0 };
    drafts.set(note.id, Object.assign(draft, { title: title.value, text: text.value }));
    clearTimeout(draft.timer);
    draft.timer = setTimeout(() => sendDraft(note.id), 600);
    if (!draft.conflict) draw();  // leave its buttons alone while typing
  };
  for (const box of [title, text]) {
    box.addEventListener("input", typed);
    box.addEventListener("change", () => sendDraft(note.id));
  }

  const foot = element("div", "note-foot");
  for (const cite of note.cites) {
    foot.append(textButton(`${cite.source} ${placeText(cite, true)}`, () => openCitation(cite)));
  }
  const remove = iconButton("trash", "Delete note", "danger");
  remove.addEventListener("click", () => {
    const dialog = $("confirm-note");
    $("confirm-note-text").textContent = title.value;
    dialog.returnValue = "";
    dialog.onclose = async () => {
      if (dialog.returnValue !== "delete") return;
      try {
        await saving;
        await api(`/api/notebook/${note.id}`, { method: "DELETE" });
        clearTimeout(drafts.get(note.id)?.timer);
        drafts.delete(note.id);
        showNotePanel();
      } catch (error) {
        $("notes-status").textContent = error.message;
      }
    };
    dialog.showModal();
  });
  foot.append(remove);
  const said = note.corrected ? CORRECTED[note.corrected]
    : note.cites.some((cite) => cite.corrected) ? "✎ Cites a page you corrected." : "";
  const corrected = said ? [correctedNote(said)] : [];
  // By name too, so that a citation of a transcript is marked whatever was saved with it.
  if (note.transcript || note.cites.some((cite) => isTranscript(cite.source)))
    corrected.push(heardNote(HEARD[note.transcript] ?? HEARD.cited));
  item.append(title, label, text, problem, ...corrected, foot);
  return item;
}

// An unsaved edit to a note that another tab deleted: kept so that it can be copied.
function deletedItem([id, draft]) {
  const item = element("li");
  const text = element("textarea");
  text.value = `${draft.title}\n${draft.text}`;
  text.readOnly = true;
  text.setAttribute("aria-label", "Unsaved text of a deleted note");
  item.append(element("p", "check", "This note was deleted elsewhere. Your unsaved edit is kept here."),
    text, textButton("Discard", () => {
      drafts.delete(id);
      showNotePanel();
    }));
  return item;
}

async function showNotePanel() {
  try {
    for (const id of drafts.keys()) sendDraft(id);  // try again what did not save
    await saving;
    const notes = await api("/api/notebook");
    const listed = new Set(notes.map((note) => note.id));
    const deleted = [...drafts].filter(([id]) => !listed.has(id));
    $("notes-status").textContent = notes.length || deleted.length ? "" : "No notes yet.";
    views.clear();
    $("notes-list").replaceChildren(...deleted.map(deletedItem), ...notes.reverse().map(noteItem));
  } catch (error) {
    $("notes-list").replaceChildren();
    $("notes-status").textContent = error.message;
  }
}

// Closing or reloading the tab: send what is still unsaved, in a request that outlives the page.
addEventListener("pagehide", () => {
  for (const [id, draft] of drafts) {
    if (!draft.conflict) putNote(id, draft, { keepalive: true }).catch(() => {});
  }
});

// What cannot be saved would be lost with the tab, so the browser asks first.
addEventListener("beforeunload", (event) => {
  if ([...drafts.values()].some((draft) => draft.problem)) event.preventDefault();
});

async function showSaved() {
  try {
    const saved = await api("/api/history");
    $("clear-history").hidden = !saved.length;
    $("history-status").textContent = saved.length
      ? `${saved.length} saved on this computer. Click one to read it.`
      : "No saved questions yet. Questions and answers are kept on this computer.";
    $("saved-list").replaceChildren(...saved.reverse().map(({ question, time, reply }) => {
      const entry = element("details");
      const summary = element("summary", "", question);
      const labels = (reply.parts ?? [reply])
        .map((part) => labelWords(part.status, (part.passages ?? []).map((p) => p.source)));
      summary.append(element("span", "muted", `${labels.join(" · ")} · ${time}`));
      const holder = element("div", "answer");
      showReply(holder, reply, question, false);
      entry.append(summary, holder);
      return entry;
    }));
  } catch (error) {
    $("history-status").textContent = error.message;
  }
}

$("clear-history").addEventListener("click", () => {
  const dialog = $("confirm-history");
  dialog.returnValue = "";
  dialog.onclose = async () => {
    if (dialog.returnValue !== "clear") return;
    try {
      await api("/api/history", { method: "DELETE" });
      log.replaceChildren();
      setConversation([]);
      showSaved();
    } catch (error) {
      $("history-status").textContent = error.message;
    }
  };
  dialog.showModal();
});
