// Offline crash entry. The queue holds no personal data; the password is never stored on the device.
const $ = (id) => document.getElementById(id);
const QUEUE = "crash-queue", USERS = ["pedestrian", "motorcycle", "bicycle", "car", "minibus", "bus", "truck", "other"];
const read = () => JSON.parse(localStorage.getItem(QUEUE) || "[]");
let editing = null; // reference of the crash loaded back into the form
const write = (rows) => { localStorage.setItem(QUEUE, JSON.stringify(rows)); draw(); };

function draw() {
  const rows = read();
  $("waiting").textContent = rows.length ? `${rows.length} waiting to be sent` : "Nothing waiting to be sent";
  $("send").hidden = !rows.length;
  $("queue").replaceChildren(...rows.map((c) => {
    const li = document.createElement("li"), b = document.createElement("button");
    li.append(`${c.occurred_at.replace("T", " ")}, ${c.severity.replace("_", " ")} `);
    if (c.problem) { const p = document.createElement("p"); p.className = "warn"; p.textContent = c.problem; li.append(p); }
    const edit = document.createElement("button");
    edit.type = "button"; edit.textContent = "Edit"; edit.onclick = () => fill(c);
    b.type = "button"; b.textContent = "Remove";
    b.onclick = () => { if (b.dataset.sure) write(read().filter((x) => x.external_ref !== c.external_ref)); else { b.dataset.sure = 1; b.textContent = "Press again to remove"; } };
    const row = document.createElement("div");
    row.className = "row"; row.append(edit, b); li.append(row);
    return li;
  }));
}

function fill(c) {
  editing = c.external_ref;
  for (const [id, value] of Object.entries({ when: c.occurred_at, lat: c.lat, lon: c.lon, deaths: c.deaths, serious: c.serious_injuries, slight: c.slight_injuries })) $(id).value = value;
  for (const box of $("users").querySelectorAll("input")) box.checked = c.road_users.includes(box.value);
  $("saved").textContent = `Editing ${editing}. Save to keep your changes.`;
  $("lat").focus();
}

function now() {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

$("users").innerHTML = USERS.map((u) => `<label class="pick"><input type="checkbox" value="${u}">${u}</label>`).join("");
$("when").value = now();
$("slug").value = sessionStorage.getItem("slug") || "";
// Already signed in to the console in this tab: no need to ask again.
let key = sessionStorage.getItem("key");
function ask(yes) { for (const id of ["user", "pass"]) { $(id).required = yes; $(id).closest("label").hidden = !yes; } }
ask(!key);
$("here").onclick = () => {
  $("accuracy").textContent = "Finding your location…";
  if (!navigator.geolocation) { $("accuracy").textContent = "This device has no location. Type the coordinates."; return; }
  navigator.geolocation.getCurrentPosition((p) => {
    $("lat").value = p.coords.latitude.toFixed(5); $("lon").value = p.coords.longitude.toFixed(5);
    $("accuracy").textContent = `Accurate to about ${Math.round(p.coords.accuracy)} m`;
  }, () => { $("accuracy").textContent = "Location not found. Type the coordinates."; }, { enableHighAccuracy: true, timeout: 30000 });
};

$("crash").onsubmit = (e) => {
  e.preventDefault();
  const n = (id) => Number($(id).value), deaths = n("deaths"), serious_injuries = n("serious"), slight_injuries = n("slight");
  const day = $("when").value.slice(0, 10).replaceAll("-", "");
  const code = [...crypto.getRandomValues(new Uint8Array(5))].map((b) => b.toString(16).padStart(2, "0")).join("");
  const crash = { external_ref: editing || `FIELD-${day}-${code}`, occurred_at: $("when").value,
    severity: deaths ? "fatal" : serious_injuries ? "serious" : slight_injuries ? "slight" : "damage_only",
    lat: n("lat"), lon: n("lon"), deaths, serious_injuries, slight_injuries,
    road_users: [...$("users").querySelectorAll(":checked")].map((x) => x.value) };
  try { write([...read().filter((x) => x.external_ref !== crash.external_ref), crash]); } catch { $("saved").textContent = "Not saved: this device's storage is full or blocked."; return; }
  editing = null; e.target.reset(); $("when").value = now(); $("accuracy").textContent = "";
  $("saved").textContent = `Saved on this device as ${crash.external_ref}.`;
};

$("send").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.target.querySelector("button"), council = `api/v1/authorities/${encodeURIComponent($("slug").value.trim().toLowerCase())}`, url = `${council}/crashes`;
  button.disabled = true; $("result").textContent = "Sending…";
  if (!key) {
    try {
      const r = await fetch(`${council}/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: $("user").value, password: $("pass").value }) });
      const reply = await r.json().catch(() => ({}));
      if (!r.ok) { $("result").textContent = typeof reply.detail === "string" ? reply.detail : "Check the username and password."; button.disabled = false; return; }
      key = reply.key; $("pass").value = ""; ask(false);
    } catch { $("result").textContent = "No connection. Everything is still saved here."; button.disabled = false; return; }
  }
  let sent = 0, stop = "";
  for (const { problem, ...crash } of read()) {
    let r;
    try {
      r = await fetch(url, { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify(crash) });
    } catch { stop = "No connection. The rest is still saved here."; break; }
    // Sending the same reference twice updates it, so a lost reply cannot create a duplicate.
    if (r.ok) { write(read().filter((x) => x.external_ref !== crash.external_ref)); sent += 1; continue; }
    const detail = (await r.json().catch(() => ({}))).detail;
    const text = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : `Error ${r.status}`;
    if (r.status === 401) { key = null; ask(true); stop = "Sign in again. The rest is still saved here."; break; }
    if (r.status !== 422) { stop = text; break; }
    write(read().map((x) => (x.external_ref === crash.external_ref ? { ...x, problem: text } : x)));
  }
  $("result").textContent = `${sent} sent. ${stop}`; button.disabled = false;
};

draw();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => { $("saved").textContent = "This browser cannot open the form offline. Keep the page open."; });
