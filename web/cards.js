// Flashcards: questions and answers that passed the quiz check, made one page at a time and
// shown in the right panel. A page that fails the check gives no card. Cards marked as missed are
// kept and practised more often (practice.js).
const CARD_BATCH = 10;  // cards made before stopping to ask for more

const deck = { cards: [], used: [], at: 0, turned: false, making: false, run: 0,
  scope: "", scopeText: "", left: null, turn: 0, from: 0, pickedWeak: false, marking: false };

let drawnSource = null;  // the card whose source is drawn

// Say what was done and what to do next, below the card.
function cardsStatus(text, running = false) {
  $("cards-status").replaceChildren(running ? workingLine(text) : text);
}

function drawCards() {
  const card = deck.cards[deck.at];
  $("cards-scope").textContent = deck.scope
    ? `Scope: ${deck.scopeText || "all ticked sources"}` : "";
  $("card").hidden = $("card-count").hidden = !card;
  $("card-source").hidden = !card || !deck.turned;
  $("card-next").hidden = deck.cards.length < 2;
  $("card-missed").hidden = $("card-got").hidden = !card || !deck.turned;
  $("card-missed").disabled = $("card-got").disabled = deck.marking;
  $("cards-stop").hidden = !deck.making;
  $("cards-anki").hidden = !deck.cards.length;
  $("cards-more").hidden = deck.making || deck.left === 0;
  $("cards-more").textContent = deck.cards.length ? "Make more cards" : "Make cards";
  if (!card) return $("card-source").replaceChildren();
  $("card").textContent = deck.turned ? card.answer : card.question;
  $("card").setAttribute("aria-label",
    deck.turned ? `Answer: ${card.answer} Turn back` : `Question: ${card.question} Turn over`);
  const missed = card.weak === undefined ? "" : " · one you missed";
  $("card-count").textContent =
    `Card ${deck.at + 1} of ${deck.cards.length}${missed} · click to turn · only checked cards are shown`;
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
}

// "Got it" or "Missed it" on a turned card. Only a miss makes a card weak.
async function markCard(right) {
  const card = deck.cards[deck.at];
  if (!card || deck.marking) return;
  if (right && card.weak === undefined) return goOn();
  deck.marking = true;
  drawCards();
  try {
    const { weak } = await api("/api/card-mark",
      { method: "POST", body: JSON.stringify({ card, right }) });
    if (weak === null) {
      delete card.weak;
      delete card.due;
    } else card.weak = weak;
    deck.marking = false;
    if (deck.cards[deck.at] === card) goOn();
    else drawCards();
    cardsStatus(weak === null ? "Got right twice in a row, so that card takes its normal turn again."
      : right ? "That card will come back once more, a bit later." : "That card will come back soon.");
  } catch (error) {
    deck.marking = false;
    cardsStatus(error.message);
    drawCards();
  }
}

// The cards missed before, for what is chosen now: they open the deck, and need no model.
async function weakCards() {
  const { cards } = await api("/api/weak-cards", { method: "POST", body: JSON.stringify({
    sources: tickedSources(), scope: currentScope(), subject: subjectId || null }) });
  return cards;
}

function stopCards(text) {
  deck.run += 1;  // a reply still on its way is not used
  deck.making = false;
  cardsStatus(text);
  drawCards();
}

// Try one page after another until the batch is made, no page is left or it is stopped.
async function makeCards() {
  if (deck.making) return;
  const run = ++deck.run;
  const scope = quizScope();
  const fresh = deck.scope !== scope;
  if (fresh) Object.assign(deck, { cards: [], used: [], at: 0, turned: false, left: null,
    turn: 0, from: 0, pickedWeak: false });
  Object.assign(deck, { making: true, scope });
  $("cards-notices").replaceChildren();
  let goal = deck.cards.length + CARD_BATCH;
  let tried = 0;
  cardsStatus("Writing a card and checking it against your notes. This can take a minute.", true);
  drawCards();
  try {
    if (fresh) {
      try {
        const missed = await weakCards();
        if (run !== deck.run) return;
        if (scope !== quizScope()) return checkCards();
        deck.cards = missed;
        deck.used = missed.map((card) => [card.source, card.page]);  // no second card for these
        goal += missed.length;
        drawCards();
      } catch (error) {  // new cards can still be made
        $("cards-notices").replaceChildren(element("p", "check", error.message));
      }
    }
    while (deck.cards.length < goal) {
      const mark = textChanges.length;
      const reply = await api("/api/card", { method: "POST", body: JSON.stringify({
        sources: tickedSources(), asked: deck.used, scope: currentScope(), subject: subjectId || null }) });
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
      deck.left = reply.left;
      if (reply.page) {
        deck.used.push(reply.page);
        tried += 1;
      }
      if (reply.card && !deck.cards.some((card) => card.question === reply.card.question))
        deck.cards.push(reply.card);
      if (!reply.left) break;
      cardsStatus(`Making cards: ${tried} ${tried === 1 ? "page" : "pages"} tried, ${reply.left} to go.`, true);
      drawCards();
    }
    const none = deck.left === 0 ? "No card could be checked against this scope." : "";
    stopCards(!deck.cards.length ? none : deck.left === 0 ? "Every page in this scope has been tried." : "");
  } catch (error) {
    if (run === deck.run) stopCards(error.message);
  }
}

// Drop the cards if they may no longer come from what is chosen now.
function checkCards() {
  const gone = deck.cards.some((card) => !inUse(card.source));
  if (!deck.scope || (deck.scope === quizScope() && !gone)) {
    if (!deck.making) deck.left = null;  // a source may have been added: more can be asked for
    return drawCards();
  }
  Object.assign(deck, { cards: [], used: [], at: 0, turned: false, left: null, scope: "" });
  if (panelMode === "cards") clearPage();
  $("cards-notices").replaceChildren();
  stopCards("The sources or filters changed, so the cards were put away.");
}

// A corrected page's card was made from its old text; the page may be tried again.
function forgetCards(source, page) {
  const same = (s, p) => s === source && p === page;
  if (!deck.used.some(([s, p]) => same(s, p))) return;
  deck.used = deck.used.filter(([s, p]) => !same(s, p));
  const kept = deck.cards.filter((card) => !same(card.source, card.page));
  const lost = kept.length < deck.cards.length;
  deck.cards = kept;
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
  else drawCards();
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
$("cards-more").addEventListener("click", makeCards);
$("cards-anki").addEventListener("click", saveCards);
