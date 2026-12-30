// The right panel holds a page of the sources ("page"), the quiz ("quiz") or flashcards
// ("cards"), the study guide ("guide") or the mind map ("map"), each with its page below,
// the notes ("notes"), the saved questions
// ("saved"), answers reported as wrong ("reports"), the important dates ("dates", with the page
// of one below them) or the pages to check ("checks").
let panelMode = null;  // null: closed

const PANEL_TITLES = { page: "Source", quiz: "Quiz", mock: "Mock exam", cards: "Flashcards", guide: "Study guide", map: "Mind map", plan: "Revision plan",
  notes: "Notes", saved: "Saved questions", reports: "Wrong answers",
  dates: "Important dates", checks: "Pages to check" };

// What is open is outlined in the Studio menu, and only there.
function markStudio(mode) {
  for (const [id, shows] of [["quiz", "quiz"], ["mock-button", "mock"], ["cards-button", "cards"], ["guide-button", "guide"], ["notes-button", "notes"], ["saved-button", "saved"], ["reports-button", "reports"], ["dates-button", "dates"], ["map-button", "map"], ["plan-button", "plan"]])
    $(id).setAttribute("aria-current", String(mode === shows));
}

function openPanel(mode, scroll = false) {
  panelMode = mode;
  $("panel").hidden = false;
  $("panel-title").textContent = PANEL_TITLES[mode];
  $("quiz-view").hidden = $("quiz-next").hidden = $("quiz-focus").hidden = mode !== "quiz";
  $("mock-view").hidden = mode !== "mock";
  $("cards-view").hidden = mode !== "cards";
  $("guide-view").hidden = mode !== "guide";
  $("map-view").hidden = mode !== "map";
  $("plan-view").hidden = mode !== "plan";
  $("panel").classList.toggle("wide", mode === "map");
  $("notes-view").hidden = mode !== "notes";
  $("saved-view").hidden = mode !== "saved";
  $("reports-view").hidden = mode !== "reports";
  $("dates-view").hidden = mode !== "dates";
  $("checks-view").hidden = mode !== "checks";
  markStudio(mode);
  if (scroll && narrow()) $("panel").scrollIntoView();  // stacked: it is below the chat
}

function closePanel() {
  hideSound();
  panelMode = null;
  $("panel").hidden = true;
  markStudio(null);
  markPressed();
}

$("panel-close").addEventListener("click", closePanel);

function clearPage() {
  shownPage = null;
  turns += 1;
  hideSound();
  $("page-view").hidden = true;
  clearMarks();
  $("page-turn").hidden = true;
  $("page-link").hidden = true;
  $("page-text").hidden = true;
  $("original-link").hidden = true;
  $("correct-page").hidden = $("corrected-note").hidden = true;
}

let shownPage = null;  // the page on show, as {source, page}
let turns = 0;  // so that a slow reply cannot replace a page chosen after it

// A source opened from its row: its first page, with previous and next.
function openSource(name) {
  markPressed();
  openPanel("page", true);
  openPage(name, 1);
}

function markPressed(button) {
  document.querySelectorAll('button[aria-pressed="true"]').forEach((b) => b.setAttribute("aria-pressed", "false"));
  button?.setAttribute("aria-pressed", "true");
}

const contextOf = (source, page, quote) =>
  api(`/api/context?source=${encodeURIComponent(source)}&page=${page}`
    + (quote ? `&quote=${encodeURIComponent(quote)}` : ""));

function showTurns(context) {
  // Known only once the server has said what the page holds now.
  $("correct-page").hidden = false;
  $("corrected-note").hidden = !context.corrected;
  $("page-turn").hidden = false;
  const heard = isTranscript(context.source);
  $("page-count").textContent = `${heard ? "Part" : "Page"} ${context.page} of ${context.pages}`;
  $("page-before").textContent = heard ? "‹ Previous part" : "‹ Previous";
  $("page-after").textContent = heard ? "Next part ›" : "Next ›";
  showHeardMarks($("heard-marks"), context);
  if (heard) {
    showSound(context.source, context.start);
    $("viewer-hint").textContent = `${context.source}, ${clock(context.start)} to ${clock(context.end)}. `
      + "Machine transcript: it can mishear names, numbers and terms.";
  }
  $("page-before").disabled = context.page <= 1;
  $("page-after").disabled = context.page >= context.pages;
}

async function openPage(source, page) {
  const turn = ++turns;
  try {
    const context = await contextOf(source, page);
    if (turn !== turns) return;
    drawPage(context);
    showTurns(context);
  } catch (error) {
    if (turn !== turns) return;
    clearPage();
    $("page-view").hidden = false;
    $("viewer-hint").textContent = error.message;
  }
}

$("page-before").addEventListener("click", () => {
  markPressed();
  openPage(shownPage.source, shownPage.page - 1);
});
$("page-after").addEventListener("click", () => {
  markPressed();
  openPage(shownPage.source, shownPage.page + 1);
});

async function showPage(passage, button, mode = "page", scroll = false) {
  openPanel(mode, scroll);
  markPressed(button);
  drawPage(passage);
  const turn = ++turns;
  try {
    const context = await contextOf(passage.source, passage.page, passage.quote);
    if (turn !== turns) return;
    showTurns(context);
    if (isTranscript(passage.source)) $("page-text").textContent = context.text;
    if (passage.quote) showMarks(passage.quote, context.boxes, scroll);
  } catch {
    if (turn !== turns) return;
    $("page-turn").hidden = true;  // the notes were removed since
    $("correct-page").hidden = true;
    if (passage.quote) showMarks(passage.quote, [], scroll);
  }
}

