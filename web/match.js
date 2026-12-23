// Whether the ticks and filters as set are exactly what a preset would set. No page needed.

// A page range as it is saved: no "from" with a "to" means from page 1.
const pageRange = (pages) => pages && (pages.from != null || pages.to != null)
  ? `${pages.from ?? 1}-${pages.to ?? ""}` : "";

const sameSet = (a, b) => a.length === b.length && a.every((item) => b.includes(item));

// use: what applying the preset would set, or null if it cannot be applied.
// now: {files, pages: {from, to}, sections: keys chosen, kinds, known: the section keys there
// are to choose}. A key is JSON [file, section id]. A preset may name pages in no section for
// a file that has none: there is nothing to tick for that, and it narrows nothing.
function presetMatches(use, now) {
  if (!use) return false;
  const sections = use.sections.map(({ file, id }) => JSON.stringify([file, id]))
    .filter((key) => now.known.includes(key));
  return sameSet(use.files, now.files) && pageRange(use.pages) === pageRange(now.pages)
    && sameSet(sections, now.sections) && sameSet(use.kinds, now.kinds);
}

if (typeof module === "object") module.exports = { presetMatches };
