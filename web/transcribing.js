// Audio and video files being transcribed: sending one, its progress, Stop, resume and remove.
let jobTimer = null;
let jobNames = [];  // those unfinished when last asked

async function addMedia(file) {
  const status = $("note-status");
  const name = encodeURIComponent(file.name);
  const subject = currentSubject() ? `&subject=${encodeURIComponent(subjectId)}` : "";
  status.textContent = `Checking the transcriber for ${file.name}`;
  try {
    await api(`/api/transcriptions?check=${name}`);  // before a large file is sent for nothing
    status.textContent = `Adding ${file.name}: sending the file`;
    const jobs = await api(`/api/media?name=${name}${subject}`, { method: "POST", body: file });
    const waiting = jobs.some((job) => job.name === file.name && job.state === "stopped");
    status.textContent = waiting
      ? `${file.name} is saved. Press Transcribe when the other file is done.`
      : `${file.name} is added to Sources when all of it has been transcribed.`;
    jobNames.push(file.name);  // so that one already finished is noticed
    showJobs(jobs);
  } catch (error) {
    status.textContent = error.message;
  }
}

function jobText({ state, done, total, device, error }) {
  const far = total ? `${clock(done)} of ${clock(total)}` : "";
  if (state === "finishing") return "Making the source";
  if (state === "running") {
    const slow = device === "cpu" ? " on the processor, which is much slower" : "";
    return far ? `Transcribing${slow}: ${far}` : `Starting to transcribe${slow}`;
  }
  if (state === "failed") return `Not transcribed: ${error}`;
  return far ? `Stopped at ${far}` : "Waiting to be transcribed";
}

function jobRow(job) {
  const item = element("li");
  item.append(element("strong", "", job.name), element("span", "muted", jobText(job)));
  if (job.total && job.state !== "finishing") {
    const bar = element("progress");
    bar.max = job.total;
    bar.value = job.done;
    bar.setAttribute("aria-label", `Transcribed of ${job.name}`);
    item.append(bar);
  }
  const act = (label, action, method, confirm) => {
    const button = element("button", "", label);
    button.type = "button";
    button.setAttribute("aria-label", `${label} ${job.name}`);
    const send = async () => {
      button.disabled = true;
      try {
        const url = `/api/transcriptions${action}?name=${encodeURIComponent(job.name)}`;
        showJobs(await api(url, { method }));
      } catch (error) {
        $("note-status").textContent = error.message;
        button.disabled = false;
      }
    };
    button.addEventListener("click", () => (confirm ? askDelete(`${label} ${job.name}?`, confirm, send) : send()));
    item.append(button);
  };
  if (job.state === "running") act("Stop", "/stop", "POST");
  else if (job.state !== "finishing") {
    act(job.done ? "Resume" : "Transcribe", "/resume", "POST");
    act("Remove", "", "DELETE", "The app's copy of the sound and what was transcribed of it are deleted. "
      + "A recording made in the app has no other copy.");
  }
  return item;
}

function showJobs(jobs) {
  // A file that failed must not still be said to be on its way into Sources.
  for (const { name, state } of jobs) {
    if (state === "failed" && $("note-status").textContent.startsWith(`${name} is added to Sources when`)) {
      $("note-status").textContent = `${name} was not added: see why below.`;
    }
  }
  $("jobs").replaceChildren(...jobs.map(jobRow));
  clearTimeout(jobTimer);
  if (jobs.some(({ state }) => state === "running" || state === "finishing")) {
    jobTimer = setTimeout(showTranscriptions, 2000);
  }
  const gone = jobNames.filter((name) => !jobs.some((job) => job.name === name));
  jobNames = jobs.map((job) => job.name);
  if (gone.length) showFinished(gone);
}

// A file that left the list has either become a source or been removed.
async function showFinished(gone) {
  try {
    showNotes(await api("/api/notes"));
    await loadSubjects();
    const added = gone.filter((name) => noteList.some((note) => note.name === name));
    if (added.length) $("note-status").textContent = `${added.join(", ")} was transcribed and added.`;
  } catch (error) {
    $("note-status").textContent = error.message;
  }
}

async function showTranscriptions() {
  try {
    showJobs(await api("/api/transcriptions"));
  } catch {
    jobTimer = setTimeout(showTranscriptions, 5000);  // the app may be busy adding a file
  }
}
