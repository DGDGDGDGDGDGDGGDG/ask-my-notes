const LABELS = {
  supported: ["supported", "✓ Supported by your notes"],
  unverified: ["unverified", "! Not verified, check the page"],
  "not found": ["missing", "– Not found in your notes"],
};

// A label's words, naming the transcript where there is no page to check.
function labelWords(label, sources) {
  const words = LABELS[label]?.[1] ?? "";
  return sources.length && sources.every(isTranscript) ? words.replace("the page", "the transcript") : words;
}

// A request that failed. The model being off is not a fault, so it is not headed as one.
// "Nothing to search" only for the server's words where no file is added or ticked.
function showFailure(holder, error) {
  holder.className = "answer failed";
  holder.replaceChildren(element("p", "badge", error.body?.off ? "– The model is off"
    : !tickedSources().length && /^(Add a file first|Tick at least one)/.test(error.message)
      ? "– Nothing to search" : "! Something went wrong"),
    element("p", "", error.message));
  if (error.body?.trace) holder.append(whyButton(error.body.trace));
}

const tickedSources = () => [...document.querySelectorAll("#note-list input:checked")].map((box) => box.value);

// What a kind filter could not judge.
const notices = (reply) => (reply.warnings ?? []).map((text) => element("p", "check", text));

// Said of an answer that rests on a page the student corrected.
const CORRECTED = {
  cited: "✎ Uses your correction of the cited page.",
  used: "✎ Uses your correction of a page other than the one cited.",
  searched: "✎ One of the pages searched has your correction.",
};
const correctedNote = (text) => element("p", "corrected", text);

// Said of an answer that rests on a machine transcript.
const HEARD = {
  cited: "Rests on a machine transcript, which can mishear.",
  unsure: "Rests on a part of a machine transcript marked unsure. Check it by listening.",
  used: "Uses words from a machine transcript other than the place cited.",
  searched: "A machine transcript was one of the sources searched.",
};
const heardNote = (text) => element("p", "heard", text);
// A correction of a transcript is of a part, not of a page.
const correctionText = (kind, source) => (source && isTranscript(source)
  ? CORRECTED[kind].replace("page", "part") : CORRECTED[kind]);

// Why an answer is not verified, as found by grounding.py. History saved before has none.
const REASONS = {
  words: "Marked words were not found in the passage checked. Unmarked words are not proven.",
  struck: "The file crosses out or deletes words this answer says, so it may be out of date. "
    + "Check the page.",
  number: "A number or unit in the answer or question is not what the notes checked say.",
  carried: "It uses a word from an earlier answer that the passage checked does not hold.",
  not: "The closest lines in the passage checked and this answer do not agree on “not”.",
  pairing: "The passage checked does not put that number with that word.",
  no_length: "You asked how long, and the answer gives only a date or a time.",
  priority: "It names a priority, such as Should or Could, that the page checked does not.",
  premise: "It only repeats the question, and the passage checked does not hold everything that was asked.",
  picture: "A marked number was only read from a picture, so it may be a guess. Check the page.",
  bare: "A yes or no, or an answer this short, cannot be checked against your notes.",
  circular: "The question asks how to check for something, and the answer only repeats its name. "
    + "Look for the test itself in your notes.",
  partial: "The question asks for several things, and the answer gives only part of a list in "
    + "the passage checked.",
  mixed: "The words are in the passage checked, but they may be from different points in it, "
    + "or the other way round.",
  second: "The words were found, but when asked again the model did not agree that the passage "
    + "gives this as the answer.",
  passed_over: "The page of the passage you picked lacks a word of your question that another "
    + "passage found has, so it may be about something else.",
  novalue: "It names the probability asked for but does not give its value. Check the page for the number.",
  formula: "A formula in the answer is not written that way on the page checked. Compare the signs "
    + "and powers with the page.",
  unplaced: "A power or subscript in this formula could not be placed with certainty when the file "
    + "was converted. Check the page itself.",
  denied: "The page gives these words as a mistake, a myth or something to avoid. Check the page.",
  other_group: "The group size on the page seems to be for a different activity. Check the page.",
  reference: "It is not clear what the question refers to. Ask again with the name in it.",
};

