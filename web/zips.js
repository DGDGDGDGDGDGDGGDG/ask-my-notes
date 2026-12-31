// Adding a zip: the app unpacks it, then each file is added in turn, as if chosen by itself.
function someOf(problems) {
  const more = problems.length - 4;
  return problems.slice(0, 4).join("; ") + (more > 0 ? `; and ${more} more` : "");
}

// Returns whether every file the app can read was added.
async function addZip(name, chosen, open) {
  const status = $("note-status");
  status.textContent = `Unpacking ${name}`;
  addingFile = name;  // the watched folder is not redrawn meanwhile
  let zip;
  try {
    zip = await open();
  } catch (error) {
    status.textContent = error.message;
    addingFile = "";
    return false;
  }
  // Taken now, as the student may switch while the files are added.
  const subject = chosen ? `&subject=${encodeURIComponent(chosen)}` : "";
  const failed = [];
  for (const file of zip.files) {
    const query = `id=${zip.id}&name=${encodeURIComponent(file)}${subject}`;
    const why = await addDocument(file, chosen, () => api(`/api/zip/add?${query}`, { method: "POST" }));
    // Most refusals name the file already.
    if (why) failed.push((why.includes(file) ? why : `${file}: ${why}`).replace(/\.$/, ""));
    if (!why && isMedia(file)) jobNames.push(file);  // so that one already finished is noticed
  }
  await api(`/api/zip?id=${zip.id}`, { method: "DELETE" }).catch(() => {});
  showTranscriptions();
  const added = zip.files.length - failed.length;
  const media = zip.files.some(isMedia) ? " Recordings appear once they are transcribed." : "";
  const not = [...failed, ...zip.left_out.map((file) => `${file.name} (${file.why})`)];
  status.textContent = `Added ${added} of ${zip.files.length} file${zip.files.length === 1 ? "" : "s"} from ${name}.${media}`
    + (not.length ? ` Not added: ${someOf(not)}` : "");
  addingFile = "";
  return !failed.length;
}
