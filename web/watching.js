// Caption files and zips waiting in the watched folder. One is added only when its Add button is pressed.
let watched = { folder: "", files: [], problem: "" };
let watchShown = "";  // what the list was last drawn from, so a refresh does not disturb it
const watchPicked = new Map();  // the subject chosen on a file's row

function drawWatched() {
  const drawn = JSON.stringify([watched, subjectList.map(({ id, name }) => [id, name]), subjectId]);
  if (drawn === watchShown) return;
  watchShown = drawn;
  const { folder, files, problem } = watched;
  $("watch").hidden = false;
  // Above the sources while files wait to be added, out of their way below them otherwise.
  if (files.length) $("find").before($("watch"));
  else $("note-list").after($("watch"));
  $("watch-where").textContent = !folder ? "Not watching a folder for new captions or zips."
    : files.length ? `New files in ${folder}` : `Watching ${folder} for new caption files and zips.`;
  if (problem) $("watch-where").textContent = `Watching ${folder}. ${problem}`;
  $("watch-files").replaceChildren(...files.map(({ name }) => {
    const row = element("li");
    row.dataset.name = name;
    const select = element("select");
    select.setAttribute("aria-label", `Subject for ${name}`);
    select.append(new Option("No subject", ""), ...subjectList.map((subject) => new Option(subject.name, subject.id)));
    select.value = watchPicked.get(name) ?? subjectId;
    if (select.selectedIndex < 0) select.value = "";  // that subject was deleted
    select.addEventListener("change", () => watchPicked.set(name, select.value));
    const add = element("button", "", "Add");
    const ignore = element("button", "", "Ignore");
    add.type = ignore.type = "button";
    add.addEventListener("click", () => addWatched(name, select.value));
    ignore.addEventListener("click", () => ignoreWatched(name));
    row.append(element("strong", "", name), select, add, ignore);
    return row;
  }));
}

async function showWatched() {
  try {
    watched = await api("/api/watch");
    drawWatched();
  } catch (error) {
    $("watch").hidden = false;
    $("watch-status").textContent = error.message;
  }
}

async function addWatched(name, chosen) {
  if (addingFile) return;
  $("watch").inert = $("file").disabled = true;
  const named = encodeURIComponent(name);
  if (/\.zip$/i.test(name)) {
    const all = await addZip(name, chosen, () => api(`/api/zip?watched=${named}`, { method: "POST" }));
    // All of it is in: do not offer it again. Otherwise it stays, to be tried again.
    if (all) await api(`/api/watch?name=${named}`, { method: "DELETE" }).catch(() => {});
  } else {
    await addDocument(name, chosen, () => api(`/api/watch?name=${named}`, { method: "POST" }));
  }
  await showWatched();
  $("watch").inert = $("file").disabled = false;
}

async function ignoreWatched(name) {
  try {
    watched = await api(`/api/watch?name=${encodeURIComponent(name)}`, { method: "DELETE" });
    $("watch-status").textContent = "";
    drawWatched();
  } catch (error) {
    $("watch-status").textContent = error.message;
  }
}

$("watch-change").addEventListener("click", () => {
  $("watch-form").hidden = !$("watch-form").hidden;
  $("watch-folder").value = watched.folder;
  if (!$("watch-form").hidden) $("watch-folder").focus();
});

$("watch-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    watched = await sendJson("PUT", "/api/watch", { folder: $("watch-folder").value });
    $("watch-form").hidden = true;
    $("watch-status").textContent = "";
    drawWatched();
  } catch (error) {
    $("watch-status").textContent = error.message;
  }
});

// Look again when the student comes back to the page, and now and then while it is shown.
const lookAgain = () => { if (!document.hidden && !addingFile) showWatched(); };
window.addEventListener("focus", lookAgain);
document.addEventListener("visibilitychange", lookAgain);
setInterval(lookAgain, 20000);
