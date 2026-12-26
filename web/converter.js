// The Converter dialog: the file converter's settings and tools; see converter.py.
const converterDialog = $("converter");
let converterTimer = null;

function showConverter(state) {
  const found = !state.problem;
  $("converter-state").textContent = found ? `Converter folder: ${state.folder}` : state.problem;
  $("converter-gpu").checked = state.gpu;
  for (const id of ["converter-gpu", "converter-files", "converter-folder", "converter-watch"]) {
    $(id).disabled = !found;
  }
  $("converter-watch").textContent = state.watching ? "Stop watching" : "Start watching";
  $("converter-watch").dataset.watching = String(state.watching);
  $("converter-folder").readOnly = state.watching;
  if (document.activeElement !== $("converter-folder")) $("converter-folder").value = state.watch_folder;
  $("converter-old-gpu").hidden = !state.watch_old_gpu;
  $("converter-paused").hidden = !state.watch_paused;
  if (state.watch_stopped) {
    $("converter-error").textContent = "The watcher stopped on its own." +
      (state.watch_said ? ` It last said: ${state.watch_said} (more in data/converter-watch.log)` : "");
  }
}

async function askConverter(path = "", options) {
  try {
    showConverter(await api(`/api/converter${path}`, options));
  } catch (error) {
    $("converter-error").textContent = error.message;
  }
}

async function showGraphicsCard() {
  $("converter-card").textContent = "Looking for a graphics card…";
  try {
    const found = await api("/api/converter/card");
    $("converter-card").textContent = found.card
      ? `Graphics card: ${found.card}`
      : `The graphics card cannot be used: ${found.problem} The processor is used instead.`;
  } catch (error) {
    $("converter-card").textContent = error.message;
  }
}

$("converter-button").addEventListener("click", async () => {
  $("converter-error").textContent = "";
  converterDialog.showModal();
  await askConverter();
  if (!$("converter-gpu").disabled) showGraphicsCard();
  else $("converter-card").textContent = "";
  clearInterval(converterTimer);
  converterTimer = setInterval(() => askConverter(), 5000);
});

converterDialog.addEventListener("close", () => clearInterval(converterTimer));
$("converter-close").addEventListener("click", () => converterDialog.close());

$("converter-gpu").addEventListener("change", () => {
  $("converter-error").textContent = "";
  askConverter("/gpu", { method: "PUT", body: JSON.stringify({ on: $("converter-gpu").checked }) });
});

$("converter-watch").addEventListener("click", () => {
  $("converter-error").textContent = "";
  if ($("converter-watch").dataset.watching === "true") askConverter("/watch", { method: "DELETE" });
  else askConverter("/watch", { method: "PUT", body: JSON.stringify({ folder: $("converter-folder").value }) });
});

$("converter-files").addEventListener("change", async () => {
  const input = $("converter-files");
  const files = [...input.files];
  input.value = "";
  for (const file of files) {
    const row = element("li");
    const line = workingLine(`Converting ${file.name}`);
    row.append(line);
    $("converter-results").prepend(row);
    try {
      const made = await api(`/api/converter/convert?name=${encodeURIComponent(file.name)}`,
        { method: "POST", body: file });
      const link = element("a", "", made.name);
      link.href = `/api/converter/file?id=${made.id}`;
      link.download = made.name;
      row.replaceChildren(link, element("p", "muted",
        `${made.note}${made.used_card ? " Read with the graphics card." : ""}` +
        `${made.card_failed ? " The graphics card failed, so the processor took over." : ""}` +
        ` Also kept in ${made.folder}`));
    } catch (error) {
      row.replaceChildren(element("p", "check", `${file.name}: ${error.message}`));
    }
  }
});
