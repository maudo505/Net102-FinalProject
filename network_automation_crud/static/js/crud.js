const form = document.getElementById("crudForm");
if (form) {
  const operation = form.dataset.operation;
  const resource = document.getElementById("resourceSelect");
  const fields = document.getElementById("dynamicFields");
  const output = document.getElementById("commandOutput");
  const status = document.getElementById("resultStatus");
  const backupLink = document.getElementById("backupLink");
  const definitions = {
    loopback: [["number","Loopback number","number"],["ip","IPv4 address","text"],["mask","Subnet mask","text"]],
    vlan: [["vlan_id","VLAN ID","number"],["vlan_name","VLAN name","text"]],
    "local-user": [["username","Username","text"],["user_password","Temporary/local account password","password"]],
    ospf: [["process_id","OSPF process ID","number"],["network","Network address","text"],["wildcard","Wildcard mask (0.0.0.255)","text"],["area","Area (e.g. 0)","number"]],
    "ospf-router-id": [["process_id","OSPF process ID","number"],["router_id","New router-ID (IPv4 format)","text"]],
    "ospf-cost": [["interface","Interface (Ethernet1/0)","text"],["cost","OSPF cost (1-65535)","number"]],
    "local-user-password": [["username","Existing username","text"],["user_password","New password","password"]],
    "save-config": [],
    "interface-description": [["interface","Interface (Ethernet1/0)","text"],["description","Description","text"]],
    "interface-ip": [["interface","Interface","text"],["ip","IPv4 address","text"],["mask","Subnet mask","text"]],
    "interface-state": [["interface","Interface","text"],["state","Desired state","select:shutdown|no shutdown"]],
  };
  function renderFields() {
    fields.innerHTML = "";
    // Delete only needs the item's identifier (no IP, mask or password).
    const deleteFields = {loopback: ["number"], vlan: ["vlan_id"], "local-user": ["username"]};
    const specs = (definitions[resource.value] || []).filter(spec =>
      operation !== "delete" || !deleteFields[resource.value] || deleteFields[resource.value].includes(spec[0]));
    specs.forEach(([name,label,type]) => {
      const wrapper = document.createElement("label"); wrapper.textContent = label;
      let input;
      if (type.startsWith("select:")) {
        input = document.createElement("select");
        type.slice(7).split("|").forEach(value => { const opt=document.createElement("option");opt.value=value;opt.textContent=value;input.appendChild(opt); });
      } else { input = document.createElement("input"); input.type=type; input.name=name; input.required=true; if(type==="number") input.min="0"; }
      input.name=name; input.required=true; wrapper.appendChild(input); fields.appendChild(wrapper);
    });
  }
  resource.addEventListener("change", renderFields); renderFields();
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (operation === "delete" && !window.confirm("Confirm deletion? This changes the live device configuration.")) return;
    const data = Object.fromEntries(new FormData(form).entries());
    if (data.confirm) delete data.confirm;
    output.textContent = "Connecting to device and executing request...";
    status.textContent = "RUNNING"; status.className = "status neutral"; backupLink.innerHTML = "";
    try {
      const response = await fetch(`/api/crud/${operation}`, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
      const result = await response.json().catch(() => ({success: false, error: "The server sent an unexpected response. If your session expired, sign in again."}));
      if (!response.ok || !result.success) throw new Error(result.error || "Operation failed");
      status.textContent = "SUCCESS"; status.className = "status good";
      output.textContent = result.output || "(No command output)";
      if (result.save_output) output.textContent += "\n\n--- SAVE CONFIGURATION ---\n" + result.save_output;
      if (result.verification) output.textContent += "\n\n--- VERIFICATION ---\n" + result.verification;
      if (result.backup) {
        const file = result.backup.split("/").pop();
        backupLink.innerHTML = `<p class="text-link">Backup created: ${result.backup}</p>`;
      }
    } catch (error) {
      status.textContent = "FAILED"; status.className = "status bad";
      output.textContent = error instanceof TypeError ? "Cannot reach the web server. Make sure python app.py is still running, then try again." : error.message;
    }
  });
}