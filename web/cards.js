// Flashcards: questions and answers that passed the quiz check, made one page at a time and
// shown in the right panel. A page that fails the check gives no card. Cards marked as got or missed
// are kept, and come back on a later day (practice.py). Missed ones come back sooner (practice.js).
// Once every page has been tried, asking for more goes over the pages that have a card again.
const CARD_BATCH = 10;  // cards made before stopping to ask for more

const deck = { cards: [], later: [], used: [], at: 0, turned: false, making: false, run: 0,
  scope: "", scopeText: "", left: null, turn: 0, from: 0, pickedWeak: false, marking: false,
  day: "", checking: false, focus: null };

// A topic of the mind map to practise: {name, pages: [[source, page]], scope}, or null. It holds
// only while the sources and filters stay as they were when it was chosen.
const keptFocus = (focus) =>
  focus && focus.scope === quizScope() && focus.pages.some(([source]) => inUse(source)) ? focus : null;
const inFocus = (focus, source, page) =>
  !focus || focus.pages.some(([s, p]) => s === source && p === page);

// Say which topic is being practised, with the way back to everything ticked.
function drawFocus(holder, focus, clear) {
  if (!focus) return holder.replaceChildren();
  const all = element("button", "", "Use all ticked sources");
  all.type = "button";
  all.addEventListener("click", clear);
  holder.replaceChildren(element("p", "muted", `Only the pages of “${focus.name}”.`), all);
}

let drawnSource = null;  // the card whose source is drawn

// Say what was done and what to do next, below the card.
function cardsStatus(text, running = false) {
  $("cards-status").replaceChildren(running ? workingLine(text) : text);
}

function drawCards() {
  const card = deck.cards[deck.at];
  drawFocus($("cards-focus"), deck.focus, () => practiseCards(null));
  $("cards-scope").textContent = deck.scope && (deck.scopeText || !deck.focus)
    ? `Scope: ${deck.scopeText || "all ticked sources"}` : "";
  $("card").hidden = $("card-count").hidden = !card;
  $("card-source").hidden = !card || !deck.turned;
  $("card-next").hidden = deck.cards.length < 2;
  $("card-missed").hidden = $("card-got").hidden = !card || !deck.turned;
  $("card-missed").disabled = $("card-got").disabled = deck.marking;
  $("cards-stop").hidden = !deck.making;
  $("cards-anki").hidden = !deck.cards.length;
  $("cards-early").hidden = deck.making || !deck.later.length;
  const made = deck.cards.length + deck.later.length;
  $("cards-more").hidden = deck.making || (deck.left === 0 && !made);
  $("cards-more").textContent = made ? "Make more cards" : "Make cards";
  if (!card) return $("card-source").replaceChildren();
  $("card").textContent = deck.turned ? card.answer : card.question;
  $("card").setAttribute("aria-label",
    deck.turned ? `Answer: ${card.answer} Turn back` : `Question: ${card.question} Turn over`);
  const why = card.weak !== undefined ? " · one you missed"
    : card.review && card.days === undefined ? " · due again" : "";
  $("card-count").textContent =
    `Card ${deck.at + 1} of ${deck.cards.length}${why} · click to turn · only checked cards are shown`;
  drawCardSource(card);
}

// What backs the answer, under a turned card.
function drawCardSource(card) {
  const holder = $("card-source");
  // Drawn once for a card, so that making more cards does not move the focus off it.
  if (!deck.turned) return holder.replaceChildren();
  if (holder.firstChild && drawnSource === card) return;
  drawnSource = card;
  const where = element("p", "muted", citeLabel(card));
  where.title = card.source;
  where.append(citation(1, card, "cards"));
  holder.replaceChildren(where, element("blockquote", "", quoteText(card.quote)),
    ...(card.corrected ? [correctedNote(correctionText("cited", card.source))] : []),
    ...(isTranscript(card.source) ? [heardNote(card.unsure ? HEARD.unsure : HEARD.cited)] : []),
    element("p", "muted", `Written by the model. If it looks wrong, trust the ${isTranscript(card.source) ? "transcript" : "page"}.`));
}

