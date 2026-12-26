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

// Battery saver: see power.py. Shown only on a computer that has a battery.
const batterySaver = $("battery-saver");

function showBattery({ on, has_battery: hasBattery }) {
  batterySaver.setAttribute("aria-checked", String(on));
  batterySaver.textContent = on ? "Battery saver on" : "Battery saver off";
  batterySaver.title = "On battery, the saver loads no model until you need one, frees it after " +
    "2 minutes without use, and pauses the watched folder. Plugged in, nothing changes.";
  batterySaver.hidden = !hasBattery;
}

batterySaver.addEventListener("click", async () => {
  const on = batterySaver.getAttribute("aria-checked") !== "true";
  batterySaver.disabled = true;
  try {
    showBattery(await api("/api/battery", { method: "PUT", body: JSON.stringify({ on }) }));
  } catch (error) {
    $("note-status").textContent = error.message;
  }
  batterySaver.disabled = false;
});

api("/api/battery").then(showBattery).catch((error) => ($("note-status").textContent = error.message));
