// Mind map: the ticked files, their sections and page titles as a tree in the right panel. No
// model is used. A topic opens its page below the map. Where the student has missed flashcards or
// mock exam questions, the node says how many, to show what to revise.
const mindMap = { run: 0, press: 0, shown: "", open: new Map() };
const MAP_SMALL = 30;  // a map with no more topics than this starts fully open

function mapButton(text, title, act, className = "map-name") {
  const button = element("button", className, text);
  button.type = "button";
  if (title) button.title = title;
  button.addEventListener("click", () => act(button));
  return button;
}

async function openMapPage(source, page, button) {
  const press = ++mindMap.press;
  try {
    const context = await contextOf(source, page);
    if (press !== mindMap.press) return;  // another topic was pressed meanwhile
    showPage(context, button, "map");
    $("page-view").scrollIntoView({ block: "nearest" });
  } catch (error) {
    $("map-status").textContent = error.message;
  }
}

function mapPage(source, page, text, title, className) {
  const button = mapButton(text, title, (pressed) => openMapPage(source, page, pressed), className);
  button.setAttribute("aria-pressed", "false");
  return button;
}

const missedCards = (n) => n === 1 ? "1 missed card" : `${n} missed cards`;

// Add to a node's button how many missed cards are under it.
function mapMissed(button, missed) {
  if (!missed) return button;
  button.classList.add("map-weak");
  button.append(element("span", "map-missed", missedCards(missed)));
  return button;
}

// A page by its number, marked where cards of it were missed.
function mapNumber(source, page, name, missed, text = String(page)) {
  const held = missed[page];
  const label = `${name}${held ? `, ${missedCards(held)}` : ""}`;
  const button = mapPage(source, page, text, label, `map-page${held ? " map-weak" : ""}`);
  if (held) button.setAttribute("aria-label", label);
  return button;
}

// On a node with missed cards: practise its pages, the missed ones first.
function mapPractise(source, name, { missed, pages }, missedPages) {
  if (!missed) return [];
  const row = element("span", "map-practise");
  const ordered = [...pages].sort((a, b) => !!missedPages[b] - !!missedPages[a])
    .map((page) => [source, page]);
  row.append("Practise:", ...[["Flashcards", practiseCards], ["Quiz", practiseQuiz]]
    .map(([text, practise]) => {
      const button = mapButton(text, "", () => practise({ name, pages: ordered, scope: quizScope() }),
        "map-page");
      button.setAttribute("aria-label", `${text} on ${name}`);
      return button;
    }));
  return [row];
}

// One node and, where it has any, the nodes under it. key: what its open state is kept by.
function mapBranch(key, head, children, startsOpen) {
  const item = element("li");
  const node = element("div", "map-node");
  node.append(...head);
  item.append(node);
  if (!children.length) return item;
  const list = element("ul");
  list.append(...children);
  const name = head[0].firstChild?.textContent ?? "";
  const toggle = mapButton("", "", () => set(list.hidden), "map-toggle");
  const set = (open) => {
    list.hidden = !open;
    toggle.textContent = open ? "‹" : "›";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", `${open ? "Close" : "Open"} ${name}`);
    mindMap.open.set(key, open);
  };
  set(mindMap.open.get(key) ?? startsOpen);
  node.append(toggle);
  item.append(list);
  return item;
}

function mapTopic(source, found, missedPages) {
  const { name, pages, missed } = found;
  const head = [mapMissed(mapPage(source, pages[0], name, `Page ${pages[0]}`, "map-name"), missed)];
  // The other pages under the same title.
  const where = element("span", "map-pages");
  where.append("p. ", pages.length === 1 ? String(pages[0]) : "");
  if (pages.length > 1) where.append(...pages.map((page) =>
    mapNumber(source, page, `${name}, page ${page}`, missedPages)));
  head.push(where, ...mapPractise(source, name, found, missedPages));
  return mapBranch("", head, []);
}

function mapUntitled(source, pages, missedPages) {
  if (!pages.length) return [];
  const label = element("span", "muted", pages.length === 1 ? "1 page with no title"
    : `${pages.length} pages with no title`);
  const where = element("span", "map-pages");
  // A bare number here reads as a topic called "11".
  where.append(...pages.map((page) =>
    mapNumber(source, page, `Page ${page}`, missedPages, `Page ${page}`)));
  const item = mapBranch("", [label, where], []);
  item.classList.add("map-untitled");
  return [item];
}

