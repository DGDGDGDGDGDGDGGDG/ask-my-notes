// Exam mode: remove the language models before an exam, and put them back. See exam_mode.py.
const examDialog = $("exam-mode");
let examTimer = null;
let examShown = null;
let examOpening = false;  // opened, and not yet shown what removing would delete or what is left
let examLost = false;  // the last status request failed

function showExamMode(state) {
  examShown = state;
  const busy = state.phase === "working";
  const asking = state.phase === "ask";
  const done = state.phase === "done";
  $("exam-mode-button").hidden = !state.available;
  const unfinished = state.missing.length > 0;  // recorded before removing, not back yet
  const loading = !busy && Boolean(state.loading);  // the server refuses REMOVE and INSTALL
  // Only the full check can say what is left; `installed` is just about the app's own two models.
  $("exam-mode-state").textContent = busy
    ? state.looking ? "Looking at what is on this computer. This can take a minute."
      : state.action === "remove" ? "Removing. This can no longer be cancelled. Keep this app open."
        : "Putting the models back. Keep this app open."
    : loading ? "The models are still loading. Removing and putting back are off until they have. " +
      "Nothing is removed."
    : unfinished ? `Not put back yet: ${state.missing.join(", ")}`
    : state.installed ? "The language models are installed."
    : state.clear === true ? "The check found no Ollama or model files where it looked. See below for what it did not check."
    : state.clear === false ? "Not everything is removed. See the list below."
    : "Not all of the models the app needs are here.";
  const output = $("exam-mode-output");
  output.hidden = !state.text;
  if (output.textContent !== state.text) {
    output.textContent = state.text;
    if (busy || done) output.scrollTop = output.scrollHeight;
  }
  // What the typed word does: confirm the list that is shown, or start putting back.
  const word = loading ? "" : asking ? "REMOVE" : !busy && (!state.installed || unfinished) ? "INSTALL" : "";
  $("exam-mode-form").hidden = !word;
  $("exam-mode-label").textContent = word === "INSTALL" ? "Type INSTALL to put the models back"
    : `Type ${word} to go ahead. Closing before you press Remove removes nothing; after that it cannot be cancelled.`;
  $("exam-mode-form").dataset.word = word;
  $("exam-mode-go").textContent = word === "INSTALL" ? "Put models back" : "Remove";
  $("exam-mode-list").hidden = !asking;
  $("exam-mode-leftover").hidden = busy || asking || (state.installed && !unfinished);
}

async function examRequest(body) {
  const state = await api("/api/exam-mode", body && { method: "POST", body: JSON.stringify(body) });
  showExamMode(state);
  clearTimeout(examTimer);
  if (state.phase === "working" || (state.loading && examDialog.open)) examPoll();
  if (examOpening) {
    examOpening = false;
    // With the models there, show what removing deletes. Without them, show what is left.
    if (state.phase !== "working" && state.phase !== "ask" && !state.missing.length) {
      examAct({ action: state.installed ? "remove" : "check" });
    }
  }
  return state;
}

// Ask how it is going, and keep asking after a request that fails.
function examPoll() {
  clearTimeout(examTimer);
  examTimer = setTimeout(async () => {
    try {
      await examRequest();
      if (examLost) $("exam-mode-error").textContent = "";
      examLost = false;
    } catch (error) {
      examLost = true;
      $("exam-mode-error").textContent = error.message;
      if (examDialog.open || (examShown && examShown.phase === "working")) examPoll();
    }
  }, 1000);
}

function examAct(body) {
  $("exam-mode-error").textContent = "";
  examLost = false;
  return examRequest(body).catch((error) => {
    $("exam-mode-error").textContent = error.message;
    // The request may have arrived even so: look again.
    if (examDialog.open) examPoll();
  });
}

$("exam-mode-button").addEventListener("click", () => {
  $("exam-mode-input").value = "";
  examDialog.showModal();
  examOpening = true;
  examAct();
});

$("exam-mode-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const word = $("exam-mode-form").dataset.word;
  if ($("exam-mode-input").value.trim().toUpperCase() !== word) {
    $("exam-mode-error").textContent = `Type ${word} first.`;
    return;
  }
  $("exam-mode-input").value = "";
  examAct({ action: word === "INSTALL" ? "reinstall" : "confirm", run: examShown.run });
  examPoll();  // REMOVE is answered only once Ollama lets the models go: show that it has started
});

$("exam-mode-list").addEventListener("click", () => examAct({ action: "list" }));
$("exam-mode-leftover").addEventListener("click", () => examAct({ action: "remove" }));
$("exam-mode-close").addEventListener("click", () => examDialog.close());

// Closing the dialog while it waits for REMOVE is a no.
examDialog.addEventListener("close", () => {
  examOpening = false;
  if (examShown && examShown.phase === "ask") examAct({ action: "cancel" });
});

examRequest().catch(() => {});
