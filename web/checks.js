// Pages to check: a source's flagged pages, the original beside the text the app read, and
// the student's corrections. Shown in the right panel.
let checking = null;  // the source on show
let checkPage = null;  // the page on show, as the server last had it
let checkRun = 0;  // so that a slow reply cannot replace a page chosen after it
// Edits not yet saved, by source and page, so that looking elsewhere does not lose them.
const typed = new Map();

const typedKey = () => JSON.stringify([checking, checkPage.page]);
const checkUrl = (page) => `/api/checks?source=${encodeURIComponent(checking)}`
  + (page ? `&page=${page}` : "");
const STATUS = { ok: "✓ Checked, looks right", fixed: "✓ Corrected by you" };

// The link on a source's row, or null when nothing is left to check.
function checkLink({ name, to_check: pages }) {
  if (!pages?.length) return null;
  const unit = isTranscript(name) ? "part" : "page";
  const text = `${pages.length} ${pages.length === 1 ? unit : `${unit}s`} to check`;
  const link = element("button", "check-link", text);
  link.type = "button";
  link.setAttribute("aria-label", `${text} in ${shortName(name)}`);
  link.addEventListener("click", () => openChecks(name, pages[0]));
  return link;
}

function openChecks(source, page) {
  checking = source;
  checkPage = null;
  clearPage();
  markPressed();
  openPanel("checks", true);
  $("check-source").textContent = source;
  $("check-list").replaceChildren();
  $("check-one").hidden = true;
  showCheck(page);
}

async function showCheck(page) {
  const run = ++checkRun;
  $("check-status").textContent = "";
  try {
    const [listed, one] = await Promise.all([api(checkUrl()), api(checkUrl(page))]);
    if (run === checkRun) drawCheck(one, listed);
  } catch (error) {
    if (run !== checkRun) return;
    $("check-one").hidden = true;
    $("check-status").textContent = error.message;
  }
}

function drawList(listed) {
  const heard = isTranscript(checking);
  $("check-intro").textContent = listed.length
    ? (heard ? "Parts of this transcript that may be wrong. Listen to each at the time given."
      : "Pages in this source to look at: they may have been read wrongly, or hold text to be wary of. Compare each with the original.")
    : `Nothing was flagged in this source. You can still correct this ${isTranscript(checking) ? "part" : "page"}.`;
  $("check-list").replaceChildren(...listed.map(({ page, reason, status }) => {
    const button = element("button", status ? "done" : "");
    button.type = "button";
    button.setAttribute("aria-pressed", String(page === checkPage.page));
    button.append(element("strong", "", `${heard ? "Part" : "Page"} ${page}`), element("span", "", STATUS[status] ?? reason));
    button.addEventListener("click", () => showCheck(page));
    const item = element("li");
    item.append(button);
    return item;
  }));
}

function drawCheck(one, listed) {
  checkPage = one;
  drawList(listed);
  $("check-one").hidden = false;
  const heard = isTranscript(checking);
  $("check-heading").textContent = heard
    ? `Part ${one.page}, ${clock(one.start)} to ${clock(one.end)}` : `Page ${one.page}`;
  $("check-original").hidden = heard;
  $("check-unread").hidden = !one.picture_unread;
  showHeardMarks($("check-marks"), one, checking);
  if (heard) showSound(checking, one.start, $("check-marks"));
  else hideSound();
  $("check-text-label").textContent = `${heard ? "Machine transcript" : "Text the app read"} · edit anything wrong`;
  const image = $("check-image");
  const link = $("check-link");
  link.hidden = heard;
  image.alt = `The original of page ${one.page} of ${checking}`;
  image.onerror = () => { link.hidden = true; };
  if (heard) {
    image.removeAttribute("src");
  } else {
    image.src = `/api/page?source=${encodeURIComponent(checking)}&page=${one.page}`;
    link.href = image.src;
  }
  $("check-text").value = typed.get(typedKey())?.text ?? one.text;
  showSuggestions();
  showButtons();
}

// The line with a suggested word put in place of the one heard.
function useWord(line, { word, term }) {
  const cased = word[0] === word[0].toUpperCase() ? term[0].toUpperCase() + term.slice(1) : term;
  return line.replace(new RegExp(`\\b${word}\\b`, "g"), cased);
}

// Where a suggestion's line is in the text, also once other suggestions for that line are used.
function suggestedAt(lines, item) {
  let forms = [item.line];
  for (const other of checkPage.misheard) {
    if (other !== item && other.number === item.number) {
      forms = forms.concat(forms.map((line) => useWord(line, other)));
    }
  }
  return lines.findIndex((line) => forms.includes(line));
}

