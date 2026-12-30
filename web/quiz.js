// Pages already asked about, and how the student marked themselves since the page was opened.
const quizzed = [];
const score = { right: 0, marked: 0 };

// Pages whose text changed since this tab was opened, in order. A question or card that was
// being written from one of them is not used.
const textChanges = [];
const changedSince = (mark, source, page) => textChanges.slice(mark).includes(JSON.stringify([source, page]));
const inUse = (source) => visibleNotes().some(({ name }) => name === source);

let quizBusy = false;
let quizQuestion = null;  // the quiz question on show, as {item, revealed, scope}

// What a question was asked of. A new source leaves it as it is; a new subject or filter does not.
const quizScope = () => JSON.stringify([subjectId, [...unchecked].sort(), $("page-from").value,
  $("page-to").value, [...chosenSections].sort(), chosenKinds()]);

let quizFocus = null;
let quizAgain = false;  // another topic was chosen while a question was being written
const quizWritten = [];  // [source, page, question, answer] shown, so that a topic gets new ones
const TOPIC_TRIES = 8;  // pages of a topic tried for one question
const drawQuizFocus = () => drawFocus($("quiz-focus"), quizFocus, () => practiseQuiz(null));

// One question from the topic's pages: those asked least since the topic was chosen, and among
// those the pages with missed cards first, which is the order they are given in. A page that gave one is
// asked for a different one; only if no page has another may one come again. {} where none could
// be checked, and null where another topic was chosen meanwhile.
async function topicQuestion(focus, holder) {
  const asked = (source, page) => quizzed.filter(([s, p]) => s === source && p === page).length;
  focus.asked ??= [];
  const turns = (source, page) => focus.asked.filter(([s, p]) => s === source && p === page).length;
  const pages = focus.pages.filter(([source]) => inUse(source))
    .sort((a, b) => turns(...a) - turns(...b));
  const tries = [...pages.map((page) => [page, quizWritten]),
    ...pages.filter((page) => asked(...page)).map((page) => [page, []])];
  let tried = 0;
  for (const [page, have] of tries) {
    if (tried === TOPIC_TRIES) break;
    const reply = await api("/api/card", { method: "POST", body: JSON.stringify({
      sources: tickedSources(), asked: [], page, have, scope: currentScope(),
      subject: subjectId || null }) });
    if (focus !== quizFocus) return null;
    if (reply.scope_empty) return reply;
    if (reply.card) return { ...reply.card, scope_text: reply.scope_text,
      ...(reply.warnings ? { warnings: reply.warnings } : {}) };
    if (reply.page) {
      tried += 1;
      holder.replaceChildren(workingLine(`Writing a question and checking it against your notes: ${
        tried} ${tried === 1 ? "page" : "pages"} tried.`));
    }
  }
  return {};
}

// Quiz on a topic of the mind map, or, with null, on everything ticked again.
function practiseQuiz(focus) {
  quizFocus = focus;
  quizQuestion = null;
  clearPage();
  openPanel("quiz", true);
  drawQuizFocus();
  if (!quizBusy) return askQuiz();
  quizAgain = true;
  $("quiz-view").replaceChildren(workingLine("Writing a question and checking it against your notes. This can take a minute."));
}

// Drop the question on show if it may no longer come from what is chosen now.
function checkQuiz() {
  if (quizFocus && !keptFocus(quizFocus)) {
    quizFocus = null;
    drawQuizFocus();
  }
  const old = quizQuestion;
  if (!old || (old.scope === quizScope() && inUse(old.item.source))) return;
  quizQuestion = null;
  const holder = $("quiz-view");
  holder.className = "answer quiz";
  holder.replaceChildren(element("p", "muted", "The sources or filters changed, so that question was put away."));
  if (panelMode === "quiz") clearPage();
}

// A corrected page's question was asked of its old text.
function forgetQuiz(source, page) {
  if (quizQuestion?.item.source !== source || quizQuestion.item.page !== page) return;
  quizQuestion = null;
  $("quiz-view").replaceChildren(element("p", "muted", "That page's text changed, so the question was put away."));
}

