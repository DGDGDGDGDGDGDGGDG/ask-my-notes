const CAPTION_TYPES = ["vtt", "srt", "txt"];
const MEDIA_TYPES = ["mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma",
  "mp4", "m4v", "mov", "mkv", "webm", "avi"];
const TYPES = { pdf: "PDF", docx: "DOC", pptx: "PPT",
  ...Object.fromEntries([...CAPTION_TYPES, ...MEDIA_TYPES].map((type) => [type, "Machine transcript"])) };

const extension = (name) => name.split(".").at(-1).toLowerCase();
const isMedia = (name) => MEDIA_TYPES.includes(extension(name));
const isTranscript = (name) => isMedia(name) || CAPTION_TYPES.includes(extension(name));

// 75 -> "1:15", 3725 -> "1:02:05"
function clock(seconds) {
  const two = (n) => String(n).padStart(2, "0");
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds % 60)];
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

// Where a citation is: a page, or a time in a transcript. brief: "p. 3".
function placeText({ source, page, start }, brief = false) {
  if (!isTranscript(source)) return brief ? `p. ${page}` : `page ${page}`;
  if (start === undefined || start === null) return `part ${page}`;
  return `at ${clock(start)}`;
}

// The short label of a cited source, as on its button. "L2-tides.pdf" is "L2", unless
// another file starts the same way ("week-1", "week-2"), when the whole name is needed.
const citeStem = (name) => shortName(name.split("-")[0]);
function citeLabel(item) {
  const stem = citeStem(item.source);
  const shared = noteList.some(({ name }) => name !== item.source && citeStem(name) === stem);
  return `${isTranscript(item.source) || shared ? shortName(item.source) : stem} ${placeText(item, true)}`;
}

function typeBadge(name) {
  const type = name.split(".").at(-1).toLowerCase();
  const badge = element("span", `type type-${type}`, TYPES[type] ? "" : "FILE");
  if (TYPES[type]) {
    badge.setAttribute("role", "img");
    badge.setAttribute("aria-label", badge.title = TYPES[type]);
    badge.append($(`icon-${isTranscript(name) ? "transcript" : type}`).content.cloneNode(true));
  }
  return badge;
}

const pagesText = (pages) => `${pages} ${pages === 1 ? "page" : "pages"}`;

const lengthText = ({ pages, seconds }) => (seconds === null || seconds === undefined
  ? pagesText(pages) : `Machine transcript · ${clock(seconds)}`);

// A source's name and length, as a button that opens it on the right.
function sourceName(note) {
  const { name } = note;
  const button = element("button", "source-name", shortName(name));
  button.type = "button";
  button.title = name;
  button.append(element("span", "muted", lengthText(note)));
  button.addEventListener("click", () => openSource(name));
  return button;
}

// A small menu on a row, holding what is used less often.
function rowMenu(name, ...items) {
  const menu = element("details", "row-menu");
  const more = element("summary", "", "⋯");
  more.setAttribute("aria-label", name);
  more.title = name;
  const list = element("div", "row-menu-items");
  list.append(...items);
  menu.append(more, list);
  return menu;
}

function tick(name, on) {
  if (on) unchecked.delete(name);
  else unchecked.add(name);
  for (const box of document.querySelectorAll("#note-list input")) {
    if (box.value === name) box.checked = on;
  }
}

const cutShort = (words) => `Only ${words} ${words === 1 ? "word" : "words"}: `
  + "this caption file may be cut short.";

const unreadPictures = (pages) => `The pictures on ${pages} ${pages === 1 ? "page" : "pages"} `
  + "were not read. To try again, remove the file and add it again.";

// The link to a source's parts to check, and a line while its words are still being checked.
function fillToCheck(box, note) {
  const link = checkLink(note);
  box.replaceChildren(...(link ? [link] : []));
  if (note.unread_pictures) box.prepend(element("p", "check", unreadPictures(note.unread_pictures)));
  if (note.pictures_waiting) box.append(element("p", "muted", picturesWaiting(note.pictures_waiting)));
  if (note.checking_words) box.append(element("p", "muted", "Checking for misheard words…"));
  if (note.words_waiting) {
    box.append(element("p", "muted", "Will check for misheard words once plugged in."));
  }
}

