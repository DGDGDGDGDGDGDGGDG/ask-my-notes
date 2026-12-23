// Adding a lecture from a link: asking for it, and how far the download is.
let linkTimer = null;

function showDownload({ state, percent, error, note, name }) {
  clearTimeout(linkTimer);
  if (state === "done") {
    $("note-status").textContent = note;
    jobNames.push(name);  // so that one already finished is noticed
    showTranscriptions();
    api("/api/link", { method: "DELETE" }).catch(() => {});
  }
  const shown = state === "running" || state === "failed";
  $("download").hidden = !shown;
  $("link-add").disabled = state === "running";
  if (!shown) return;
  const far = percent === null ? "Contacting the site" : `Downloading the lecture: ${Math.floor(percent)}%`;
  $("download-text").textContent = state === "failed" ? error : far;
  $("download-bar").hidden = state === "failed";
  if (percent === null) $("download-bar").removeAttribute("value");
  else $("download-bar").value = percent;
  $("download-end").textContent = state === "failed" ? "Dismiss" : "Stop";
  if (state === "running") linkTimer = setTimeout(askDownload, 1000);
}

async function askDownload() {
  try {
    showDownload(await api("/api/link"));
  } catch {
    linkTimer = setTimeout(askDownload, 5000);
  }
}

$("link-add").addEventListener("click", () => {
  $("link-dialog").returnValue = "";
  $("link-dialog").showModal();
});

$("link-dialog").addEventListener("close", async () => {
  if ($("link-dialog").returnValue !== "download") return;
  const body = JSON.stringify({ link: $("link-url").value, browser: $("link-browser").value,
    subject: currentSubject() ? subjectId : null });
  $("link-add").disabled = true;
  $("note-status").textContent = "Checking the downloader and the transcriber";
  try {
    const started = await api("/api/link", { method: "POST", body });
    $("link-url").value = "";
    $("note-status").textContent = "";
    showDownload(started);
  } catch (error) {
    $("note-status").textContent = error.message;
    $("link-add").disabled = false;
  }
});

$("download-end").addEventListener("click", async () => {
  try {
    showDownload(await api("/api/link", { method: "DELETE" }));
    showTranscriptions();  // it may have finished just as Stop was pressed
  } catch (error) {
    $("note-status").textContent = error.message;
  }
});
