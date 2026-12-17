async function testConnection(button) {
  const device = button.dataset.device;
  const old = button.textContent;
  button.disabled = true; button.textContent = "Testing...";
  try {
    const response = await fetch("/api/devices/test-connection", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({device})
    });
    const data = await response.json();
    const result = document.getElementById(`result-${device}`);
    if (result) result.textContent = data.success ? data.message : (data.error || "Connection failed");
    const toast = document.getElementById("toast");
    if (toast) { toast.hidden = false; toast.textContent = `${device}: ${data.success ? "SSH connected" : (data.error || "failed")}`; }
    button.textContent = data.success ? "Connected" : "Retry SSH";
  } catch (error) { button.textContent = "Retry SSH"; alert(error.message); }
  finally { button.disabled = false; if (button.textContent === "Testing...") button.textContent = old; }
}
document.querySelectorAll(".test-connection").forEach(button => button.addEventListener("click", () => testConnection(button)));

// ---------- online / offline status (real TCP check of each SSH port) ----------
async function refreshStatus() {
  const btn = document.getElementById("refresh-status");
  if (btn) btn.textContent = "Checking...";
  try {
    const { devices } = await (await fetch("/api/devices/status")).json();
    let online = 0;
    devices.forEach(d => {
      const badge = document.getElementById(`status-${d.name}`);
      if (!badge) return;
      online += d.online ? 1 : 0;
      badge.textContent = d.online ? "ONLINE" : "OFFLINE";
      badge.className = "status " + (d.online ? "online" : "offline");
      const seen = document.getElementById(`seen-${d.name}`);
      if (seen) seen.textContent = "checked " + d.last_checked;
    });
    const on = document.getElementById("stat-online"), off = document.getElementById("stat-offline");
    if (on) on.textContent = online;
    if (off) off.textContent = devices.length - online;
  } catch (e) { /* keep last known values */ }
  if (btn) btn.textContent = "Refresh status";
}
const refreshBtn = document.getElementById("refresh-status");
if (refreshBtn) { refreshBtn.addEventListener("click", refreshStatus); refreshStatus(); setInterval(refreshStatus, 30000); }