api("/api/notes").then((notes) => {
  noteList = notes;
  return loadSubjects();
}).catch((error) => ($("note-status").textContent = error.message));
showTranscriptions();
showHistory().catch((error) => ($("note-status").textContent = error.message));
showWatched();
showRecordingNow();  // one may be running, or waiting to be saved
askDownload();  // a download may be running, or have ended since the page was left

// In the app's own window: hold a request open, so that the app knows when the window closes.
if (new URLSearchParams(location.search).has("window")) {
  const held = new EventSource("/api/window");
  held.addEventListener("quit", () => {  // exam mode asked the app to close
    held.close();
    window.close();
    document.body.textContent = "Ask My Notes has closed. You can close this window.";
  });
}
