// Study guide: lines that passed the answer check, under headings taken from the files, made one
// part of the notes at a time and shown in the right panel.
const guide = { parts: [], making: false, run: 0, scope: "", scopeText: "", left: null };

function guideStatus(text, running = false) {
  $("guide-status").replaceChildren(running ? workingLine(text) : text);
}


function guideLine(line, number) {
  const item = element("p", "guide-line", line.text);
  const cite = citation(number, line, "guide");
  // The page is shown below the guide, so bring it into view.
  cite.addEventListener("click", () => $("page-view").scrollIntoView({ block: "start" }));
  // A line of a transcript is never called Supported: the check cannot tell a misheard word.
  const heard = isTranscript(line.source);
  item.append(" ", element("span", heard ? "guide-label heard-label" : "guide-label",
    heard ? "! Check the recording" : line.quoted ? "Copied from the page" : "✓ Supported"), cite);
  if (line.corrected) item.append(correctedNote(correctionText(line.corrected, line.source)));
  if (line.quoted && line.needs_check) item.append(heardNote("This page is not checked yet: check it."));
  if (heard) item.append(heardNote(line.unsure ? HEARD.unsure : `Machine transcript, ${placeText(line)}.`));
  return item;
}

function drawGuide() {
  const focused = document.activeElement;
  const parts = [...guide.parts].sort((a, b) => a.order - b.order);
  const several = new Set(parts.map((part) => part.source)).size > 1;
  const body = [];
  let under;
  let number = 0;
  let written = 0;
  const close = () => {
    if (under !== undefined && !written) body.push(element("p", "muted", "No checked line for this part."));
  };
  for (const part of parts) {
    const heading = JSON.stringify([part.source, part.heading]);
    if (heading !== under) {
      close();
      under = heading;
      written = 0;
      const title = element("h3", "", part.heading ?? shortName(part.source));
      title.title = part.source;
      if (several && part.heading) title.append(element("span", "muted", ` · ${shortName(part.source)}`));
      if (isTranscript(part.source)) title.append(element("span", "muted", " · machine transcript"));
      body.push(title);
    }
    const place = (line) => {
      number += 1;
      line.node ??= guideLine(line, number);
      line.node.querySelector(".cite").textContent = String(number);
      return line.node;
    };
    for (const line of part.lines) {
      written += 1;
      body.push(place(line));
    }
    // Pages with no line of their own, so that what they define is not missing. Folded away.
    if (part.copied?.length) {
      part.folded ??= element("details", "guide-copied");
      const pages = part.copied.length;
      part.folded.replaceChildren(element("summary", "",
        `${pages} ${pages === 1 ? "page" : "pages"} the guide missed or cut: read ${pages === 1 ? "it" : "them"} as written`),
      ...part.copied.map(place));
      body.push(part.folded);
    }
  }
  close();
  $("guide-body").replaceChildren(...body);
  if (focused.isConnected) focused.focus({ preventScroll: true });
  $("guide-scope").textContent = guide.scope
    ? `Scope: ${guide.scopeText || "all ticked sources"}` : "";
  const dropped = parts.reduce((sum, part) => sum + part.left_out, 0);
  $("guide-left-out").textContent = parts.length
    ? `${dropped} ${dropped === 1 ? "line was" : "lines were"} left out by the check. Every line shown `
      + "was checked like an answer, but “Supported” does not mean proven. If a line looks wrong, trust the page."
      + (parts.some((part) => isTranscript(part.source))
        ? " Captions and transcripts mishear words, and their lines were only compared with them, "
          + "not with what was said." : "") : "";
  $("guide-stop").hidden = !guide.making;
  $("guide-more").hidden = guide.making || guide.left === 0;
  $("guide-more").textContent = parts.length ? "Make the rest" : "Make study guide";
}

function stopGuide(text) {
  guide.run += 1;  // a reply still on its way is not used
  guide.making = false;
  guideStatus(text);
  drawGuide();
}

// One part after another until none is left or it is stopped.
async function makeGuide() {
  if (guide.making) return;
  const run = ++guide.run;
  const scope = quizScope();
  if (guide.scope !== scope) Object.assign(guide, { parts: [], left: null });
  Object.assign(guide, { making: true, scope });
  $("guide-notices").replaceChildren();
  guideStatus("Writing the guide and checking it against your notes. This can take some minutes.", true);
  drawGuide();
  try {
    while (true) {
      const mark = textChanges.length;
      const reply = await api("/api/guide", { method: "POST", body: JSON.stringify({
        sources: tickedSources(), done: guide.parts.map((part) => part.key),
        scope: currentScope(), subject: subjectId || null }) });
      if (run !== guide.run) return;
      if (scope !== quizScope()) return checkGuide();
      guide.scopeText = reply.scope_text ?? "";
      $("guide-notices").replaceChildren(...notices(reply));
      if (reply.scope_empty) {
        guide.left = 0;
        return stopGuide("Nothing in that scope.");
      }
      const part = reply.part;
      // A page was corrected, or its file left the subject, while this was being written.
      if (part && (part.pages.some((page) => changedSince(mark, part.source, page)) || !inUse(part.source)))
        continue;
      guide.left = reply.left;
      // A correction may have moved where parts begin: keep only those there are now.
      guide.parts = guide.parts.filter((held) => reply.keys.includes(held.key));
      if (part) guide.parts.push(part);
      for (const held of guide.parts) held.order = reply.keys.indexOf(held.key);
      if (!reply.left) break;
      guideStatus(`Making the guide: ${reply.parts - reply.left} of ${reply.parts} ${reply.parts === 1 ? "part" : "parts"} done.`, true);
      drawGuide();
    }
    stopGuide(guide.parts.some((part) => part.lines.length) ? "The guide is complete."
      : "No line could be checked against this scope.");
  } catch (error) {
    if (run === guide.run) stopGuide(error.message);
  }
}

// Put the guide away if it may no longer come from what is chosen now.
function checkGuide() {
  const gone = guide.parts.some((part) => !inUse(part.source));
  if (!guide.scope || (guide.scope === quizScope() && !gone)) {
    if (!guide.making) guide.left = null;  // a source may have been added: more can be asked for
    return drawGuide();
  }
  Object.assign(guide, { parts: [], left: null, scope: "" });
  if (panelMode === "guide") clearPage();
  $("guide-notices").replaceChildren();
  stopGuide("The sources or filters changed, so the guide was put away.");
}

// Lines written from a page whose text changed are put away; that part can be made again.
function forgetGuide(source, page) {
  const kept = guide.parts.filter((part) => part.source !== source || !part.pages.includes(page));
  if (kept.length === guide.parts.length) return;
  guide.parts = kept;
  guide.left = null;
  guideStatus("That page's text changed, so the lines written from it were put away.");
  drawGuide();
}

// Chosen in the Studio menu: come back to the guide, or start making it if there is none.
function openGuide() {
  clearPage();
  openPanel("guide", true);
  checkGuide();
  if (!guide.scope) makeGuide();
}

$("guide-stop").addEventListener("click", () => stopGuide("Stopped."));
$("guide-more").addEventListener("click", makeGuide);