// What is said of a file whose pictures are read in the background.
function picturesWaiting({ step, paused }) {
  if (paused) return `Pictures not read yet: ${paused}`;
  return `${step ? step.replace("Reading pictures", "Still reading pictures") : "Pictures still to be read"}. `
    + "You can ask questions now; they do not search these pictures yet.";
}

function toCheck(note) {
  const box = element("div", "to-check");
  box.dataset.source = note.name;
  fillToCheck(box, note);
  return box;
}

// Asks again until those checks, and the reading of pictures, have ended, less often while they
// wait to be plugged in. Only their own rows change, so that an open menu or the keyboard's place elsewhere in the list is
// left alone.
let wordsTimer = null;

function waitForWords() {
  clearTimeout(wordsTimer);
  const pending = (note) => note.checking_words || note.words_waiting || note.pictures_waiting;
  if (!noteList.some(pending)) return;
  wordsTimer = setTimeout(async () => {
    try {
      const fresh = await api("/api/notes");
      for (const note of noteList.filter(pending)) {
        const now = fresh.find(({ name }) => name === note.name);
        const state = (held) => JSON.stringify([held.checking_words, held.words_waiting,
          held.pictures_waiting]);
        if (!now || state(now) === state(note)) continue;
        const read = note.pictures_waiting && !now.pictures_waiting;
        const { to_check, checking_words, words_waiting, pictures_waiting, unread_pictures } = now;
        Object.assign(note, { to_check, checking_words, words_waiting, pictures_waiting, unread_pictures });
        for (const box of document.querySelectorAll(".to-check")) {
          if (box.dataset.source === note.name) fillToCheck(box, note);
        }
        if (read) { checkMap(); checkPlan(); }  // titles may have been added, and its warning no longer holds
      }
    } catch {
      // the app may be busy or closing: asked again below
    }
    waitForWords();
  }, noteList.some((note) => note.checking_words) ? 1000
    : noteList.some((note) => note.pictures_waiting && !note.pictures_waiting.paused) ? 3000 : 10000);
}

function showNotes(notes) {
  noteList = notes;
  if (panelMode === "dates") showDates();  // a source or the subject may have changed
  const items = visibleNotes().map((note) => {
    const { name } = note;
    const box = element("input");
    box.type = "checkbox";
    box.value = name;
    box.checked = !unchecked.has(name);
    box.setAttribute("aria-label", `Use ${shortName(name)}`);
    box.addEventListener("change", () => {
      tick(name, box.checked);
      showFilters();
      refreshFind();
    });

    const open = iconButton("open", `Open ${shortName(name)}`);
    open.addEventListener("click", () => openSource(name));
    const remove = iconButton("trash", `Remove ${name}`, "danger");
    remove.addEventListener("click", () => confirmRemove(name));

    const item = element("li");
    const middle = element("div", "source-middle");
    middle.append(sourceName(note));
    if (note.few_words != null) middle.append(element("p", "check", cutShort(note.few_words)));
    middle.append(toCheck(note));
    item.append(typeBadge(name), middle, open);
    const more = copyButtons(`source=${encodeURIComponent(name)}`);
    if (subjectList.length) more.push(subjectChoice(name));
    item.append(rowMenu(`More for ${shortName(name)}`, ...more));
    item.append(remove, box);
    return item;
  });
  $("note-list").replaceChildren(...items);
  waitForWords();
  $("all-row").hidden = !items.length;
  $("note-status").textContent = !notes.length ? "No notes yet."
    : items.length ? "" : "No notes in this subject yet. Add a file, or pick No subject and move one here.";
  const empty = $("empty");  // gone once a question has been asked
  if (empty) empty.textContent = `${noteList.length ? "Ask something about your notes."
    : "Start by adding your lecture files with “Add sources”, then ask about them here."} `
    + "Every answer says whether your notes back it up.";
  showFilters();
  refreshFind();
}

