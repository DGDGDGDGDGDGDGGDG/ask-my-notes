// Recording the sound the computer plays: start and stop, what is heard, and saving what was recorded.
let recTimer = null;
let recRunning = false;
let recStopping = false;
let recUnanswered = 0;  // when the app stopped answering, or 0
let recShown = "";  // the warning the tab and the notification were last given
let recNotice = null;
const recTitle = document.title;

// The student is usually watching the lecture in another tab, so a warning also goes in this
// tab's title and, if allowed, in a notification. A silent one: a sound would be recorded.
function recAlert(short, body = "") {
  if (short === recShown) return;
  recShown = short;
  document.title = short ? `\u26A0 ${short} \u00B7 ${recTitle}` : recTitle;
  recNotice?.close();
  recNotice = null;
  if (short && window.Notification?.permission === "granted" && (document.hidden || !document.hasFocus())) {
    try {
      recNotice = new Notification(`${short} \u00B7 ${recTitle}`, { body, silent: true, requireInteraction: true });
    } catch {}  // a browser that only allows them from a service worker
  }
}

const recCall = (action = "", method = "GET", query = {}) =>
  api(`/api/recording${action}?${new URLSearchParams(query)}`, { method });

function recAbout({ seconds, gaps, ended }) {
  const about = [`${clock(seconds)} recorded.`];
  if (ended) about.push(ended);
  if (gaps.length) {
    const where = gaps.map((gap) => `${clock(gap.at)} for ${Math.max(1, Math.round(gap.seconds))} s`);
    about.push(`The sound was lost at ${where.join(", ")}; silence stands in its place, so later times are still right.`);
  }
  return about.join(" ");
}

function recRow(kept) {
  const item = element("li");
  item.append(element("strong", "", `Recording not saved: ${kept.name}`), element("span", "muted", recAbout(kept)));
  const save = element("button", "", "Save");
  save.type = "button";
  save.setAttribute("aria-label", `Save ${kept.name}`);
  save.addEventListener("click", () => recSave(kept));
  const remove = element("button", "danger", "Delete");
  remove.type = "button";
  remove.setAttribute("aria-label", `Delete ${kept.name}`);
  remove.addEventListener("click", () => askDelete("Delete this recording?",
    `The ${clock(kept.seconds)} of sound in ${kept.name} is deleted. There is no other copy.`, async () => {
      recAlert("");
      try {
        showRecording(await recCall("", "DELETE", { id: kept.id }));
      } catch (error) {
        $("note-status").textContent = error.message;
      }
    }));
  item.append(save, remove);
  return item;
}

function showRecording({ running, kept }) {
  const ended = recRunning && !running;
  recRunning = Boolean(running);
  $("recording").hidden = !running;
  $("record").hidden = recRunning;
  $("recordings").replaceChildren(...kept.map(recRow));
  clearTimeout(recTimer);
  if (running) {
    $("record-time").textContent = clock(running.seconds ?? 0);
    // The meter goes by loudness as heard: the bottom is -60 dB.
    $("record-level").value = running.level ? Math.max(0, 1 + Math.log10(running.level) / 3) : 0;
    let warning = "", short = "";
    if (running.lost) {
      short = "No sound captured";
      warning = "No sound can be captured just now. Check the speakers or headphones.";
    } else if (running.quiet >= 30) {
      short = "Only silence";
      warning = "Only silence for 30 seconds or more. Is the lecture playing?";
    }
    recAlert(short, warning);
    const shown = $("record-warning");
    if (shown.textContent !== warning) shown.textContent = warning;  // said once, not twice a second
    shown.hidden = !warning;
    recTimer = setTimeout(showRecordingNow, 500);
  }
  return ended;
}

// If the app has closed or crashed, nothing is being recorded, and the student must hear of it.
function recNoAnswer() {
  const warning = "The app is not answering. If it has closed, the recording has stopped: start "
    + "the app again and save what was recorded.";
  $("record-level").value = 0;
  const shown = $("record-warning");
  if (shown.textContent !== warning) shown.textContent = warning;
  shown.hidden = false;
  recAlert("App not answering", warning);
}

async function showRecordingNow() {
  try {
    const state = await recCall();
    recUnanswered = 0;
    if (showRecording(state) && !recStopping) {
      $("note-status").textContent = "The recording has ended. Save it below.";
      recAlert("Recording ended", state.kept.at(-1)?.ended ?? "Save what was recorded in Ask My Notes.");
    }
  } catch {
    recUnanswered ||= Date.now();
    if (Date.now() - recUnanswered >= 5000) recNoAnswer();  // one missed answer means little
    recTimer = setTimeout(showRecordingNow, 2000);
  }
}

async function recStart() {
  const status = $("note-status");
  status.textContent = "Starting to record";
  recAlert("");
  if (window.Notification?.permission === "default") Notification.requestPermission();
  $("record").disabled = true;
  try {
    showRecording(await recCall("/start", "POST"));
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
  $("record").disabled = false;
}

function recSave(kept) {
  recAlert("");
  const dialog = $("record-save");
  $("record-about").textContent = recAbout(kept);
  $("record-name").value = kept.name;
  const options = [{ id: "", name: "No subject" }, ...subjectList].map(({ id, name }) => {
    const option = element("option", "", name);
    option.value = id;
    return option;
  });
  $("record-subject").replaceChildren(...options);
  $("record-subject").value = subjectId;
  dialog.returnValue = "";
  dialog.onclose = async () => {
    if (!["now", "later"].includes(dialog.returnValue)) return;
    const query = { id: kept.id, name: $("record-name").value };
    if ($("record-subject").value) query.subject = $("record-subject").value;
    if (dialog.returnValue === "now") query.now = "1";
    $("note-status").textContent = "Saving the recording";
    try {
      const saved = await recCall("/save", "POST", query);
      showRecording(saved);
      $("note-status").textContent = saved.note;
      jobNames.push(saved.name);  // so that one already finished is noticed
      showTranscriptions();
    } catch (error) {
      $("note-status").textContent = error.message;
    }
  };
  dialog.showModal();
}

$("record").addEventListener("click", () => {
  let told = false;
  try { told = localStorage.getItem("record-notice") === "read"; } catch {}  // private browsing
  if (told) return recStart();
  const dialog = $("record-notice");
  dialog.returnValue = "";
  dialog.onclose = () => {
    if (dialog.returnValue !== "record") return;
    try { localStorage.setItem("record-notice", "read"); } catch {}
    recStart();
  };
  dialog.showModal();
});

$("record-stop").addEventListener("click", async () => {
  $("record-stop").disabled = true;
  recStopping = true;
  recAlert("");
  try {
    const state = await recCall("/stop", "POST");
    showRecording(state);
    if (state.kept.length) recSave(state.kept.at(-1));  // the newest: the one just stopped
    else $("note-status").textContent = "Nothing was recorded.";
  } catch (error) {
    $("note-status").textContent = error.message;
  }
  recStopping = false;
  $("record-stop").disabled = false;
});
