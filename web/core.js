const $ = (id) => document.getElementById(id);
const log = $("log");
const unchecked = new Set();
const chosenSections = new Set();  // each as JSON [file, section id]; id null: pages in no section
let noteList = [];  // every note; visibleNotes() is what the chosen subject shows
let subjectList = [];
let subjectId = "";  // "": no subject, which shows everything
try { subjectId = localStorage.getItem("subject") ?? ""; } catch {}  // private browsing

// Text from files and the model is only ever inserted as text, never as HTML.
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { "X-Footnote": "1" } });
  const body = await response.json();
  if (!response.ok) throw Object.assign(new Error(body.error), { status: response.status, body });
  return body;
}

// A line saying that something is still running: moving dots, what is being done, and the time
// so far. turn: the question it is for, to ask the server which step that one has reached.
// It stops once removed.
function workingLine(text, turn = null) {
  const line = element("p", "muted working");
  const dots = element("span", "dots");
  dots.append(element("i"), element("i"), element("i"));
  const words = element("span", "", text);
  const time = element("span", "elapsed");
  // Not read out: a screen reader is told what is being done, not every second of it.
  for (const part of [dots, time]) part.setAttribute("aria-hidden", "true");
  line.append(dots, words, time);
  const started = Date.now();
  const timer = setInterval(async () => {
    if (!line.isConnected) return clearInterval(timer);
    const seconds = Math.round((Date.now() - started) / 1000);
    time.textContent = seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
    if (!turn) return;
    try {
      const { asking, turn: answering } = await api("/api/progress");
      if (asking && answering === turn && asking !== words.textContent) words.textContent = asking;
    } catch {}  // a missed update is harmless
  }, turn ? 400 : 1000);  // some steps last under a second
  return line;
}

// An icon-only button, named for screen readers and on hover.
function iconButton(icon, name, className = "") {
  const button = element("button", `icon ${className}`.trim());
  button.type = "button";
  button.setAttribute("aria-label", name);
  button.title = name;
  button.append($(`icon-${icon}`).content.cloneNode(true));
  return button;
}

const narrow = () => matchMedia("(max-width: 60rem)").matches;

let addingFile = "";  // the file being added: the app answers nothing until it is done

const currentSubject = () => subjectList.find((subject) => subject.id === subjectId);

function visibleNotes() {
  const subject = currentSubject();
  return subject ? noteList.filter(({ name }) => subject.files.includes(name)) : noteList;
}