// What a cited line reads as, without the bars of a table row.
const quoteText = (quote) => quote.replace(/[ \t]*\|[| \t]*/g, " ").trim();

function clearMarks() {
  $("page-marks").replaceChildren();
  $("quote-note").hidden = $("quoted-line").hidden = true;
}

// Highlight a cited line where the server found it on the page. Where it did not, or there is
// no picture of the page, show the line itself and say so.
function showMarks(quote, boxes, scroll) {
  const heard = isTranscript(shownPage.source);
  const marked = heard ? markLines(quote) : boxes.length > 0 && !$("page-link").hidden;
  $("quote-note").hidden = false;
  $("quote-note").textContent = marked ? "The quoted line is highlighted."
    : `Could not mark this quoted line ${heard ? "in the transcript" : "on the page"}:`;
  $("quoted-line").hidden = marked;
  $("quoted-line").textContent = quoteText(quote);
  $("page-marks").replaceChildren(...boxes.map(([x, y, width, height]) => {
    const mark = element("span");
    Object.assign(mark.style, { left: `${x * 100}%`, top: `${y * 100}%`,
      width: `${width * 100}%`, height: `${height * 100}%` });
    return mark;
  }));
  if (scroll && marked && heard) $("page-text").querySelector("mark").scrollIntoView({ block: "nearest" });
  else if (scroll && marked) {
    const show = () => $("page-marks").firstChild?.scrollIntoView({ block: "nearest" });
    if ($("page-marks").hidden) $("page-image").addEventListener("load", show, { once: true });
    else show();
  }
}

// Highlight the quoted lines in a transcript's text. False if any of them is not there.
function markLines(quote) {
  const holder = $("page-text");
  const text = holder.textContent;
  const lines = quote.split("\n").map((line) => line.trim()).filter(Boolean);
  const spans = lines.map((line) => [text.indexOf(line), line.length]).sort((a, b) => a[0] - b[0]);
  if (!spans.length || spans[0][0] < 0) return false;
  let done = 0;
  holder.textContent = "";
  for (const [at, length] of spans) {
    if (at < done) continue;
    holder.append(text.slice(done, at), element("mark", "", text.slice(at, at + length)));
    done = at + length;
  }
  holder.append(text.slice(done));
  return true;
}

// What to check by listening in a part of a transcript, and where no words were written.
// Each can be played from its time, where the app has the sound of the source.
function showHeardMarks(list, part, source = part.source) {
  const lines = [
    ...(part.unsure ?? []).map(({ start, text }) => [start, `Check by listening, at ${clock(start)}: “${text}”`]),
    ...(part.gaps ?? []).map(([start, end]) => [start, `No words written from ${clock(start)} to ${clock(end)}.`]),
  ];
  list.replaceChildren(...lines.map(([start, line]) => {
    const item = element("li", "", line);
    if (hasSound(source)) item.append(" ", playButton(start));
    return item;
  }));
  list.hidden = !lines.length;
}

// A transcript has no page picture: its words are shown instead.
function drawTranscript(passage) {
  $("page-link").hidden = true;
  $("page-image").removeAttribute("src");
  $("page-text").textContent = passage.text ?? "";
  $("page-text").hidden = false;
}


function drawPage(passage) {
  shownPage = { source: passage.source, page: passage.page };
  showHeardMarks($("heard-marks"), {});
  const image = $("page-image");
  const text = $("page-text");
  $("page-view").hidden = false;
  const heard = isTranscript(passage.source);
  $("correct-page").lastChild.textContent = ` Correct this ${heard ? "part’s" : "page’s"} text`;
  $("corrected-note").textContent = `✎ You corrected this ${heard ? "part’s" : "page’s"} text.`;
  if (heard) showSound(passage.source, passage.start);
  else hideSound();
  $("viewer-hint").textContent = `${passage.source}, ${placeText(passage)}`
    + (passage.needs_check ? ". This page has pictures or tables, so trust the image over the text." : "");
  const original = $("original-link");
  original.hidden = !noteList.find((note) => note.name === passage.source)?.has_original;
  original.href = `/api/original?source=${encodeURIComponent(passage.source)}`;
  if (heard) {
    $("viewer-hint").textContent += ". Machine transcript: it can mishear names, numbers and terms.";
    clearMarks();
    $("correct-page").hidden = $("corrected-note").hidden = true;
    return drawTranscript(passage);
  }
  image.alt = `Page ${passage.page} of ${passage.source}. Its text: ${passage.text ?? ""}`;
  clearMarks();
  $("correct-page").hidden = $("corrected-note").hidden = true;
  // Marks wait for their own picture, so they are never drawn over the page shown before.
  $("page-marks").hidden = true;
  image.removeAttribute("src");
  image.onload = () => { $("page-marks").hidden = false; };
  const link = $("page-link");
  link.hidden = false;
  text.hidden = true;
  image.onerror = () => {  // notes added before the original file was kept
    link.hidden = true;
    if (passage.quote && !$("quote-note").hidden) showMarks(passage.quote, [], false);
    text.textContent = passage.text;
    text.hidden = false;
  };
  image.src = `/api/page?source=${encodeURIComponent(passage.source)}&page=${passage.page}`;
  link.href = image.src;
  link.title = "Open the page full size";
}
