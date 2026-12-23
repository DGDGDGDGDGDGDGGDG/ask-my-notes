// Find in notes: the words last searched for, and a number to drop replies that arrive late.
let findWords = "";
let findRun = 0;

const findRequest = (offset) => api("/api/find", {
  method: "POST",
  body: JSON.stringify({ query: findWords, scope: currentScope(), offset, subject: subjectId || null }),
});

function highlighted(snippet, matches) {
  const holder = element("span", "snippet");
  const chars = Array.from(snippet);  // the offsets count characters, not UTF-16 units
  let at = 0;
  for (const [start, end] of matches) {
    holder.append(chars.slice(at, start).join(""), element("mark", "", chars.slice(start, end).join("")));
    at = end;
  }
  holder.append(chars.slice(at).join(""));
  return holder;
}

const KIND_NAMES = { text: "text", table: "table", picture: "picture text", notes: "speaker notes",
  transcript: "transcript" };

function hitItem(hit) {
  const heard = isTranscript(hit.source);
  const details = [hit.source, placeText(hit), ...(heard ? ["Machine transcript"] : [])];
  if (hit.title) details.push(hit.title);
  if (hit.section_name) details.push(`section: ${hit.section_name}`);
  if (hit.lines) details.push(hit.lines[0] === hit.lines[1] ? `line ${hit.lines[0]}` : `lines ${hit.lines[0]}–${hit.lines[1]}`);
  if (hit.kind && !heard) details.push(KIND_NAMES[hit.kind]);
  const button = element("button", "hit");
  button.type = "button";
  button.setAttribute("aria-pressed", "false");
  button.append(element("span", "muted", details.join(" · ")), highlighted(hit.snippet, hit.matches));
  if (hit.corrected) button.append(element("span", "corrected", "✎ Corrected by you."));
  if (hit.needs_check) button.append(element("span", "check", "Hard-to-read page: check the original."));
  button.addEventListener("click", () => {
    markPressed(button);
    openPanel("page", true);
    openPage(hit.source, hit.page);
  });
  const item = element("li");
  item.append(button);
  return item;
}

function closeFind() {
  findWords = "";
  findRun += 1;
  $("found").hidden = true;
  $("log").hidden = false;
}

async function runFind() {
  const run = ++findRun;
  $("log").hidden = true;
  $("found").hidden = false;
  $("found-total").textContent = "Searching…";
  for (const id of ["found-warnings", "found-exact", "found-endings"]) $(id).replaceChildren();
  for (const id of ["more-exact", "more-endings", "found-other"]) $(id).hidden = true;
  $("found-other").open = false;
  let reply;
  try {
    reply = await findRequest(0);
  } catch (error) {
    if (run === findRun) $("found-total").textContent = error.message;
    return;
  }
  if (run !== findRun) return;
  const { exact_total: exact, endings_total: other } = reply;
  $("found-total").textContent = reply.scope_empty ? "Nothing in that scope."
    : exact ? `${exact} ${exact === 1 ? "match" : "matches"} for ${findWords}`
    : other ? `No exact match for ${findWords} in the notes searched.`
    : `No match found in the notes searched for ${findWords}`;
  $("found-warnings").replaceChildren(
    ...(reply.scope_text ? [element("p", "muted", `Searched in: ${reply.scope_text}`)] : []),
    ...reply.warnings.map((text) => element("p", "check", text)));
  $("found-other").hidden = !other;
  $("other-total").textContent = `Other word endings (${other})`;
  fillList("exact", reply, 0);
  fillList("endings", reply, 0);
}

// Add one reply's results to a list, and offer the next ones if there are more.
function fillList(list, reply, offset) {
  $(`found-${list}`).append(...reply[list].map(hitItem));
  const shown = offset + reply[list].length;
  const more = $(`more-${list}`);
  more.hidden = shown >= reply[`${list}_total`];
  more.onclick = async () => {
    const run = findRun;
    more.disabled = true;
    try {
      const next = await findRequest(shown);
      if (run === findRun) fillList(list, next, shown);
    } catch (error) {
      if (run === findRun) $("found-total").textContent = error.message;
    }
    more.disabled = false;
  };
}

function refreshFind() {
  if (findWords) runFind();
}

$("find").addEventListener("submit", (event) => {
  event.preventDefault();
  const words = $("find-words").value.trim();
  if (!/[\p{L}\p{N}]/u.test(words)) return closeFind();  // nothing to search for
  findWords = words;
  runFind();
  if (narrow()) $("chat").scrollIntoView();
});

$("found-close").addEventListener("click", closeFind);
// Clearing the box, by hand or with its cross, puts the questions back.
$("find-words").addEventListener("input", () => { if (!$("find-words").value) closeFind(); });
