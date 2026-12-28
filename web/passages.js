// The passages searched for an answer, in the order search ranked them. The student can read
// each, have an answer written from one, and report one as the right passage.
const ordinal = (number) => `${number}${["st", "nd", "rd"][number - 1] ?? "th"}`;

function rankedPassages(holder, reply, question, report) {
  const box = element("details", "ranked");
  box.append(element("summary", "", `Not what you expected? See the passages found, best first`));
  const list = element("ol");
  // One passage is marked as cited, though its page may have given several.
  const lines = (reply.quote ?? "").split("\n");
  const citedAt = reply.picked ? (reply.page ? reply.picked - 1 : -1) : reply.passages.findIndex((passage) =>
    passage.page === reply.page && passage.source === reply.source
      && lines.every((line) => passage.text.includes(line)));
  reply.passages.forEach((passage, index) => {
    const rank = index + 1;
    const item = element("li");
    const cited = index === citedAt;
    const head = element("p", "report-question",
      `${ordinal(rank)} · ${citeLabel(passage)}${cited ? " · cited above" : ""}`);
    head.title = passage.source;
    const text = element("blockquote", "ranked-text", passage.text);
    text.tabIndex = 0;  // a long passage scrolls, also from the keyboard
    const open = textButton("Open page", () => showPage({ ...passage, quote: passage.text }, open, "page", true));
    if (isTranscript(passage.source)) open.textContent = "Open transcript";
    const answer = textButton("Answer from this passage", () => answerFrom(holder, reply, question, index, answer));
    answer.className = "from-passage";
    const row = element("div", "ranked-actions");
    const right = reportWrong({ ...report, better: { source: passage.source, page: passage.page,
      start: passage.start, text: passage.text, rank } }, "Report this as the right passage");
    row.append(open, answer, right);
    item.append(head, text, row);
    list.append(item);
  });
  box.append(list);
  return box;
}

// A new answer, written from one passage and checked like any other, shown under the first.
async function answerFrom(holder, reply, question, index, button) {
  if ($("send").disabled) return;  // one question at a time
  const asked = reply.read_as || question;
  const picked = element("div", "answer");
  const turn = `${Date.now()}-${Math.random()}`;
  picked.append(workingLine("Answering from that passage.", turn));
  const heading = element("p", "question", `${asked} (from the ${ordinal(index + 1)} passage)`);
  holder.after(heading, picked);
  picked.scrollIntoView({ block: "nearest" });
  $("send").disabled = button.disabled = true;
  try {
    const next = await api("/api/ask-passage", { method: "POST", body: JSON.stringify({
      question: asked, asked: question, pick: index, scope: reply.scope ?? null, turn,
      passages: reply.passages.map(({ source, page, text }) => ({ source, page, text })) }) });
    showReply(picked, next, question);
    if (panelMode === "saved") showSaved();
  } catch (error) {
    showFailure(picked, error);
  }
  $("send").disabled = button.disabled = false;
  picked.scrollIntoView({ block: "nearest" });
}