async function askQuiz() {
  if (quizBusy) return;
  quizBusy = true;
  quizQuestion = null;
  clearPage();
  quizFocus = keptFocus(quizFocus);
  drawQuizFocus();
  const focus = quizFocus;
  const asked = quizScope();
  const mark = textChanges.length;
  const holder = $("quiz-view");
  holder.className = "answer quiz";
  holder.replaceChildren(workingLine("Writing a question and checking it against your notes. This can take a minute."));
  $("quiz-next").disabled = true;
  try {
    const item = focus ? await topicQuestion(focus, holder) : await api("/api/quiz", { method: "POST", body: JSON.stringify({ sources: tickedSources(), asked: quizzed, scope: currentScope(), subject: subjectId || null }) });
    if (!item || focus !== quizFocus) {
      // another topic was chosen: its question is asked below
    } else if (asked !== quizScope()) {  // changed while the question was being written
      holder.replaceChildren(element("p", "muted", "The sources or filters changed while the question was being written."));
    } else if (item.scope_empty) {
      showEmptyScope(holder, item);
    } else if (!item.question) {
      holder.replaceChildren(element("p", "muted", "No question could be checked on these pages. Try again, or use all ticked sources."));
    } else if (!inUse(item.source) || changedSince(mark, item.source, item.page)) {
      holder.replaceChildren(element("p", "muted", "That page changed or left this subject while the question was being written."));
    } else {
      quizzed.push([item.source, item.page]);
      focus?.asked.push([item.source, item.page]);
      quizWritten.push([item.source, item.page, item.question, item.answer]);
      quizQuestion = { item, revealed: false, scope: asked };
      showQuestion(holder, item);
    }
  } catch (error) {
    showFailure(holder, error);
  }
  quizBusy = false;
  $("quiz-next").disabled = false;
  if (quizAgain) {
    quizAgain = false;
    askQuiz();
  }
}

// Chosen in the Studio menu: come back to the question on show, or ask one if there is none.
function openQuiz() {
  clearPage();
  openPanel("quiz", true);
  if (!quizQuestion) askQuiz();
  else if (quizQuestion.revealed) showQuizPage(quizQuestion.item);
}

function showQuizPage(item, button) {
  showPage(item, button, "quiz");
}

function showQuestion(holder, item) {
  const id = `attempt-${quizzed.length}`;
  const label = element("label", "muted", "Your answer (not saved or marked)");
  label.htmlFor = id;
  const attempt = element("textarea");
  attempt.id = id;
  attempt.rows = 2;
  const reveal = element("button", "", "Show answer");
  reveal.type = "button";
  holder.replaceChildren(element("p", "badge", "Quiz question"), element("p", "", item.question),
    ...(item.scope_text ? [element("p", "muted", `Scope: ${item.scope_text}`)] : []), ...notices(item),
    label, attempt, reveal);
  if (panelMode === "quiz") attempt.focus({ preventScroll: true });
  reveal.addEventListener("click", () => {
    reveal.remove();
    showAnswer(holder, item);
  });
}

function showAnswer(holder, item) {
  quizQuestion.revealed = true;
  const source = element("button", "", citeLabel(item));
  source.type = "button";
  source.title = item.source;
  source.setAttribute("aria-pressed", "false");
  source.addEventListener("click", () => showQuizPage(item, source));
  const answer = element("p", "", item.answer);
  answer.append(citation(1, item, "quiz"));
  const pages = element("div", "pages");
  pages.append(source);

  const marks = element("div", "pages");
  for (const [text, right] of [["I got it", true], ["I missed it", false]]) {
    const button = element("button", "", text);
    button.type = "button";
    button.addEventListener("click", () => {
      score.marked += 1;
      score.right += right ? 1 : 0;
      const said = element("p", "muted", `${score.right} of ${score.marked} so far.`);
      said.setAttribute("role", "status");
      marks.replaceChildren(said);
      keepQuizMark(item, right, said);
    });
    marks.append(button);
  }
  holder.append(answer, element("blockquote", "", quoteText(item.quote)),
    ...(item.corrected ? [correctedNote(correctionText("cited", item.source))] : []),
    ...(isTranscript(item.source) ? [heardNote(item.unsure ? HEARD.unsure : HEARD.cited)] : []),
    element("p", "muted", `Written by the model. If it looks wrong, trust the ${isTranscript(item.source) ? "transcript" : "page"}.`), pages, marks);
  if (panelMode === "quiz") showQuizPage(item, source);
}

// A missed question joins the flashcards, so that it comes back and is marked on the mind map. A
// right one counts only for a question kept already.
async function keepQuizMark(item, right, said) {
  try {
    await api("/api/card-mark", { method: "POST",
      body: JSON.stringify({ card: item, right, saved_only: right }) });
    deck.day = "";  // cards already open look again for what is due
    if (!right) said.textContent += " Added to your Flashcards, so it comes back.";
  } catch (error) {
    said.textContent += ` ${right ? "Your mark was not saved." : "It could not be added to Flashcards."} ${error.message}`;
  }
}

$("quiz-next").addEventListener("click", () => {
  if (panelMode === "quiz") askQuiz();
});
