// Mock exam: questions that passed the quiz check, taken from across the topics of the ticked
// notes and written before the clock starts. The student answers against the clock, marks their
// own answers against the notes (no model marks them) and is shown the topics they did worst in,
// with the pages to go back to. A topic is a section of a file, or the whole file where it has none.
const MOCK_LENGTHS = [5, 10, 20];  // questions
const MOCK_MINUTES = [5, 10, 15, 30, 45, 60];

// phase: "setup", "making" (the last page is being tried), "ready", "exam", "review" or "results".
// questions: {item, topic, typed, right: true, false or null while not marked}
const mock = { phase: "setup", run: 0, length: 10, minutes: 15, questions: [], at: 0, scope: "",
  scopeText: "", warnings: [], tried: 0, message: "", ends: 0, timer: null, unsaved: 0 };

const mockPrimary = (text, action) => {
  const button = mockButton(text, action);
  button.className = "primary";
  return button;
};

function mockButton(text, action) {
  const button = element("button", "", text);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function mockRow(...nodes) {
  const row = element("div", "pages");
  row.append(...nodes);
  return row;
}

const mockCount = (n) => n === 1 ? "1 question" : `${n} questions`;

function mockReset(message = "") {
  mock.run += 1;  // a reply still on its way is not used
  clearInterval(mock.timer);
  Object.assign(mock, { phase: "setup", questions: [], at: 0, scope: "", scopeText: "",
    warnings: [], tried: 0, message, unsaved: 0 });
  $("mock-over").hidden = true;
  if (panelMode === "mock") clearPage();
  drawMock();
}

function mockSelect(label, values, chosen, choose) {
  const select = element("select");
  for (const value of values) {
    const option = element("option", "", String(value));
    option.value = value;
    option.selected = value === chosen;
    select.append(option);
  }
  select.addEventListener("change", () => choose(Number(select.value)));
  const holder = element("label", "", label);
  holder.append(select);
  return holder;
}

function drawMockSetup(holder) {
  holder.append(
    element("p", "muted", "A timed set of questions from across the ticked notes. Each one is written and checked against your notes before the clock starts, which can take a few minutes."),
    mockSelect("Questions", MOCK_LENGTHS, mock.length, (n) => { mock.length = n; }),
    mockSelect("Minutes", MOCK_MINUTES, mock.minutes, (n) => { mock.minutes = n; }),
    mockRow(mockPrimary("Make exam", makeMock)));
}

function drawMockMaking(holder) {
  const ready = mock.questions.length;
  const making = mock.phase === "making";
  const counted = `${ready} of ${mockCount(mock.length)} ready`;
  holder.append(making
    ? workingLine(`${counted}. Writing and checking questions; ${mock.tried} ${mock.tried === 1 ? "page" : "pages"} tried.`)
    : element("p", "", ready || !mock.message ? `${counted}.` : ""));
  if (mock.scopeText) holder.append(element("p", "muted", `Scope: ${mock.scopeText}`));
  holder.append(...notices({ warnings: mock.warnings }));
  const buttons = [];
  if (ready) buttons.push(mockPrimary(making ? `Start now with ${mockCount(ready)}`
    : `Start the ${mock.minutes} minute exam`, startMock));
  buttons.push(mockButton(making ? "Stop" : "Back", () => {
    if (!making) return mockReset();
    mock.run += 1;
    mock.phase = "ready";
    mock.message = "Stopped.";
    drawMock();
  }));
  holder.append(mockRow(...buttons));
}

// The next page to try: from the topic with the fewest questions so far, then the fewest tries.
function mockPage(topics) {
  const open = topics.filter((topic) => topic.pages.length);
  open.sort((a, b) => a.made - b.made || a.tried - b.tried);
  return open[0];
}

const shuffled = (list) => list.map((value) => [Math.random(), value])
  .sort((a, b) => a[0] - b[0]).map(([, value]) => value);

// The topics of a plan, ready to draw pages from. Sections of one file that share a name, such as
// two "Summary" sections, are told apart by the first page of each, as their scores are by name.
function mockTopics(planned) {
  const named = (topic) => topic.name ? `${topic.name} · ${shortName(topic.source)}` : shortName(topic.source);
  const uses = new Map();
  for (const topic of planned) uses.set(named(topic), (uses.get(named(topic)) ?? 0) + 1);
  return planned.map((topic) => ({ source: topic.source,
    name: uses.get(named(topic)) > 1 ? `${named(topic)} (from page ${Math.min(...topic.pages)})` : named(topic),
    pages: shuffled(topic.pages), made: 0, tried: 0 }));
}

async function makeMock() {
  const run = ++mock.run;
  const scope = quizScope();
  Object.assign(mock, { phase: "making", questions: [], at: 0, scope, scopeText: "", warnings: [],
    tried: 0, message: "", unsaved: 0 });
  drawMock();
  const asked = { sources: tickedSources(), scope: currentScope(), subject: subjectId || null };
  try {
    const plan = await api("/api/mock-plan", { method: "POST", body: JSON.stringify(asked) });
    if (run !== mock.run) return;
    mock.scopeText = plan.scope_text ?? "";
    mock.warnings = plan.warnings ?? [];
    const topics = shuffled(mockTopics(plan.topics ?? []));
    for (let topic; mock.questions.length < mock.length && (topic = mockPage(topics));) {
      const page = [topic.source, topic.pages.pop()];
      const mark = textChanges.length;
      const reply = await api("/api/card", { method: "POST",
        body: JSON.stringify({ ...asked, asked: [], page }) });
      if (run !== mock.run) return;
      mock.tried += 1;
      topic.tried += 1;
      const item = reply.card;
      if (item && !changedSince(mark, item.source, item.page) && inUse(item.source)
          && !mock.questions.some((q) => q.item.question.toLowerCase() === item.question.toLowerCase())) {
        topic.made += 1;
        mock.questions.push({ item, topic: topic.name, typed: "", right: null });
      }
      drawMock();
    }
    mock.phase = "ready";
    mock.message = plan.scope_empty ? "Nothing in that scope."
      : !mock.questions.length ? "No question could be checked against these notes."
      : mock.questions.length < mock.length ? "No more pages gave a checked question." : "";
  } catch (error) {
    if (run !== mock.run) return;
    mock.phase = "ready";
    mock.message = error.message;
  }
  drawMock();
}

function startMock() {
  mock.run += 1;  // any question still being written is left out
  Object.assign(mock, { phase: "exam", at: 0, message: "", ends: Date.now() + mock.minutes * 60000 });
  clearInterval(mock.timer);
  mock.timer = setInterval(tickMock, 500);
  drawMock();
}

const mockLeft = () => Math.max(0, Math.ceil((mock.ends - Date.now()) / 1000));
const mockTime = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

// Only the clock is redrawn, so that typing is not disturbed.
function tickMock() {
  if (mock.phase !== "exam") return clearInterval(mock.timer);
  const left = mockLeft();
  if (!left) return finishMock("Time is up.");
  const clock = $("mock-left");
  if (clock) {
    clock.textContent = `${mockTime(left)} left`;
    clock.parentElement.classList.toggle("late", left <= 60);
  }
}

function finishMock(message = "") {
  clearInterval(mock.timer);
  // A blank answer starts as missed; the student can still change it.
  for (const q of mock.questions) q.right = q.typed.trim() ? null : false;
  Object.assign(mock, { phase: "review", message });
  drawMock();
  // With another panel open, or none, the end of the time would pass unseen.
  if (message && panelMode !== "mock") $("mock-over").hidden = false;
  $("mock-view").scrollIntoView({ block: "nearest" });
}

function turnMock(by) {
  mock.at += by;
  drawMock();
}

function drawMockExam(holder) {
  const q = mock.questions[mock.at];
  const left = mockLeft();
  const time = element("span", "", `${mockTime(left)} left`);
  time.id = "mock-left";
  const clock = element("p", left <= 60 ? "mock-clock late" : "mock-clock");
  clock.append(element("span", "", `Question ${mock.at + 1} of ${mock.questions.length}`), time);
  const label = element("label", "muted", "Your answer (not saved or sent to the model)");
  label.htmlFor = "mock-attempt";
  const attempt = element("textarea");
  attempt.id = "mock-attempt";
  attempt.rows = 4;
  attempt.value = q.typed;
  attempt.addEventListener("input", () => { q.typed = attempt.value; });
  const back = mockButton("‹ Previous", () => turnMock(-1));
  back.disabled = !mock.at;
  const next = mockButton("Next ›", () => turnMock(1));
  next.disabled = mock.at === mock.questions.length - 1;
  let sure = false;
  const finish = mockButton("Finish", () => {
    const blank = mock.questions.filter((each) => !each.typed.trim()).length;
    if (sure || !blank) return finishMock();
    sure = true;
    finish.textContent = `Finish with ${blank} blank? Press again`;
  });
  holder.append(clock, element("p", "mock-question", q.item.question), ...notices(q.item),
    label, attempt, mockRow(back, next, finish));
  if (panelMode === "mock") attempt.focus({ preventScroll: true });
}

// Open a page under the exam's results, and bring it into view.
async function showMockPage(item, button) {
  await showPage(item, button, "mock");
  $("page-view").scrollIntoView({ block: "nearest" });
}

function mockPageButton(item) {
  const button = mockButton(citeLabel(item), () => showMockPage(item, button));
  button.title = item.source;
  button.setAttribute("aria-pressed", "false");
  return button;
}

function drawMockReview(holder) {
  const see = mockPrimary("See results", showMockResults);
  const todo = element("p", "muted");
  const count = () => {
    const left = mock.questions.filter((q) => q.right === null).length;
    see.disabled = !!left;
    todo.textContent = left ? `${left} still to mark.` : "All marked.";
  };
  holder.append(element("p", "muted", "Mark each answer against your notes. The answers shown were written by the model; if one looks wrong, trust the page."));
  mock.questions.forEach((q, i) => {
    const { item } = q;
    const answer = element("p", "", `Answer: ${item.answer}`);
    answer.append(citation(1, item, "mock"));
    const marks = [["I got it", true], ["I missed it", false]].map(([text, right]) => {
      const button = mockButton(text, () => {
        q.right = right;
        for (const [other, is] of marks) other.setAttribute("aria-pressed", String(q.right === is));
        count();
      });
      button.setAttribute("aria-pressed", String(q.right === right));
      return [button, right];
    });
    holder.append(element("h3", "", `${i + 1}. ${item.question}`),
      element("p", "mock-typed muted", q.typed.trim() ? `You wrote: ${q.typed.trim()}` : "You left this blank."),
      answer, element("blockquote", "", quoteText(item.quote)),
      ...(item.corrected ? [correctedNote(correctionText("cited", item.source))] : []),
      ...(isTranscript(item.source) ? [heardNote(item.unsure ? HEARD.unsure : HEARD.cited)] : []),
      mockRow(...marks.map(([button]) => button)));
  });
  holder.append(todo, mockRow(see));
  count();
}

// Missed questions join the flashcards, so that they come back in later practice.
async function showMockResults() {
  const run = mock.run;
  mock.phase = "results";
  mock.message = "";
  if (panelMode === "mock") clearPage();
  drawMock();
  $("mock-view").scrollIntoView({ block: "nearest" });
  let unsaved = 0;
  for (const { item } of mock.questions.filter((q) => !q.right)) {
    try {
      await api("/api/card-mark", { method: "POST", body: JSON.stringify({ card: item, right: false }) });
    } catch {
      unsaved += 1;
    }
  }
  deck.day = "";  // cards already open look again for what is due
  if (run !== mock.run) return;
  mock.unsaved = unsaved;
  drawMock();
}

// The topics with the most missed questions first, then by the share missed: with a question or
// two in each topic, the share alone would put 1 of 1 above 4 of 5.
function weakTopics(questions) {
  const topics = new Map();
  for (const q of questions) {
    const topic = topics.get(q.topic) ?? { name: q.topic, asked: 0, missed: [] };
    topic.asked += 1;
    if (!q.right) topic.missed.push(q);
    topics.set(q.topic, topic);
  }
  return [...topics.values()].sort((a, b) =>
    b.missed.length - a.missed.length || b.missed.length / b.asked - a.missed.length / a.asked);
}

function drawMockResults(holder) {
  const right = mock.questions.filter((q) => q.right).length;
  const topics = weakTopics(mock.questions);
  const weak = topics.filter((topic) => topic.missed.length);
  holder.append(element("p", "badge", `You got ${right} of ${mockCount(mock.questions.length)}.`));
  if (weak.length) holder.append(element("p", "", "Topics to go back to, most questions missed first:"));
  for (const topic of weak) {
    const seen = new Set();
    const pages = topic.missed.map((q) => q.item).sort((a, b) => a.page - b.page)
      .filter((item) => !seen.has(item.page) && seen.add(item.page));
    holder.append(element("h3", "", topic.name),
      element("p", "muted", `Missed ${topic.missed.length} of ${topic.asked}. Go back to:`),
      mockRow(...pages.map(mockPageButton)));
  }
  const solid = topics.filter((topic) => !topic.missed.length).map((topic) => topic.name);
  if (solid.length) holder.append(element("p", "muted", `Nothing missed in: ${solid.join(", ")}.`));
  if (weak.length) holder.append(element("p", "muted", mock.unsaved
    ? `${mockCount(mock.unsaved)} you missed could not be added to Flashcards.`
    : "The questions you missed are added to your Flashcards."));
  holder.append(mockRow(mockButton("New mock exam", () => mockReset())));
}

function drawMock() {
  const holder = $("mock-view");
  holder.replaceChildren();
  if (mock.message) {
    const message = element("p", "muted", mock.message);
    message.setAttribute("role", "status");
    holder.append(message);
  }
  if (mock.phase === "setup") drawMockSetup(holder);
  else if (mock.phase === "making" || mock.phase === "ready") drawMockMaking(holder);
  else if (mock.phase === "exam") drawMockExam(holder);
  else if (mock.phase === "review") drawMockReview(holder);
  else drawMockResults(holder);
}

// Chosen in the Studio menu: come back to wherever the exam is.
function openMock() {
  $("mock-over").hidden = true;
  clearPage();
  openPanel("mock", true);
  drawMock();
}

// Take out the questions that fail keep. During an exam or its marking the rest carry on.
function dropMockQuestions(keep, message) {
  if (mock.phase === "setup" || mock.phase === "results") return;
  const kept = mock.questions.filter(keep);
  if (kept.length === mock.questions.length) return;
  if (!kept.length && (mock.phase === "exam" || mock.phase === "review")) return mockReset(message);
  mock.questions = kept;
  mock.at = Math.min(mock.at, Math.max(kept.length - 1, 0));
  mock.message = message;
  drawMock();
}

// A new subject or filter drops an exam not yet started; one under way goes on, without the
// questions of a file that has been removed.
function checkMock() {
  if ((mock.phase === "making" || mock.phase === "ready") && mock.scope !== quizScope())
    return mockReset("The sources or filters changed, so the exam was put away.");
  dropMockQuestions(({ item }) => noteList.some(({ name }) => name === item.source),
    "A file was removed, so its questions were taken out.");
}

// A corrected page's question was asked of its old text.
function forgetMock(source, page) {
  dropMockQuestions(({ item }) => item.source !== source || item.page !== page,
    "A page's text changed, so its question was taken out.");
}

$("mock-over-open").addEventListener("click", openMock);

// An exam is kept only in this window: ask before a reload or a close loses it.
addEventListener("beforeunload", (event) => {
  if (mock.phase !== "exam" && mock.phase !== "review") return;
  event.preventDefault();
  event.returnValue = "";
});
