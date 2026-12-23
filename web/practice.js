// Which flashcard comes next. A missed card comes back after two other cards, and after seven
// once it has been got right; got right twice in a row, it takes its turn like any other. The
// server counts the right answers and keeps the missed cards (practice.py).
const WEAK_GAP = [3, 8];  // turns until a weak card is due again, by right answers in a row

// deck: { cards, at, turn, from, pickedWeak }. A weak card has weak (0 or 1) and due.
// Leaves the card on show and returns the index of the one to show.
function nextCard(deck) {
  const { cards, at } = deck;
  deck.turn += 1;
  const left = cards[at];
  if (left?.weak !== undefined) left.due = deck.turn - 1 + WEAK_GAP[left.weak];
  const others = cards.map((card, i) => i).filter((i) => i !== at);
  if (!others.length) return at;
  const waiting = others.filter((i) => cards[i].weak !== undefined)
    .sort((a, b) => (cards[a].due ?? 0) - (cards[b].due ?? 0));
  const due = waiting.filter((i) => (cards[i].due ?? 0) <= deck.turn);
  // The rest take their turns in order, going on from the last of them shown.
  const turns = cards.map((card, i) => (deck.from + 1 + i) % cards.length)
    .filter((i) => i !== at && cards[i].weak === undefined);
  // Never two due cards running while others wait, so that many misses don't hide the rest.
  deck.pickedWeak = due.length > 0 && !(deck.pickedWeak && turns.length);
  if (deck.pickedWeak) return due[0];
  if (!turns.length) return waiting[0];
  deck.from = turns[0];
  return turns[0];
}

if (typeof module === "object") module.exports = { nextCard };