function mapFile(file, small, only, title) {
  const { source } = file;
  const missed = file.missed_pages ?? {};
  const topic = (found) => mapTopic(source, found, missed);
  const sections = file.sections.map((section) => [section.page, mapBranch(
    JSON.stringify([source, section.name, section.page]),
    [mapMissed(mapPage(source, section.page, section.name, `Page ${section.page}`, "map-name map-section"),
      section.missed), ...mapPractise(source, section.name, section, missed)],
    [...section.topics.map(topic), ...mapUntitled(source, section.untitled, missed)],
    small)]);
  // Sections and the topics in none of them, in the order of the pages.
  const children = [...sections, ...file.topics.map((found) => [found.pages[0], topic(found)])]
    .sort(([one], [other]) => one - other).map(([, node]) => node);
  if (children.length) children.push(...mapUntitled(source, file.untitled, missed));
  const name = mapButton(title, source, () => openSource(source), "map-name map-file");
  if (!children.length) name.append(element("span", "muted", file.transcript
    ? "A transcript has no headings" : "No headings or slide titles found"));
  mapMissed(name, file.missed);
  return mapBranch(JSON.stringify([source]), [name, ...mapPractise(source, shortName(source), file, missed)],
    children, small || only);
}

function drawMap(reply) {
  const files = reply.files ?? [];
  const topics = files.reduce((sum, file) => sum + file.topics.length
    + file.sections.reduce((more, section) => more + section.topics.length + 1, 0), 0);
  const tree = element("ul", "map-tree");
  // Two files may differ only in their type: those are named with it.
  const names = files.map(({ source }) => shortName(source));
  tree.append(...files.map((file, i) => mapFile(file, topics <= MAP_SMALL, files.length === 1,
    names.indexOf(names[i]) === names.lastIndexOf(names[i]) ? names[i] : file.source)));
  $("map-tree").replaceChildren(tree);
  $("map-notices").replaceChildren(...notices(reply));
  const marked = files.some((file) => file.missed)
    ? " Marked: flashcards, quiz and mock exam questions you missed, until you get them right twice in a row or the page's text changes."
    : "";
  $("map-status").textContent = reply.scope_empty ? "Nothing in that scope."
    : `Headings and slide titles of the ticked sources, as written${
      reply.scope_text ? `. Scope: ${reply.scope_text}` : ""}.${marked}`;
}

// Ask again, and draw only if something changed, so that the place and the keyboard focus stay.
async function showMap() {
  const run = ++mindMap.run;
  try {
    const reply = await api("/api/mind-map", { method: "POST", body: JSON.stringify({
      sources: tickedSources(), scope: currentScope(), subject: subjectId || null }) });
    if (run !== mindMap.run) return;
    const shown = JSON.stringify(reply);
    if (shown !== mindMap.shown) drawMap(reply);
    mindMap.shown = shown;
  } catch (error) {
    if (run !== mindMap.run) return;
    mindMap.shown = "";
    $("map-tree").replaceChildren();
    $("map-notices").replaceChildren();
    $("map-status").textContent = error.message;
  }
}

// The ticks, filters or sources changed.
function checkMap() {
  if (panelMode === "map") showMap();
}

// Arrow keys, as in any tree: up and down between names, right to open or go in, left to close
// or go out.
$("map-tree").addEventListener("keydown", (event) => {
  const here = event.target.closest("li");
  if (!here || event.altKey || event.ctrlKey || event.metaKey) return;
  const first = (item) => item?.querySelector(":scope > .map-node button");
  const toggle = here.querySelector(":scope > .map-node .map-toggle");
  const closed = toggle?.getAttribute("aria-expanded") === "false";
  let to;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    const names = [...$("map-tree").querySelectorAll("li")].map(first).filter((b) => b?.offsetParent);
    to = names[names.indexOf(first(here)) + (event.key === "ArrowDown" ? 1 : -1)];
  } else if (event.key === "ArrowRight") {
    if (closed) toggle.click();
    else to = first(here.querySelector(":scope > ul > li"));
  } else if (event.key === "ArrowLeft") {
    if (toggle && !closed) toggle.click();
    else to = first(here.parentElement.closest("li"));
  } else return;
  event.preventDefault();
  to?.focus();
});

$("map-button").addEventListener("click", () => {
  showStudio(false);
  openList("map", showMap);
});