const shortName = (name) => (TYPES[extension(name)] ? name.replace(/\.\w+$/, "") : name);

// 1, 2, 3, 7 -> "1–3, 7"
function pageRanges(pages) {
  const runs = [];
  for (const page of pages) {
    if (runs.length && page === runs.at(-1)[1] + 1) runs.at(-1)[1] = page;
    else runs.push([page, page]);
  }
  return runs.map(([first, last]) => (first === last ? `${first}` : `${first}–${last}`)).join(", ");
}

function checkbox(text, checked, change) {
  const box = element("input");
  box.type = "checkbox";
  box.checked = checked;
  box.addEventListener("change", () => change(box.checked));
  const label = element("label");
  label.append(box, ` ${text}`);
  return label;
}

function sectionRow(name, id, text, firstPage) {
  const key = JSON.stringify([name, id]);
  const row = element("li");
  row.append(checkbox(text, chosenSections.has(key), (on) => {
    if (on) chosenSections.add(key);
    else chosenSections.delete(key);
    filtersChanged();
  }));
  const open = element("button", "", "Open");
  open.type = "button";
  open.setAttribute("aria-label", `Open ${text} of ${name}`);
  open.addEventListener("click", () => {
    markPressed();
    openPanel("page", true);
    openPage(name, firstPage);
  });
  row.append(open);
  return row;
}

// The files and sections in the Filters panel. A choice that no longer exists is dropped.
let knownSections = new Set();  // the section choices there are to make, as keys

function showFilters() {
  const known = new Set();
  const blocks = visibleNotes().map(({ name, sections, outside, has_details }) => {
    const block = element("div");
    block.append(checkbox(shortName(name), !unchecked.has(name), (on) => {
      tick(name, on);  // the list of notes has the same tick boxes
      filtersChanged();
    }));
    if (!has_details) block.append(element("p", "muted", "Older notes: some details are not recorded."));
    if (!sections) {
      if (!isTranscript(name)) block.append(element("p", "muted", "No reliable sections"));
      return block;
    }
    const rows = element("ul");
    if (outside.length) {
      known.add(JSON.stringify([name, null]));
      const before = outside.at(-1) < sections[0].first_page;
      rows.append(sectionRow(name, null,
        `${before ? "Before first section" : "Pages in no section"} (pages ${pageRanges(outside)})`, outside[0]));
    }
    for (const { id, name: title, first_page: first, last_page: last } of sections) {
      known.add(JSON.stringify([name, id]));
      rows.append(sectionRow(name, id,
        `${title} (${first === last ? `page ${first}` : `pages ${first}–${last}`})`, first));
    }
    block.append(rows);
    return block;
  });
  for (const key of chosenSections) if (!known.has(key)) chosenSections.delete(key);
  knownSections = known;
  $("filter-files").replaceChildren(...blocks);
  showChip();
}

const wholeNumber = (id) => {
  const value = $(id).value.trim();
  return value === "" ? null : Number(value);
};

const chosenKinds = () => [...document.querySelectorAll("#kinds input:checked")].map((box) => box.value);

function currentScope() {
  const scope = { files: tickedSources() };
  const from = wholeNumber("page-from");
  const to = wholeNumber("page-to");
  if (from !== null || to !== null) {
    const first = from ?? 1;
    // An open end means the last page of the longest file.
    scope.pages = { from: first, to: to ?? Math.max(first, ...visibleNotes().map((note) => note.last_page)) };
  }
  scope.sections = [...chosenSections].map((key) => {
    const [file, id] = JSON.parse(key);
    return { file, id };
  });
  scope.kinds = chosenKinds();
  return scope;
}

