// Flashcards as a text file that Anki imports (File > Import): one card a line, the question in
// front, and on the back the answer with where it came from. Each card carries an ID of the app's
// own, made of its file, page and question: importing again updates that card instead of adding it
// twice, and a card of your own with the same question is left alone.
function ankiText(cards) {
  const html = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/\r\n?|\n/g, "<br>").replace(/\t/g, " ");
  // Every field is quoted, so that a quote mark or a "#" at the start is read as text.
  const field = (text) => `"${text.replace(/"/g, '""')}"`;
  const rows = cards.map(({ question, answer, source, page, place, quote, notes }) => [
    `ask-my-notes ${JSON.stringify([source, page, question])}`,
    html(question),
    [html(answer), `<small>${html(`${source}, ${place}`)}</small>`,
      `<blockquote>${html(quote)}</blockquote>`,
      ...notes.map((note) => `<small>${html(note)}</small>`)].join("<br>"),
    source.replace(/\s+/g, "_"),  // a tag cannot hold a space
  ].map(field).join("\t"));
  return ["#separator:tab", "#html:true", "#notetype:Basic", "#deck:Ask My Notes",
    "#guid column:1", "#tags column:4", ...rows].join("\n") + "\n";
}

if (typeof module === "object") module.exports = { ankiText };
