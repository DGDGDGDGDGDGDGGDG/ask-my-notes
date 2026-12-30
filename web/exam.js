// One file of all the ticked sources, to take into an open-book exam. Made without any model.
async function makeExamFile(kind) {
  const status = $("exam-status");
  const buttons = [$("exam-pdf"), $("exam-html")];
  for (const button of buttons) button.disabled = true;
  $("exam-download").hidden = true;
  $("exam-warnings").replaceChildren();
  status.textContent = "Making the file. Large sets of notes can take a minute…";
  try {
    const made = await api("/api/exam-file", {
      method: "POST", body: JSON.stringify({ sources: tickedSources(), kind, notes: $("exam-ai").checked }),
    });
    status.textContent = `Made ${made.name}, ${made.pages} pages. Open it and try a search before the exam.`
      + (made.warnings.length ? " Read what is missing or changed:" : "");
    $("exam-warnings").replaceChildren(...made.warnings.map((warning) => element("li", "", warning)));
    const link = $("exam-download");
    link.href = `/api/exam-file?kind=${kind}`;
    link.textContent = `Download ${made.name}`;
    link.hidden = false;
  } catch (error) {
    status.textContent = error.message;
  }
  for (const button of buttons) button.disabled = false;
}

let examStopped = false;

function showExamNotes(reply) {
  const parts = reply.parts - reply.left;
  const copied = reply.notes.filter((note) => note.quoted).length;
  $("exam-ai-status").textContent = `${reply.notes.length} ${reply.notes.length === 1 ? "note" : "notes"} from ${parts} of ${reply.parts} ${reply.parts === 1 ? "part" : "parts"}. `
    + (copied ? `${copied} of them copied from pages where written notes were missing or left much out. ` : "")
    + (reply.left_out ? `${reply.left_out} were dropped because the pages did not back them. ` : "")
    + (reply.old ? `${reply.old} ${reply.old === 1 ? "part was" : "parts were"} written under an older check: `
      + `Write notes does ${reply.old === 1 ? "it" : "them"} again. ` : "")
    + reply.uncovered.map((entry) => `No note for ${entry.source}, pages ${entry.pages}.`).join(" ")
    + (reply.warnings ?? []).map((warning) => ` ${warning}`).join("");
  $("exam-ai-list").replaceChildren(...reply.notes.map((note) => {
    const mark = note.quoted ? "Copied from the page: " : "";
    const item = element("li", "", `${mark}${note.text} (${note.source}, page ${note.page}) `);
    const remove = element("button", "", "Remove");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      try {
        await api(`/api/exam-notes?id=${encodeURIComponent(note.id)}`, { method: "DELETE" });
        item.remove();
      } catch (error) {
        $("exam-ai-status").textContent = error.message;
      }
    });
    item.append(remove);
    return item;
  }));
}

async function examNotes(write) {
  const body = JSON.stringify({ sources: tickedSources(), write });
  return api("/api/exam-notes", { method: "POST", body });
}

async function writeExamNotes() {
  examStopped = false;
  $("exam-write").disabled = true;
  $("exam-stop").hidden = false;
  try {
    let reply = await examNotes(false);
    while (reply.left && !examStopped) {
      $("exam-ai-status").textContent = `Writing part ${reply.parts - reply.left + 1} of ${reply.parts}…`;
      reply = await examNotes(true);
      showExamNotes(reply);
    }
    showExamNotes(reply);
  } catch (error) {
    $("exam-ai-status").textContent = error.message;
  }
  $("exam-write").disabled = false;
  $("exam-stop").hidden = true;
}

$("exam-ai").addEventListener("change", async () => {
  $("exam-ai-box").hidden = !$("exam-ai").checked;
  if (!$("exam-ai").checked) return;
  try {
    showExamNotes(await examNotes(false));
  } catch (error) {
    $("exam-ai-status").textContent = error.message;
  }
});
$("exam-write").addEventListener("click", writeExamNotes);
$("exam-stop").addEventListener("click", () => { examStopped = true; });
$("exam-pdf").addEventListener("click", () => makeExamFile("pdf"));
$("exam-html").addEventListener("click", () => makeExamFile("html"));
