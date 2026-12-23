// The model's on/off switch. Off frees the graphics memory; see switch.py.
const modelSwitch = $("model-switch");

function showModel({ on }) {
  modelSwitch.setAttribute("aria-checked", String(on));
  modelSwitch.textContent = on ? "Model on" : "Model off";
  modelSwitch.title = on
    ? "Turn the model off to free graphics memory"
    : "Answers, quizzes, flashcards and study guides need the model. Click to turn it on.";
  modelSwitch.hidden = false;
}

modelSwitch.addEventListener("click", async () => {
  const on = modelSwitch.getAttribute("aria-checked") !== "true";
  modelSwitch.disabled = true;
  try {
    showModel(await api("/api/model", { method: "PUT", body: JSON.stringify({ on }) }));
  } catch (error) {
    $("note-status").textContent = error.message;
  }
  modelSwitch.disabled = false;
});

api("/api/model").then(showModel).catch((error) => ($("note-status").textContent = error.message));