function showCard(at) {
  deck.at = at;
  deck.turned = false;
  if (panelMode === "cards") clearPage();
  drawCards();
}

// Go to the next card. What was said of the last one is cleared, unless cards are being made.
function goOn() {
  if (!deck.making) cardsStatus("");
  showCard(nextCard(deck));
  checkDay();
}

const inDays = (days) => days === 1 ? "tomorrow" : `in ${days} days`;

// "Got it" or "Missed it" on a turned card. The server keeps it and says when it is due again.
async function markCard(right) {
  const card = deck.cards[deck.at];
  if (!card || deck.marking) return;
  deck.marking = true;
  drawCards();
  try {
    const { weak, days } = await api("/api/card-mark",
      { method: "POST", body: JSON.stringify({ card, right }) });
    delete card.review;
    delete card.days;
    if (weak === null) {
      delete card.weak;
      delete card.due;
    } else card.weak = weak;
    deck.marking = false;
    if (deck.cards[deck.at] === card) goOn();
    else drawCards();
    if (!deck.making) cardsStatus(weak === null ? `That card is due again ${inDays(days)}.`
      : right ? "That card will come back once more, a bit later." : "That card will come back soon.");
  } catch (error) {
    deck.marking = false;
    // A card that was got right and was not weak can be passed by though it was not saved.
    if (right && card.weak === undefined && deck.cards[deck.at] === card) goOn();
    else drawCards();
    cardsStatus(error.message);
  }
}

// The cards kept from before, for what is chosen now: those due open the deck, and need no model.
async function savedCards() {
  const { focus } = deck;
  const { cards, later } = await api("/api/weak-cards", { method: "POST", body: JSON.stringify({
    sources: tickedSources(), scope: currentScope(), subject: subjectId || null }) });
  const wanted = ({ source, page }) => inFocus(focus, source, page);
  return { cards: cards.filter(wanted), later: later.filter(wanted) };
}

const cardKey = (card) => JSON.stringify([card.source, card.page, card.question]);
const today = () => new Date().toDateString();

// A window left open into another day: bring in the cards that have become due, ahead of the rest.
async function checkDay() {
  if (!deck.scope || deck.scope !== quizScope() || deck.day === today()) return;
  if (deck.making || deck.marking || deck.checking) return;
  const { run, scope } = deck;
  const day = today();
  deck.checking = true;
  try {
    const { cards, later } = await savedCards();
    if (run !== deck.run || scope !== quizScope() || deck.marking) return;
    const held = new Map(deck.cards.map((card) => [cardKey(card), card]));
    const due = cards.flatMap((card) => {
      const old = held.get(cardKey(card));
      if (!old) return [card];
      // Held already: it has become due if it was shown early, or was marked in this window.
      const became = card.review && (!old.review || old.days !== undefined);
      if (old.days !== undefined) delete old.days;
      if (card.review) old.review = true;
      return became ? [old] : [];
    });
    deck.day = day;
    deck.later = later.filter((card) => !held.has(cardKey(card)));
    if (!due.length) return drawCards();
    deck.cards = [...due, ...deck.cards.filter((card) => !due.includes(card))];
    deck.from = 0;
    cardsStatus(due.length === 1 ? "1 more card is due today." : `${due.length} more cards are due today.`);
    showCard(0);
  } catch (error) {  // tried again at the next card or visit
    cardsStatus(error.message);
  } finally {
    deck.checking = false;
  }
}

// Show the cards that are due on a later day too.
function showLater() {
  const first = deck.cards.length;
  deck.cards.push(...deck.later);
  deck.later = [];
  cardsStatus("");
  showCard(first ? deck.at : 0);
}

