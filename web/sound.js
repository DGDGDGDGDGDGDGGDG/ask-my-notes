// The sound behind a transcript the app made: played from a cited or marked time, and deleted
// while the transcript is kept. One player, shown beside the part on show.
let soundOf = null;  // the source loaded in the player
let soundFrom = 0;   // where "Play from" starts: the time of the part on show

const hasSound = (source) => Boolean(noteList.find((note) => note.name === source)?.sound);

// A part is shown where a page is, or among the pages to check, above its marks.
function showSound(source, start, marks) {
  if (!isMedia(source)) return hideSound();  // captions never had any sound
  // Moved in one step, so that what is playing goes on.
  if (marks) marks.before($("sound"));
  else $("viewer-hint").after($("sound"));
  const held = hasSound(source);
  if (!held || soundOf !== source) unloadSound();
  if (held && !soundOf) {
    soundOf = source;
    $("player").src = `/api/sound?source=${encodeURIComponent(source)}`;
    $("sound-status").textContent = "";
  }
  $("player").hidden = $("sound-actions").hidden = !held;
  if (!held) $("sound-status").textContent = "The app no longer has the sound. The transcript is kept.";
  $("sound-from").hidden = start === undefined || start === null;
  soundFrom = start ?? 0;
  $("sound-from").textContent = `Play from ${clock(soundFrom)}`;
  $("sound").hidden = false;
}

function unloadSound() {
  if (!soundOf) return;
  soundOf = null;
  $("player").pause();
  $("player").removeAttribute("src");
  $("player").load();  // lets go of the file
}

function hideSound() {
  unloadSound();
  $("sound").hidden = true;
}

function playFrom(seconds) {
  const player = $("player");
  player.currentTime = seconds;  // before it has loaded, this is where it will start
  player.play().catch(() => {});  // a file that cannot be played says so below
}

function playButton(start) {
  const button = element("button", "play", "Play");
  button.type = "button";
  button.setAttribute("aria-label", `Play from ${clock(start)}`);
  button.addEventListener("click", () => playFrom(start));
  return button;
}

$("sound-from").addEventListener("click", () => playFrom(soundFrom));

$("player").addEventListener("error", () => {
  if (soundOf) $("sound-status").textContent = "This sound could not be played. The browser may not "
    + "be able to play this kind of file.";
});

$("sound-delete").addEventListener("click", () => {
  const source = soundOf;
  askDelete("Delete the sound?", `The app's copy of the sound of ${source} is deleted, and it can `
    + "no longer be played to check the transcript. A recording made in the app has no other copy. "
    + "The transcript is kept.", async () => {
    const start = soundFrom;
    const marks = panelMode === "checks" ? $("check-marks") : undefined;
    unloadSound();  // stop reading the file before it is deleted
    try {
      showNotes(await api(`/api/sound?source=${encodeURIComponent(source)}`, { method: "DELETE" }));
      document.querySelectorAll("button.play").forEach((button) => button.remove());
      showSound(source, start, marks);
    } catch (error) {
      showSound(source, start, marks);
      $("sound-status").textContent = error.message;
    }
  });
});