// Say what is filtered, outside the panel, so that it is seen when the panel is closed.
function showChip() {
  const parts = [];
  const ticked = tickedSources();
  const total = visibleNotes().length;
  if (ticked.length < total) parts.push(`${ticked.length} of ${total} files`);
  const from = wholeNumber("page-from");
  const to = wholeNumber("page-to");
  if (from !== null && to !== null) parts.push(`pages ${from} to ${to}`);
  else if (from !== null) parts.push(`from page ${from}`);
  else if (to !== null) parts.push(`up to page ${to}`);
  if (chosenSections.size) parts.push(`${chosenSections.size} ${chosenSections.size === 1 ? "section" : "sections"}`);
  const kinds = chosenKinds().map((kind) => KIND_NAMES[kind]);
  if (kinds.length) parts.push(`only ${kinds.join(", ")}`);
  $("scope-chip").hidden = !parts.length;
  $("scope-text").textContent = `Scope: ${parts.join("; ")}`;
  showInUse();
}

// The pages of one file that the page range and the chosen sections leave in.
function pagesInScope({ name, pages, last_page: last, sections }) {
  const from = wholeNumber("page-from");
  const to = wholeNumber("page-to");
  if (isTranscript(name)) return 0;  // counted apart, as it has no pages
  const bySection = chosenSections.size && sections;
  if (from === null && to === null && !bySection) return pages;
  let count = 0;
  for (let page = from ?? 1; page <= Math.min(to ?? last, last); page += 1) {
    const id = sections?.find((s) => s.first_page <= page && page <= s.last_page)?.id ?? null;
    if (!bySection || chosenSections.has(JSON.stringify([name, id]))) count += 1;
  }
  return count;
}

// What is in use: the count by the question box, the list shown when Sources is collapsed,
// "Select all sources" and the preset drop-down. Every change to the ticks and filters ends here.
function showInUse() {
  const ticked = new Set(tickedSources());
  const all = visibleNotes();
  const used = all.filter(({ name }) => ticked.has(name));
  $("source-count").textContent = `${used.length} ${used.length === 1 ? "source" : "sources"}`;
  $("used-list").replaceChildren(...used.map((note) => {
    const item = element("li");
    const middle = element("div", "source-middle");
    middle.append(sourceName(note));
    middle.append(toCheck(note));
    item.append(typeBadge(note.name), middle);
    return item;
  }));
  const pages = used.reduce((sum, note) => sum + pagesInScope(note), 0);
  const ranged = wholeNumber("page-from") !== null || wholeNumber("page-to") !== null;
  const heard = ranged ? 0 : used.filter(({ name }) => isTranscript(name)).length;
  const counted = [pages || !heard ? pagesText(pages) : "",
    heard ? `${heard} ${heard === 1 ? "transcript" : "transcripts"}` : ""].filter(Boolean).join(" and ");
  for (const id of ["used-pages", "open-pages"]) $(id).textContent = `${counted} in scope`;
  const box = $("all-sources");
  box.checked = all.length > 0 && used.length === all.length;
  box.indeterminate = used.length > 0 && used.length < all.length;
  showPresetChoice();
  checkQuiz();
  checkMock();
  checkCards();
  checkGuide();
  checkMap();
  checkPlan();
}

$("all-sources").addEventListener("change", (event) => {
  for (const { name } of visibleNotes()) tick(name, event.target.checked);
  showFilters();
  refreshFind();
});

function filtersChanged() {
  showChip();
  refreshFind();
}

for (const id of ["page-from", "page-to", "kinds"]) $(id).addEventListener("change", filtersChanged);

$("sources-toggle").addEventListener("click", () => {
  const shut = $("sources").classList.toggle("collapsed");
  const toggle = $("sources-toggle");
  toggle.setAttribute("aria-expanded", String(!shut));
  toggle.title = shut ? "Show sources" : "Collapse sources";
});

function clearFilters() {
  unchecked.clear();
  chosenSections.clear();
  $("page-from").value = $("page-to").value = "";
  for (const box of document.querySelectorAll("#note-list input")) box.checked = true;
  for (const box of document.querySelectorAll("#kinds input")) box.checked = false;
  showFilters();
  refreshFind();
}

