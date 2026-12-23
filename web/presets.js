// The preset drop-down, at the top of Sources whether it is open or collapsed.

// The filters as set now. An empty "to" stays empty, so that it reaches the end of later files.
function presetScope() {
  const scope = currentScope();
  if (scope.pages && wholeNumber("page-to") === null) scope.pages.to = null;
  return scope;
}

const stateNow = () => ({
  files: tickedSources(),
  pages: { from: wholeNumber("page-from"), to: wholeNumber("page-to") },
  sections: [...chosenSections],
  kinds: chosenKinds(),
  known: [...knownSections],
});

let chosenPreset = null;  // the last one picked, which wins if two presets are alike
let unselected = null;  // the state in which the shown preset was clicked off

// The preset whose filters are the ones set, if any.
function shownPreset() {
  const now = stateNow();
  if (unselected !== JSON.stringify(now)) unselected = null;
  if (unselected) return null;
  const matching = (currentSubject()?.presets ?? []).filter((preset) => presetMatches(preset.use, now));
  return matching.find((preset) => preset.id === chosenPreset) ?? matching[0] ?? null;
}

function showPresetChoice() {
  const subject = currentSubject();
  const shown = shownPreset();
  const button = $("preset-button");
  button.textContent = shown ? shown.name : !subject ? "Presets: pick a subject"
    : subject.presets.length ? "Presets" : "No presets yet";
  button.setAttribute("aria-label", shown ? `Source preset: ${shown.name}` : button.textContent);
  button.disabled = !subject?.presets.length;
  for (const apply of document.querySelectorAll("#preset-menu .apply")) {
    apply.setAttribute("aria-pressed", String(apply.value === shown?.id));
  }
}

function openPresets(open) {
  $("preset-menu").hidden = !open;
  $("preset-button").setAttribute("aria-expanded", String(open));
}

function applyPreset(preset) {
  const { files, pages, sections, kinds } = preset.use;
  unchecked.clear();
  for (const { name } of visibleNotes()) if (!files.includes(name)) unchecked.add(name);
  chosenSections.clear();
  for (const { file, id } of sections) chosenSections.add(JSON.stringify([file, id]));
  $("page-from").value = pages?.from ?? "";
  $("page-to").value = pages?.to ?? "";
  for (const box of document.querySelectorAll("#kinds input")) box.checked = kinds.includes(box.value);
  showNotes(noteList);
}

// Picking a preset applies it. Picking the one shown unselects it and changes nothing else.
function pickPreset(preset) {
  if (shownPreset()?.id === preset.id) {
    unselected = JSON.stringify(stateNow());
    chosenPreset = null;
  } else {
    unselected = null;
    chosenPreset = preset.id;
    applyPreset(preset);
  }
  openPresets(false);
  showPresetChoice();
  $("preset-button").focus();
}

function presetRow(subject, preset) {
  const url = `/api/subjects/${subject.id}/presets/${preset.id}`;
  const apply = element("button", "apply", preset.name);
  apply.type = "button";
  apply.value = preset.id;
  apply.disabled = !preset.use;
  apply.addEventListener("click", () => pickPreset(preset));
  const rename = element("button", "", "Rename");
  rename.type = "button";
  rename.addEventListener("click", async () => {
    openPresets(false);
    const answer = await askName("Rename preset", { name: preset.name });
    if (answer) change("PATCH", url, { name: answer.name });
  });
  const replace = element("button", "", "Change filters");
  replace.type = "button";
  replace.addEventListener("click", async () => {
    openPresets(false);
    const answer = await askName("Change preset", { name: preset.name, mode: preset.mode,
      note: "Saving replaces its filters with the ones set now." });
    if (answer) change("PUT", url, { ...answer, scope: presetScope() });
  });
  const remove = iconButton("trash", `Delete ${preset.name}`, "danger");
  remove.addEventListener("click", () => {
    openPresets(false);
    confirmDelete("Delete this preset?", `${preset.name} is deleted. No notes are deleted.`, url);
  });
  const item = element("li");
  const copies = copyButtons(`subject=${subject.id}&preset=${preset.id}`, () => openPresets(false));
  for (const button of copies) button.disabled = !preset.use;
  item.append(apply, rowMenu(`Copy, rename or change ${preset.name}`, ...copies, rename, replace), remove);
  // One that cannot be applied says why, rather than applying something wider.
  if (preset.problem) item.append(element("p", "muted", preset.problem));
  return item;
}

function showPresets() {
  const subject = currentSubject();
  $("preset-save").disabled = !subject;
  $("preset-menu").replaceChildren(...(subject?.presets ?? []).map((preset) => presetRow(subject, preset)));
  if (!subject?.presets.length) openPresets(false);
  showPresetChoice();
}

$("preset-button").addEventListener("click", () => openPresets($("preset-menu").hidden));

$("preset-save").addEventListener("click", async () => {
  const subject = currentSubject();
  const answer = await askName("Save preset", { mode: "these-files",
    note: "Saves the ticked files, pages, sections and kinds set now." });
  if (answer) change("POST", `/api/subjects/${subject.id}/presets`, { ...answer, scope: presetScope() });
});

// Menus close on a click elsewhere and on Escape.
document.addEventListener("click", (event) => {
  if (!event.target.closest("#preset-box")) openPresets(false);
  for (const menu of document.querySelectorAll(".row-menu[open]")) {
    if (!menu.contains(event.target)) menu.open = false;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const menu = document.querySelector(".row-menu[open]");
  if (menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  } else if (!$("preset-menu").hidden) {
    openPresets(false);
    $("preset-button").focus();
  }
});
