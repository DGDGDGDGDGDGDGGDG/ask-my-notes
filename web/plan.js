// Revision plan: what to study each day, in the right panel. No model is used: it is worked out
// from the test dates written in the notes, the missed cards and the days cards are due.
const revision = { run: 0, shown: "" };

const planDay = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-GB",
  { weekday: "short", day: "numeric", month: "short" });

function planButton(text, act, label) {
  const button = element("button", "", text);
  button.type = "button";
  if (label) button.setAttribute("aria-label", label);
  button.addEventListener("click", act);
  return button;
}

function planTopic(topic) {
  const item = element("li", "plan-topic");
  const word = topic.transcript ? "part" : "p.";
  const pages = [...topic.pages].sort((a, b) => a - b);
  const where = `${topic.source}, ${word} ${pages.join(", ")} · ${missedCards(topic.missed)}`;
  const focus = () => ({ name: topic.name, pages: topic.pages.map((page) => [topic.source, page]),
    scope: quizScope() });
  const row = element("span", "plan-practise");
  row.append(...[["Flashcards", practiseCards], ["Quiz", practiseQuiz]].map(([text, practise]) =>
    planButton(text, () => practise(focus()), `${text} on ${topic.name}`)));
  item.append(element("strong", "", `${topic.again ? "Go over again" : "Revise"}: ${topic.name}`),
    element("span", "muted", where), row);
  return item;
}

// A date as Important dates shows it, opening its page below the plan.
function planDate(found, label) {
  const item = dateItem(found, "plan");
  if (label) item.firstChild.prepend(element("span", "badge", label));
  return item;
}

function planSection(day, today) {
  const offset = Math.round((new Date(`${day.date}T00:00`) - new Date(`${today}T00:00`)) / 864e5);
  const section = element("section", "plan-day");
  section.append(element("h3", "", offset === 0 ? `Today, ${planDay(day.date)}`
    : offset === 1 ? `Tomorrow, ${planDay(day.date)}` : planDay(day.date)));
  const list = element("ul", "hits");
  list.append(...day.tests.map((found) => planDate(found, "Test")),
    ...day.dates.map((found) => planDate(found)));
  if (day.cards) {
    const item = element("li", "plan-topic");
    item.append(element("span", "", `${day.cards === 1 ? "1 saved flashcard" : `${day.cards} saved flashcards`} due`));
    if (offset === 0) item.append(planButton("Practise due cards",
      () => (deck.focus ? practiseCards(null) : openCards())));
    list.append(item);
  }
  list.append(...day.topics.map(planTopic));
  if (!list.childElementCount) list.append(element("li", "muted", "Nothing planned."));
  section.append(list);
  return section;
}

// What the plan could and could not be built around, for each subject.
function planBasis(reply) {
  const lines = reply.subjects.map(({ name, test, topics }) => {
    const of = name ? `${name}: ` : reply.subjects.length > 1 ? "Notes in no subject: " : "";
    if (test) return `${of}${of ? "next" : "Next"} test date: ${planDay(test.days[0])} (“${test.written}” in ${test.source}).`;
    return `${of}${of ? "no" : "No"} test date the app is sure of, so its ${topics === 1 ? "weak topic is" : "weak topics are"} `
      + "spread over the next 7 days.";
  });
  if (!reply.subjects.length) lines.push("No test date the app is sure of was found.");
  if (!reply.subjects.some((subject) => subject.topics)) {
    lines.push("No weak topics yet: they come from flashcards, quiz and mock exam questions you mark as missed.");
  }
  return lines.map((line) => element("p", "", line));
}

function planUnsure(reply) {
  const parts = [];
  if (reply.unsure.length) {
    const group = element("details");
    group.open = true;
    const list = element("ul", "hits");
    list.append(...reply.unsure.map((found) => planDate(found)));
    group.append(element("summary", "", `Test dates the app is unsure of, not planned around (${reply.unsure.length})`), list);
    parts.push(group);
  }
  const more = [];
  if (reply.unsure_other) more.push(`${reply.unsure_other === 1 ? "1 other date needs"
    : `${reply.unsure_other} other dates need`} a check: see Important dates.`);
  if (reply.hard) more.push("Some pages are hard to read, so a date on them may be missed.");
  more.push("Dates can be missed: Important dates in the Studio menu says which kinds.");
  parts.push(...more.map((line) => element("p", "muted", line)));
  return parts;
}

function drawPlan(reply) {
  $("plan-notices").replaceChildren(...notices(reply));
  if (reply.scope_empty) {
    $("plan-body").replaceChildren();
    $("plan-status").textContent = "Nothing in that scope.";
    return;
  }
  $("plan-status").textContent = `The next ${reply.later_days} days. Test dates are from all the sources${
    subjectId ? " of this subject" : ""}, ticked or not; topics and cards from the ticked ones${
    reply.scope_text ? `. Scope: ${reply.scope_text}` : ""}.`;
  $("plan-body").replaceChildren(...planBasis(reply),
    ...reply.days.map((day) => planSection(day, reply.today)), ...planUnsure(reply));
}

// Ask again, and draw only if something changed, so that the place and the keyboard focus stay.
async function showPlan() {
  const run = ++revision.run;
  try {
    const reply = await api("/api/plan", { method: "POST", body: JSON.stringify({
      sources: tickedSources(), scope: currentScope(), subject: subjectId || null }) });
    if (run !== revision.run) return;
    const shown = JSON.stringify(reply);
    if (shown !== revision.shown) drawPlan(reply);
    revision.shown = shown;
  } catch (error) {
    if (run !== revision.run) return;
    revision.shown = "";
    $("plan-body").replaceChildren();
    $("plan-notices").replaceChildren();
    $("plan-status").textContent = error.message;
  }
}

// The ticks, filters or sources changed.
function checkPlan() {
  if (panelMode === "plan") showPlan();
}

$("plan-button").addEventListener("click", () => {
  showStudio(false);
  openList("plan", showPlan);
});