// Words that may have been misheard. "Use" only edits the text below: nothing is saved until
// the student saves it, after listening.
function showSuggestions() {
  const text = () => $("check-text").value.split("\n");
  // One whose line has been edited no longer applies.
  const items = (checkPage.misheard ?? []).filter((item) => suggestedAt(text(), item) >= 0);
  $("check-heard").replaceChildren(...items.map((suggestion) => {
    const { word, term, line, start } = suggestion;
    const item = element("li", "", `At ${clock(start)}, “${word}” may be “${term}”: “${line}” `);
    if (hasSound(checking)) item.append(playButton(start), " ");
    const use = element("button", "play", `Use “${term}”`);
    use.type = "button";
    use.addEventListener("click", () => {
      const lines = text();
      const at = suggestedAt(lines, suggestion);
      if (at < 0) {
        item.replaceChildren(`The line with “${word}” has been edited, so nothing was changed.`);
        return;
      }
      lines[at] = useWord(lines[at], suggestion);
      $("check-text").value = lines.join("\n");
      $("check-text").dispatchEvent(new Event("input"));
      item.replaceChildren(`“${word}” changed to “${term}” below. Save the correction to keep it.`);
    });
    item.append(use);
    return item;
  }));
  $("check-heard").hidden = !items.length;
}

// What can be done with the page depends on whether its text is being edited.
function showButtons() {
  const edited = $("check-text").value !== checkPage.text;
  $("check-right").hidden = edited || Boolean(checkPage.status);
  $("check-save").disabled = !edited;
  $("check-undo").hidden = !edited && !checkPage.status;
  $("check-state").textContent = edited ? "Not saved yet." : STATUS[checkPage.status] ?? "";
}

$("check-text").addEventListener("input", () => {
  const text = $("check-text").value;
  if (text === checkPage.text) typed.delete(typedKey());
  else typed.set(typedKey(), { text, seen: typed.get(typedKey())?.seen ?? checkPage.text });
  showButtons();
});

// After a change on the server: the source rows, any results on show and the quiz follow it.
async function changed(source, page) {
  showNotes(await api("/api/notes"));
  textChanges.push(JSON.stringify([source, page]));
  forgetQuiz(source, page);
  forgetMock(source, page);
  forgetCards(source, page);
  forgetGuide(source, page);
  forgetSheet(source, page);
}

async function sendCheck(request) {
  const buttons = ["check-right", "check-save", "check-undo"].map($);
  for (const button of buttons) button.disabled = true;
  $("check-status").textContent = "";
  const source = checking;
  const run = checkRun;  // another page may be opened while this is being saved
  const key = typedKey();
  const sent = $("check-text").value;
  try {
    const one = await request();
    const listed = run === checkRun ? await api(checkUrl()) : null;
    // What was typed while this was being saved stays, as an edit of the page as it is now.
    const now = run === checkRun ? $("check-text").value : typed.get(key)?.text ?? sent;
    if (now !== sent && now !== one.text) typed.set(key, { text: now, seen: one.text });
    else typed.delete(key);
    if (run === checkRun) drawCheck(one, listed);
    await changed(source, one.page);
  } catch (error) {
    if (run === checkRun) {
      showButtons();
      $("check-status").textContent = error.message;
    }
  }
  for (const button of [buttons[0], buttons[2]]) button.disabled = false;
  if (checkPage) showButtons();
}

const putCheck = (status) => {
  const { page, text } = checkPage;
  const draft = typed.get(typedKey());
  const body = JSON.stringify({ source: checking, page, status,
    text: draft?.text ?? text, seen: draft?.seen ?? text });
  return sendCheck(() => api("/api/checks", { method: "PUT", body }));
};

$("check-right").addEventListener("click", () => putCheck("ok"));
$("check-save").addEventListener("click", () => putCheck("fixed"));
$("check-undo").addEventListener("click", () => {
  // Undo drops what is being typed first, and only then what was saved.
  if (typed.delete(typedKey())) {
    $("check-text").value = checkPage.text;
    showSuggestions();
    return showButtons();
  }
  sendCheck(() => api(checkUrl(checkPage.page), { method: "DELETE" }));
});

$("correct-page").addEventListener("click", () => openChecks(shownPage.source, shownPage.page));

// Closing or reloading the tab would lose what was not saved, so the browser asks first.
addEventListener("beforeunload", (event) => {
  if (typed.size) event.preventDefault();
});

// A removed source takes its unsaved edits with it.
function forgetChecks(source) {
  for (const key of typed.keys()) if (JSON.parse(key)[0] === source) typed.delete(key);
  if (panelMode === "checks" && checking === source) closePanel();
}
