// Subjects, and the dialogs that subjects and presets share.
const sendJson = (method, url, body) => api(url, { method, body: body && JSON.stringify(body) });
const say = (text) => ($("subject-status").textContent = text);

function showSubjects(subjects) {
  subjectList = subjects;
  if (!currentSubject()) subjectId = "";
  const options = [["", "No subject (all notes)"], ...subjects.map(({ id, name }) => [id, name])];
  $("subject").replaceChildren(...options.map(([id, name]) => new Option(name, id)));
  $("subject").value = subjectId;
  $("subject-rename").hidden = $("subject-delete").hidden = !subjectId;
  showPresets();
  showNotes(noteList);
  if (watchShown) drawWatched();  // its rows list the subjects
}

async function loadSubjects() {
  try {
    showSubjects(await api("/api/subjects"));
  } catch (error) {
    // With a subject still chosen, every search and question would be refused.
    const had = subjectId;
    if (had) {
      subjectId = "";
      setConversation([]);
      clearFilters();
    }
    showSubjects([]);
    say(had ? `${error.message} Showing all notes, with no subject.` : error.message);
  }
}

// One change to the subjects; the reply is how they are afterwards.
async function change(method, url, body) {
  try {
    showSubjects(await sendJson(method, url, body));
    say("");
    return true;
  } catch (error) {
    say(error.message);
    return false;
  }
}

function pickSubject(id) {
  subjectId = id;
  try { localStorage.setItem("subject", id); } catch {}
  // Filters and follow-ups chosen for one subject must not carry into another.
  setConversation([]);
  showSubjects(subjectList);
  clearFilters();
  say("");
}

$("subject").addEventListener("change", (event) => pickSubject(event.target.value));

// Which subject a note is in, in the small menu on its row.
function subjectChoice(name) {
  const held = subjectList.find((subject) => subject.files.includes(name));
  const select = element("select");
  select.setAttribute("aria-label", `Subject of ${name}`);
  select.append(new Option("In no subject", ""), ...subjectList.map(({ id, name: title }) => new Option(`In ${title}`, id)));
  select.value = held?.id ?? "";
  select.addEventListener("change", () => {
    const to = subjectList.find((subject) => subject.id === select.value);
    const files = to ? [...to.files, name] : held.files.filter((other) => other !== name);
    change("PUT", `/api/subjects/${(to ?? held).id}/files`, { files });
  });
  return select;
}

// A new file joins the chosen subject, or it would be added out of sight.
async function intoSubject(notes, file, chosen) {
  const subject = subjectList.find((other) => other.id === chosen);
  const added = notes.find((note) => note.name.toLowerCase() === file.toLowerCase());
  if (!subject || !added) return `Added ${file}.`;
  const held = subjectList.find((other) => other.files.includes(added.name));
  if (held && held !== subject) return `${file} is already added, in the subject ${held.name}.`;
  try {
    await sendJson("PUT", `/api/subjects/${subject.id}/files`, { files: [...subject.files, added.name] });
  } catch (error) {
    return `Added ${file}, but not to this subject: ${error.message}`;
  }
  return `Added ${file} to ${subject.name}.`;
}

function askName(title, { name = "", mode = null, note = "" } = {}) {
  const dialog = $("name-dialog");
  $("name-title").textContent = title;
  $("name-input").value = name;
  $("preset-mode").hidden = !mode;
  if (mode) dialog.querySelector(`input[value="${mode}"]`).checked = true;
  $("name-note").textContent = note;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((done) => {
    dialog.onclose = () => done(dialog.returnValue !== "save" ? null
      : { name: $("name-input").value, mode: dialog.querySelector('input[name="mode"]:checked').value });
  });
}

const confirmDelete = (title, text, url) => askDelete(title, text, () => change("DELETE", url));

function askDelete(title, text, act) {
  const dialog = $("confirm-delete");
  $("confirm-delete-title").textContent = title;
  $("confirm-delete-text").textContent = text;
  dialog.returnValue = "";
  dialog.onclose = () => { if (dialog.returnValue === "delete") act(); };
  dialog.showModal();
}

$("subject-new").addEventListener("click", async () => {
  const answer = await askName("New subject");
  if (!answer) return;
  const before = new Set(subjectList.map((subject) => subject.id));
  if (await change("POST", "/api/subjects", { name: answer.name })) {
    pickSubject(subjectList.find((subject) => !before.has(subject.id)).id);
    say("To move notes into it, pick No subject and choose it under a file.");
  }
});

$("subject-rename").addEventListener("click", async () => {
  const { id, name } = currentSubject();
  const answer = await askName("Rename subject", { name });
  if (answer) change("PATCH", `/api/subjects/${id}`, { name: answer.name });
});

$("subject-delete").addEventListener("click", () => {
  const { id, name } = currentSubject();
  confirmDelete("Delete this subject?", `${name} and its presets are deleted. No notes are deleted.`,
    `/api/subjects/${id}`);
});
