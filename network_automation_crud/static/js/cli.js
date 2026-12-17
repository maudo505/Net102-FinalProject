const out = document.getElementById("cliOut");
const input = document.getElementById("cliInput");
const device = document.getElementById("cliDevice");
const runBtn = document.getElementById("cliRun");
const statusEl = document.getElementById("cliStatus");
const history = [];
let pos = 0;

function append(text) {
  out.textContent += text;
  if (out.textContent.length > 200000) out.textContent = out.textContent.slice(-150000);
  out.scrollTop = out.scrollHeight;
}

async function run(command) {
  command = (command ?? input.value).trim();
  if (!command) return;
  history.push(command); pos = history.length;
  runBtn.disabled = true; statusEl.textContent = `Running on ${device.value}...`;
  append(`\n[${device.value}] > ${command}\n`);
  try {
    const response = await fetch("/api/cli", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device: device.value, command }) });
    const data = await response.json();
    append(data.success ? `${data.output}\n` : `ERROR: ${data.error}\n`);
    statusEl.textContent = data.success ? "Done." : "Failed.";
  } catch (error) {
    append(`ERROR: ${error.message}\n`); statusEl.textContent = "Request failed.";
  } finally {
    runBtn.disabled = false; input.value = ""; input.focus();
  }
}

runBtn.addEventListener("click", () => run());
document.getElementById("cliClear").addEventListener("click", () => { out.textContent = "Cleared."; statusEl.textContent = ""; });
input.addEventListener("keydown", event => {
  if (event.key === "Enter") run();
  else if (event.key === "ArrowUp" && history.length) { pos = Math.max(0, pos - 1); input.value = history[pos]; event.preventDefault(); }
  else if (event.key === "ArrowDown" && history.length) { pos = Math.min(history.length, pos + 1); input.value = history[pos] || ""; event.preventDefault(); }
});