function stopCards(text) {
  deck.run += 1;  // a reply still on its way is not used
  deck.making = false;
  cardsStatus(text);
  drawCards();
}

// Try one page after another until the batch is made, no page is left or it is stopped. With
// again, pages that have a card are then gone over once more, for other questions.
async function makeCards(again = false) {
  if (deck.making) return;
  const run = ++deck.run;
  const scope = quizScope();
  deck.focus = keptFocus(deck.focus);
  const { focus } = deck;
  const unused = ([source, page]) => !deck.used.some(([s, p]) => s === source && p === page);
  const fresh = deck.scope !== scope;
  if (fresh) Object.assign(deck, { cards: [], later: [], used: [], at: 0, turned: false, left: null,
    turn: 0, from: 0, pickedWeak: false, day: today() });
  Object.assign(deck, { making: true, scope });
  $("cards-notices").replaceChildren();
  let goal = deck.cards.length + CARD_BATCH;
  let tried = 0;
  cardsStatus("Writing a card and checking it against your notes. This can take a minute.", true);
  drawCards();
  try {
    if (fresh) {
      try {
        const { cards, later } = await savedCards();
        if (run !== deck.run) return;
        if (scope !== quizScope()) return checkCards();
        deck.cards = cards;
        deck.later = later;
        // No second card for the pages of these.
        deck.used = [...cards, ...later].map((card) => [card.source, card.page]);
        goal += cards.length;
        drawCards();
      } catch (error) {  // new cards can still be made
        $("cards-notices").replaceChildren(element("p", "check", error.message));
      }
    }
    while (deck.cards.length < goal) {
      const mark = textChanges.length;
      const have = [...deck.cards, ...deck.later];
      // For a topic, its pages are asked for one by one; otherwise the server picks the page.
      const wanted = focus?.pages.find((page) => inUse(page[0]) && unused(page));
      const reply = focus && !wanted ? {} : await api("/api/card", { method: "POST", body: JSON.stringify({
        sources: tickedSources(), asked: deck.used, page: wanted, scope: currentScope(),
        subject: subjectId || null,
        have: have.map((card) => [card.source, card.page, card.question, card.answer]) }) });
      if (run !== deck.run) return;
      if (scope !== quizScope()) return checkCards();
      deck.scopeText = reply.scope_text ?? "";
      if (reply.warnings) $("cards-notices").replaceChildren(...notices(reply));
      if (reply.scope_empty) {
        deck.left = 0;
        return stopCards("Nothing in that scope.");
      }
      // Its page was corrected, or its file left the subject, while it was being written.
      if (reply.page && (changedSince(mark, ...reply.page) || !inUse(reply.page[0]))) continue;
      const done = wanted ?? reply.page;
      if (done) deck.used.push(done);
      if (reply.page) tried += 1;
      deck.left = focus ? focus.pages.filter((page) => inUse(page[0]) && unused(page)).length : reply.left;
      if (reply.card && ![...deck.cards, ...deck.later].some((card) => cardKey(card) === cardKey(reply.card)))
        deck.cards.push(reply.card);
      if (!deck.left) {
        if (!again) break;
        again = false;  // once over in one go
        const carded = new Set([...deck.cards, ...deck.later].map((c) => JSON.stringify([c.source, c.page])));
        const before = deck.used.length;
        deck.used = deck.used.filter((page) => !carded.has(JSON.stringify(page)));
        if (deck.used.length === before) break;
        continue;
      }
      cardsStatus(`Making cards: ${tried} ${tried === 1 ? "page" : "pages"} tried, ${deck.left} to go.`, true);
      drawCards();
    }
    const next = Math.min(...deck.later.map((card) => card.days));
    const none = deck.left !== 0 ? "" : deck.later.length
      ? `No card is due today. The next one is due ${inDays(next)}.`
      : `No card could be checked against ${focus ? "these pages" : "this scope"}.`;
    stopCards(!deck.cards.length ? none
      : deck.left === 0 ? `Every page ${focus ? "of this topic" : "in this scope"} has been tried.` : "");
  } catch (error) {
    if (run !== deck.run) return;
    for (const node of [...$("cards-notices").children]) {
      if (node.textContent === error.message) node.remove();  // said once, below
    }
    stopCards(error.message);
  }
}

