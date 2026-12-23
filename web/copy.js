// Copying sources as Markdown to use elsewhere, or saving them as a .md file.
let unsaved = null;  // what could not be copied, for the button that saves it

function saveFile({ name, text }) {
  const link = element("a");
  const type = { ics: "text/calendar", txt: "text/plain" }[name.split(".").at(-1)] ?? "text/markdown";
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

async function copyMarkdown(query, save) {
  const status = $("copy-status");
  unsaved = null;
  $("copy-save").hidden = true;
  status.textContent = save ? "Making the file…" : "Copying…";
  try {
    const made = await api(`/api/markdown?${query}`);
    const unmarked = " Pages you still need to check are not marked in it.";
    const warned = unmarked + made.warnings.map((warning) => ` ${warning}`).join("");
    if (save) {
      saveFile(made);
      status.textContent = `Saved ${made.name} to your downloads.${warned}`;
      return;
    }
    try {
      await navigator.clipboard.writeText(made.text);
      status.textContent = `Copied as Markdown.${warned}`;
    } catch {  // no clipboard, not allowed, or more than it takes
      unsaved = made;
      status.textContent = `Could not copy to the clipboard. Save it as a file instead.${warned}`;
      $("copy-save").hidden = false;
    }
  } catch (error) {
    status.textContent = error.message;
  }
}

// The two choices in a row's menu. close: shuts whatever holds the menu.
function copyButtons(query, close) {
  return [["Copy as Markdown", false], ["Save as .md file", true]].map(([text, save]) => {
    const button = element("button", "", text);
    button.type = "button";
    button.addEventListener("click", () => {
      const menu = button.closest("details");
      if (menu) menu.open = false;
      close?.();
      copyMarkdown(query, save);
    });
    return button;
  });
}

$("copy-save").addEventListener("click", () => {
  if (!unsaved) return;
  saveFile(unsaved);
  $("copy-status").textContent = `Saved ${unsaved.name} to your downloads.`;
  $("copy-save").hidden = true;
});
