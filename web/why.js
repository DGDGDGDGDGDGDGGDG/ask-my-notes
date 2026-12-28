// "Why this answer?": the steps taken for one question (traces.py), kept on this computer only.
function whyButton(id) {
  const button = textButton("Why this answer?", () => showTrace(id));
  button.className = "why-open";
  return button;
}

function tracePassage(found) {
  const item = element("li", found.missed ? "muted" : "");
  item.append(element("p", "", `${found.missed ? "Not used: " : ""}${found.source}, page ${found.page}`),
    element("p", "muted", `Combined score ${found.score}, meaning ${found.meaning}, exact words ${found.words}`));
  if (found.text) {
    const text = element("details");
    text.append(element("summary", "", "Show the passage"), element("p", "trace-text", found.text));
    item.append(text);
  }
  return item;
}

function traceStep(step) {
  const item = element("li");
  item.append(element("p", "report-question", step.title), element("p", "muted", `${step.seconds} s`));
  if (step.text) item.append(element("p", "trace-text", step.text));
  if (step.passages) {
    const list = element("ul");
    list.append(...step.passages.map(tracePassage));
    item.append(list);
  }
  return item;
}

async function showTrace(id) {
  $("why-status").textContent = "";
  $("why-steps").replaceChildren();
  try {
    const trace = await api(`/api/traces/${encodeURIComponent(id)}`);
    $("why-status").textContent = `“${trace.question}”, asked ${trace.time}, took ${trace.seconds} s.`;
    $("why-steps").replaceChildren(...trace.steps.map(traceStep));
  } catch (error) {
    $("why-status").textContent = error.message;
  }
  $("why").showModal();
}

$("why-clear").addEventListener("click", async () => {
  try {
    await api("/api/traces", { method: "DELETE" });
    $("why-steps").replaceChildren();
    $("why-status").textContent = "All traces are cleared. Your saved questions are kept.";
  } catch (error) {
    $("why-status").textContent = error.message;
  }
});