// Drop the cards if they may no longer come from what is chosen now.
function checkCards() {
  const gone = [...deck.cards, ...deck.later].some((card) => !inUse(card.source));
  if (!deck.scope || (deck.scope === quizScope() && !gone)) {
    if (!deck.making) deck.left = null;  // a source may have been added: more can be asked for
    return drawCards();
  }
  Object.assign(deck, { cards: [], later: [], used: [], at: 0, turned: false, left: null, scope: "",
    focus: keptFocus(deck.focus) });
  if (panelMode === "cards") clearPage();
  $("cards-notices").replaceChildren();
  stopCards("The sources or filters changed, so the cards were put away.");
}

// A corrected page's card was made from its old text; the page may be tried again.
function forgetCards(source, page) {
  const same = (s, p) => s === source && p === page;
  // A second pass takes a page out of used before it gets to it, so the cards are looked at too.
  const carded = [...deck.cards, ...deck.later].map((card) => [card.source, card.page]);
  if (![...deck.used, ...carded].some(([s, p]) => same(s, p))) return;
  deck.used = deck.used.filter(([s, p]) => !same(s, p));
  const kept = deck.cards.filter((card) => !same(card.source, card.page));
  const lost = kept.length < deck.cards.length;
  deck.cards = kept;
  deck.later = deck.later.filter((card) => !same(card.source, card.page));
  deck.at = 0;
  deck.turned = false;
  deck.left = null;
  if (lost) cardsStatus("That page's text changed, so its card was put away.");
  drawCards();
}

// Every card made so far, as a file for Anki, with what a turned card shows.
function saveCards() {
  const text = ankiText(deck.cards.map((card) => ({ ...card, place: placeText(card),
    quote: quoteText(card.quote), notes: [
      ...(card.corrected ? [correctionText("cited", card.source)] : []),
      ...(isTranscript(card.source) ? [card.unsure ? HEARD.unsure : HEARD.cited] : []),
      "Written by the model. If it looks wrong, trust the source."] })));
  saveFile({ name: "flashcards.txt", text });
  const count = deck.cards.length === 1 ? "1 card" : `${deck.cards.length} cards`;
  cardsStatus(`Saved ${count} to flashcards.txt in your downloads. In Anki, choose File, then Import.`);
}

// Chosen in the Studio menu: come back to the cards, or start making them if there are none.
function openCards() {
  clearPage();
  openPanel("cards", true);
  checkCards();
  if (!deck.scope) makeCards();
  else {
    drawCards();
    checkDay();
  }
}

// Flashcards on a topic of the mind map, or, with null, on everything ticked again.
function practiseCards(focus) {
  Object.assign(deck, { focus, scope: "", making: false, run: deck.run + 1, cards: [], later: [],
    used: [], at: 0, turned: false, left: null });
  clearPage();
  openPanel("cards", true);
  makeCards();
}

$("card").addEventListener("click", () => {
  deck.turned = !deck.turned;
  if (panelMode === "cards") clearPage();
  drawCards();
});
$("card-next").addEventListener("click", goOn);
$("card-missed").addEventListener("click", () => markCard(false));
$("card-got").addEventListener("click", () => markCard(true));
$("cards-stop").addEventListener("click", () => stopCards("Stopped."));
$("cards-more").addEventListener("click", () => makeCards(true));
$("cards-early").addEventListener("click", showLater);
$("cards-anki").addEventListener("click", saveCards);
window.addEventListener("focus", checkDay);
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkDay(); });