$("scope-clear").addEventListener("click", clearFilters);

function confirmRemove(name) {
  const dialog = $("confirm");
  $("confirm-name").textContent = name;
  const fixed = noteList.find((note) => note.name === name)?.corrected?.length ?? 0;
  $("confirm-corrections").hidden = !fixed;
  const what = isTranscript(name) ? `${fixed} ${fixed === 1 ? "part" : "parts"}` : pagesText(fixed);
  $("confirm-corrections").textContent = `Your corrections to ${what} are deleted too.`;
  $("confirm-sound").hidden = !hasSound(name);
  dialog.returnValue = "";
  dialog.onclose = async () => {
    if (dialog.returnValue !== "remove") return;
    const sectionFiles = [...chosenSections].map((key) => JSON.parse(key)[0]);
    const onlyFilter = sectionFiles.length > 0 && sectionFiles.every((file) => file === name);
    const loaded = soundOf === name;
    if (loaded) unloadSound();  // stop reading the file before it is deleted
    try {
      const notes = await api(`/api/notes?name=${encodeURIComponent(name)}`, { method: "DELETE" });
      unchecked.delete(name);
      noteList = notes;
      await loadSubjects();
      clearPage();  // the page on show may be from the removed file
      if (panelMode === "page") closePanel();
      forgetChecks(name);
      if (onlyFilter) {
        $("note-status").textContent = `${name} was removed. The only sections chosen were in it, so no `
          + "section filter is set now: the other ticked sources are used in full.";
      }
    } catch (error) {
      if (loaded) {
        const start = $("sound-from").hidden ? null : soundFrom;
        showSound(name, start, panelMode === "checks" ? $("check-marks") : undefined);
      }
      $("note-status").textContent = error.message;
    }
  };
  dialog.showModal();
}

$("file").addEventListener("change", async (event) => {
  const [file] = event.target.files;
  if (!file) return;
  event.target.disabled = true;
  if (/\.zip$/i.test(file.name)) {
    $("watch").inert = true;
    await addZip(file.name, subjectId,
      () => api(`/api/zip?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file }));
    $("watch").inert = false;
  } else if (isMedia(file.name)) {
    $("note-status").textContent = `Adding ${file.name}: sending the file`;
    await addMedia(file);
  } else {
    await addDocument(file.name, subjectId,
      () => api(`/api/notes?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file }));
  }
  event.target.disabled = false;
  event.target.value = "";
});

// Add a file by the request send makes, saying how far it is. It joins the chosen subject,
// which is taken before anything is awaited, as the student may switch while it is added.
// Returns why it was not added, or "".
async function addDocument(name, chosen, send) {
  const status = $("note-status");
  status.textContent = `Adding ${name}: sending the file`;
  addingFile = name;
  const started = Date.now();
  let finished = false, problem = "";
  // The upload request only answers at the end, so ask separately what step it is on.
  const timer = setInterval(async () => {
    try {
      const { step } = await api("/api/progress");
      const seconds = Math.round((Date.now() - started) / 1000);
      const time = seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
      if (step && !finished) status.textContent = `Adding ${name}: ${step.toLowerCase()} (${time} so far)`;
    } catch {}  // a missed update is harmless
  }, 1000);
  try {
    const notes = await send();
    finished = true;
    const told = await intoSubject(notes, name, chosen);
    showNotes(notes);
    await loadSubjects();
    const added = notes.find((note) => note.name.toLowerCase() === name.toLowerCase());
    const few = added?.few_words, unread = added?.unread_pictures;
    status.textContent = few != null ? `${told} ${cutShort(few)} Check it, or download it again.`
      : unread ? `${told} ${unreadPictures(unread)}`
        : added?.pictures_waiting ? `${told} You can ask questions while its pictures are read.` : told;
  } catch (error) {
    finished = true;
    status.textContent = problem = error.message;
  }
  clearInterval(timer);
  addingFile = "";
  return problem;
}