const whyNot = (unbacked) => (unbacked?.reasons ?? []).map((code) => element("p", "check", REASONS[code]));

// The spans count characters as Python does, so an emoji is one and not two.
function markWords(answer, text, spans) {
  const characters = Array.from(text);
  const piece = (from, to) => characters.slice(from, to).join("");
  let done = 0;
  answer.textContent = "";
  for (const [start, end] of spans) {
    answer.append(piece(done, start), element("mark", "unbacked", piece(start, end)));
    done = end;
  }
  answer.append(piece(done));
}

// A question that asked two things: each half is shown as an answer of its own.
function showHalves(holder, reply, question, showCited) {
  holder.className = "answer halves";
  holder.replaceChildren(element("p", "muted", "Two questions in one, so each is answered and "
    + "checked on its own."));
  if (reply.read_as) holder.append(element("p", "muted read-as", `Read as: ${reply.read_as}`));
  if (reply.scope_text) holder.append(element("p", "muted", `Searched only in: ${reply.scope_text}`));
  holder.append(...notices(reply));
  let opened = false;  // the panel shows one page: the first that is cited
  for (const part of reply.parts) {
    const half = element("div", "answer");
    holder.append(half);
    showReply(half, part, question, showCited && !opened);
    opened ||= Boolean(part.page);
  }
  if (reply.trace) holder.append(whyButton(reply.trace));
}

function showReply(holder, reply, question, showCited = true) {
  if (reply.parts) return showHalves(holder, reply, question, showCited);
  const title = reply.read_as || question;  // a follow-up is saved as the full question asked
  const style = LABELS[reply.status][0];
  let label = labelWords(reply.status, (reply.passages ?? []).map((p) => p.source));
  if (reply.picked && reply.status === "not found") label = "– Not found in that passage";
  holder.className = `answer ${style}`;
  holder.replaceChildren(element("p", "badge", label));
  if (reply.picked) {
    holder.append(element("p", "muted", `Written from the ${ordinal(reply.picked)} passage, which you `
      + "picked. It is checked like any other answer."));
  }
  if (reply.part) holder.prepend(element("p", "half-question", reply.read_as));
  else if (reply.read_as) holder.append(element("p", "muted read-as", `Read as: ${reply.read_as}`));
  if (reply.scope_text) {
    const only = reply.status === "not found" ? "Only the chosen scope was searched" : "Searched only in";
    holder.append(element("p", "muted", `${only}: ${reply.scope_text}`));
  }
  holder.append(...notices(reply));
  const answer = element("p", "", reply.text);
  if (reply.unbacked) markWords(answer, reply.text, reply.unbacked.spans);
  if (reply.status !== "not found") holder.append(answer);
  holder.append(...whyNot(reply.unbacked));
  if (reply.quote) holder.append(element("blockquote", "", quoteText(reply.quote)));
  if (reply.corrected) holder.append(correctedNote(correctionText(reply.corrected, reply.source)));
  if (reply.transcript) holder.append(heardNote(HEARD[reply.transcript]));
  if (reply.planted) holder.append(heardNote(`Check the page this cites. ${reply.planted}`));

  const pages = element("div", "pages");
  const seen = new Set();
  let cited;
  for (const passage of reply.passages) {
    const key = `${passage.source} ${passage.page}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const isCited = passage.page === reply.page && passage.source === reply.source;
    const button = element("button", "", `${isCited ? "Cited: " : ""}${citeLabel(passage)}`);
    button.type = "button";
    button.title = passage.source;
    button.setAttribute("aria-pressed", "false");
    const shown = isCited && reply.quote ? { ...passage, quote: reply.quote } : passage;
    button.addEventListener("click", () => showPage(shown, button, "page", true));
    if (isCited) cited = [shown, button];
    pages.append(button);
  }
  if (cited && reply.quote) answer.append(citation(1, cited[0]));
  const actions = element("div", "answer-actions");
  if (reply.status !== "not found") {
    const start = reply.passages.find((p) => p.source === reply.source && p.page === reply.page)?.start;
    const cites = reply.page ? [{ source: reply.source, page: reply.page, quote: reply.quote, start,
      corrected: reply.corrected === "cited" }] : [];
    actions.append(saveToNote({ title, text: reply.text, label: reply.status, cites,
      corrected: reply.corrected, transcript: reply.transcript }));
  }
  // A Not verified answer cites no page, so a report of it keeps the pages searched.
  const reported = new Map();
  for (const p of reply.passages) {
    const cited = p.source === reply.source && p.page === reply.page;
    if (reply.status === "unverified" || (reply.status === "supported" && cited)) {
      reported.set(`${p.source} ${p.page}`, { source: p.source, page: p.page, start: p.start,
        quote: cited ? reply.quote : null });
    }
  }
  const report = { question: title, answer: reply.text, label: reply.status,
    cites: [...reported.values()], reasons: reply.unbacked?.reasons ?? [] };
  actions.append(reportWrong(report));
  if (reply.trace) actions.append(whyButton(reply.trace));
  holder.append(actions);
  const heard = reply.passages.some((passage) => isTranscript(passage.source));
  const searched = element("details", "searched");
  searched.append(element("summary", "", heard ? "Passages searched" : "Pages searched"), pages);
  if (reply.passages.length > 1) searched.append(rankedPassages(holder, reply, question, report));
  holder.append(searched);
  if (cited && showCited) showPage(...cited);
}

// The numbered mark after an answer: opens the cited page with the quoted line highlighted.
function citation(number, page, mode = "page") {
  const button = element("button", "cite", String(number));
  button.type = "button";
  button.title = `${page.source}, ${placeText(page)}`;
  button.setAttribute("aria-label", `Open citation ${number}: ${page.source}, ${placeText(page)}`);
  button.addEventListener("click", () => showPage(page, undefined, mode, true));
  return button;
}

// The questions since the last "New topic", which a follow-up may refer to.
let conversation = [];

function setConversation(turns) {
  conversation = turns;
  $("new-topic").disabled = !turns.length;
}

function divider(text) {
  log.append(element("p", "divider", text));
}

$("new-topic").addEventListener("click", () => {
  setConversation([]);
  divider("New topic");
  $("question").focus();
});

$("ask").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question || $("send").disabled) return;
  closeFind();
  const sources = tickedSources();
  const scope = currentScope();
  $("empty")?.remove();
  const holder = element("div", "answer");
  // Tells this question's steps from those of one asked in another window.
  const turn = `${Date.now()}-${Math.random()}`;
  holder.append(workingLine(addingFile
    ? `Waiting for ${addingFile} to finish being added. Your question is searched after that.`
    : "Working on your question. The first answer takes longest.", turn));
  log.append(element("p", "question", question), holder);
  holder.scrollIntoView({ block: "end" });
  $("question").value = "";
  $("send").disabled = true;
  try {
    const history = conversation.slice(-3);
    const reply = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, sources, history, scope, subject: subjectId || null, turn }) });
    if (reply.scope_empty) {
      showEmptyScope(holder, reply);
    } else {
      showReply(holder, reply, question);
      // A follow-up should refer to what was asked as it was understood.
      setConversation([...conversation, { question: reply.read_as || question, answer: reply.text }].slice(-3));
      if (panelMode === "saved") showSaved();
    }
  } catch (error) {
    showFailure(holder, error);
  }
  $("send").disabled = false;
  holder.scrollIntoView({ block: "nearest" });
});

// A question or quiz asked of a scope that holds nothing: no model was asked.
function showEmptyScope(holder, reply) {
  holder.className = "answer missing";
  holder.replaceChildren(element("p", "badge", "– Nothing in that scope"),
    element("p", "muted", `Scope: ${reply.scope_text}`), ...notices(reply));
}

async function showHistory() {
  const saved = await api("/api/history");
  if (!saved.length) return;
  $("empty")?.remove();
  for (const { question, time, reply } of saved) {
    const holder = element("div", "answer");
    log.append(element("p", "question", question), holder);
    holder.title = `Asked ${time}`;
    showReply(holder, reply, question, false);
  }
  divider("Earlier questions are above. Follow-ups start fresh from here.");
  log.lastElementChild.scrollIntoView({ block: "end" });
}
