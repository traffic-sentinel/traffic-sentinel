const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const words = (v) => esc(String(v).replaceAll("_", " "));
const when = (v) => (v ? new Date(v).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: me.timezone }) : "–");
const num = (v, d = 1) => (v == null ? "–" : Number(v).toFixed(d));
let slug = sessionStorage.getItem("slug"), key = sessionStorage.getItem("key"), me = null, tab = "Sites";

async function api(path, options = {}) {
  const r = await fetch(`api/v1/authorities/${encodeURIComponent(slug)}${path}`, { ...options,
    headers: { ...(key ? { Authorization: `Bearer ${key}` } : {}), ...(options.json ? { "Content-Type": "application/json" } : {}) }, body: options.json ? JSON.stringify(options.json) : options.body });
  if (r.ok) return r.status === 204 ? null : (r.headers.get("content-type") || "").includes("json") ? r.json() : r.text();
  const detail = (await r.json().catch(() => ({}))).detail, error = new Error(
    typeof detail === "string" ? detail : detail?.message || (Array.isArray(detail) ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join("; ") : `Error ${r.status}`));
  error.rows = detail?.errors || []; error.valid = detail?.valid_rows || 0; error.status = r.status;
  throw error;
}
const say = (text) => { $("msg").textContent = text || ""; };
const guard = (fn) => async (...args) => { say(); try { await fn(...args); } catch (e) { say(e.message); } };
const table = (heads, rows, empty) => rows.length ? `<div class="scroll"><table${heads.length > 4 || heads.includes("") ? " class=stack" : ""}><thead><tr>${heads.map((h) => `<th${h[0] === "#" ? " class=n" : ""}>${h.replace("#", "")}</th>`).join("")}</tr></thead><tbody>${
  rows.map((r) => `<tr>${r.map((c, i) => `<td data-l="${heads[i].replace("#", "")}"${heads[i][0] === "#" ? " class=n" : ""}>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : `<p>${empty}</p>`;
const can = (role) => ({ viewer: 1, editor: 2, admin: 3, platform: 4 })[me.role] >= ({ viewer: 1, editor: 2, admin: 3 })[role];

const pill = (v) => `<span class="pill ${esc(v)}">${words(String(v).toLowerCase())}</span>`;
const nums = (list) => `<ul class="nums">${list.map(([n, label, bad]) => `<li${bad ? " class=bad" : ""}><b>${n}</b>${label}</li>`).join("")}</ul>`;
const rows = (counts) => { const all = Object.entries(counts), top = Math.max(1, ...all.map((x) => x[1]));
  return all.length ? `<ul class="rows">${all.map(([k, n]) => `<li><span class="cap">${words(k)}</span><i style="width:${(100 * n) / top}%"></i><b>${n}</b></li>`).join("")}</ul>` : "<p>Nothing recorded yet.</p>"; };

function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

const VIEWS = {
  async Sites(v) {
    const [r, clusters] = await Promise.all([api("/screening?years=3"), api("/clusters?years=3")]);
    const ranked = r.sites.filter((x) => x.expected_per_year != null), unranked = r.sites.filter((x) => x.expected_per_year == null);
    const count = (status) => ranked.filter((x) => x.status === status).length;
    const most = Math.max(1, ...ranked.flatMap((x) => [x.expected_per_year, x.group_mean_per_year]));
    const traffic = (x) => (x.crashes_per_million_vehicles == null ? "" : `. ${Math.round(x.vehicles_per_day).toLocaleString("en-GB")} vehicles a day, ${num(x.crashes_per_million_vehicles, 2)} crashes per million`);
    v.innerHTML = `<h1>Which sites need attention first?</h1>
    <p>${r.status === "OK" ? `Injury crashes over ${r.years} years, compared with similar sites and corrected for chance.` : esc(r.reason)}</p>
    ${ranked.length ? nums([[count("PRIORITY"), "priority sites", count("PRIORITY")], [count("WATCH"), "to watch"], [count("TYPICAL"), "typical"], [unranked.length, "not ranked yet"], [clusters.length, "clusters elsewhere"]]) : ""}
    <div class="work"><div>${ranked.length ? `<p class="soft">Bar: crashes expected in a year. Black line: the average for similar sites.</p><ol class="sites">${ranked.map((x, i) => `<li><span class="rank ${x.status}">${i + 1}</span><button type="button" data-site="${esc(x.site_id)}">${esc(x.name)}</button>${pill(x.status)}
      <div class="versus ${x.status}" role="img" aria-label="${num(x.expected_per_year)} a year expected, ${num(x.group_mean_per_year)} at similar sites"><i style="width:${(100 * x.expected_per_year) / most}%"></i><u style="left:${(100 * x.group_mean_per_year) / most}%"></u></div>
      <small><b>${num(x.expected_per_year)} a year</b>, similar sites (${words(x.reference_group)}) ${num(x.group_mean_per_year)}. ${x.crashes} crashes in ${r.years} years${traffic(x)}.<br>${esc(x.reason)}</small></li>`).join("")}</ol>` : ""}
    ${unranked.length ? `<h2>Not ranked yet</h2>${Object.entries(Object.groupBy(unranked, (x) => x.reason)).map(([why, list]) => `<p>${esc(why)}</p>${table(["Site", "Group", "#Crashes"], list.map((x) => [esc(x.name), words(x.reference_group), x.crashes]), "")}`).join("")}` : ""}
    <h2>Clusters away from your sites</h2><p>Three or more crashes within 75 m. Consider adding these as sites.</p>
    ${table(["Place", "#Crashes", "#Fatal"], clusters.map((c) => [`<a href="https://www.openstreetmap.org/?mlat=${c.lat}&mlon=${c.lon}#map=18/${c.lat}/${c.lon}" target="_blank" rel="noopener">${c.lat}, ${c.lon}</a>`, c.crashes, c.fatal_crashes]), "None found.")}
    <div class="row" style="margin-top:1.5rem"><button id="rep" class="go">Open printable report</button><button id="geo">Download for GIS (GeoJSON)</button></div>
    ${can("editor") ? `<details class="add"${r.sites.length ? "" : " open"}><summary>Add a site</summary><form id="site"><label>Name <input name="name" required></label><label>Group of similar sites <input name="reference_group" required pattern="[a-z0-9_]{2,40}" placeholder="signal, roundabout, priority_junction"></label><div class="row"><label>Latitude <input name="lat" type="number" step="any" required></label><label>Longitude <input name="lon" type="number" step="any" required></label></div><button class="go">Add site</button></form></details>` : ""}</div>
    <div id="map" role="region" aria-label="Map of sites"></div></div>`;
    const map = L.map("map", { scrollWheelZoom: false }).setView([me.lat, me.lon], 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map);
    const mark = (lat, lon, color, radius, text) => L.circleMarker([lat, lon], { radius, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1 }).bindPopup(text).addTo(map);
    clusters.forEach((c) => mark(c.lat, c.lon, "#10202f", 7, `Cluster: ${c.crashes} crashes`));
    const marks = {}, label = (x) => `<b>${esc(x.name)}</b><br><span class="cap">${words(x.status.toLowerCase())}</span>`;
    unranked.forEach((x) => mark(x.lat, x.lon, "#5b6d7e", 6, label(x)));
    // The number on the map is the number in the list.
    ranked.toReversed().forEach((x) => { const urgent = x.status === "PRIORITY", size = urgent ? 32 : 26;
      marks[x.site_id] = L.marker([x.lat, x.lon], { title: x.name, zIndexOffset: urgent ? 1000 : 0, icon: L.divIcon({ className: `leaflet-div-icon rank ${x.status}`, iconSize: [size, size], html: String(ranked.indexOf(x) + 1) }) }).bindPopup(label(x)).addTo(map); });
    v.querySelectorAll("[data-site]").forEach((b) => { b.onclick = () => { const m = marks[b.dataset.site]; map.setView(m.getLatLng(), 15); m.openPopup(); if (innerWidth <= 860) $("map").scrollIntoView({ block: "center" }); }; });
    if (r.sites.length > 1) map.fitBounds(L.latLngBounds(r.sites.map((s) => [s.lat, s.lon])).pad(0.2));
    $("rep").onclick = guard(async () => { const url = URL.createObjectURL(new Blob([await api("/report?years=3")], { type: "text/html" })); window.open(url, "_blank", "noopener"); });
    $("geo").onclick = guard(async () => download(`${slug}-sites.geojson`, JSON.stringify(await api("/export/screening.geojson")), "application/geo+json"));
    if ($("site")) $("site").onsubmit = guard(async (e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); await api("/sites", { method: "POST", json: [{ ...f, lat: +f.lat, lon: +f.lon }] }); show("Sites"); });
  },
  async Crashes(v) {
    const [p, latest] = await Promise.all([api("/patterns?years=3"), api("/crashes?size=50")]);
    const top = Math.max(1, ...p.by_hour), peak = p.by_hour.indexOf(top), by = p.by_severity;
    v.innerHTML = `<h1>${p.crashes} crashes, ${p.deaths} deaths in 3 years</h1>
    ${nums([[by.fatal || 0, "fatal crashes", by.fatal], [by.serious || 0, "serious"], [by.slight || 0, "slight"], ...(by.damage_only ? [[by.damage_only, "damage only"]] : [])])}
    <h2>By hour of day</h2>
    <div class="scroll"><div class="hours" role="img" aria-label="Crashes by hour: ${p.by_hour.map((n, h) => `${h}h ${n}`).join(", ")}">${p.by_hour.map((n, h) => `<div${h === peak ? " class=peak" : ""} title="${h}:00, ${n} crashes">${h === peak ? `<b>${n}</b>` : ""}<i style="height:${(125 * n) / top}px"></i><small>${h}</small></div>`).join("")}</div></div>
    <div class="split3"><div><h2>Who was involved</h2>${rows(p.by_road_user)}<p class="soft" style="margin-top:.6rem">A crash counts once for each kind of road user in it.</p></div><div><h2>By day of the week</h2>${rows(p.by_day)}</div></div>
    ${can("editor") ? `<h2>Add crashes</h2><p><a href="record.html">Record a crash in the field</a> (works offline), or import a file.</p><p>CSV with the columns <code>external_ref, occurred_at, severity, lat, lon, deaths, serious_injuries, slight_injuries, road_users</code>. Remove names, phone numbers and number plates first; files that contain them are refused. Every file is checked before anything is saved, and you decide what happens to rows with problems.</p>
    <div class="row"><input type="file" id="file" accept=".csv,text/csv" aria-label="Crash file"><button id="check">Check file</button><button id="save" class="go" disabled>Save crashes</button></div><div id="result" role="status"></div>` : ""}
    <h2>Latest crashes</h2><div id="latest"></div>
    ${can("admin") ? `<button id="csv" style="margin-top:1rem">Export all as CSV</button>` : ""}`;
    const list = (n) => { $("latest").innerHTML = table(["When", "Severity", "Road users", "#Deaths", "#Serious", "Reference"], latest.slice(0, n).map((c) => [when(c.occurred_at), pill(c.severity), c.road_users.map(words).join(", ") || "–", c.deaths, c.serious_injuries, esc(c.external_ref)]), "No crashes yet.") + (latest.length > n ? `<button id="more" style="margin-top:1rem">Show the latest ${latest.length}</button>` : "");
      if ($("more")) $("more").onclick = () => list(latest.length); };
    list(10);
    if ($("csv")) $("csv").onclick = guard(async () => download(`${slug}-crashes.csv`, await api("/export/crashes.csv"), "text/csv"));
    if (!$("file")) return;
    const send = async (dry, skip = false) => {
      const file = $("file").files[0]; if (!file) return say("Choose a file first.");
      say(); const body = new FormData(); body.append("file", file); $("save").disabled = true;
      try {
        const r = await api(`/crashes/import?dry_run=${dry}&skip_bad_rows=${skip}`, { method: "POST", body });
        $("result").innerHTML = dry ? `<p>${r.valid_rows} rows are ready to save.</p>` : ""; $("save").disabled = !dry;
        if (!dry) { await show("Crashes"); say(`Saved: ${r.added} new, ${r.updated} updated${r.skipped ? `, ${r.skipped} skipped` : ""}.`); }
      } catch (e) {
        const bad = e.rows.map((x) => [x.line ? `line ${x.line}` : x.external_ref, x.problem]);
        $("result").innerHTML = `<p><b>${esc(e.message)}</b></p>` + (e.valid && bad.length ? `<p>Best: correct the file and check it again. Or save the ${e.valid} good rows now. Rows left out are missing from every count and ranking until you correct them.</p><div class="row"><button id="bad">Download the problem list</button><button id="skip">Save the ${e.valid} good rows only</button></div>` : "")
          + table(["Row", "Problem"], bad.slice(0, 50).map((x) => x.map(esc)), "") + (bad.length > 50 ? `<p>First 50 of ${bad.length} shown. The rest are in the download.</p>` : "");
        if ($("bad")) $("bad").onclick = () => download("problem-rows.csv", "row,problem\n" + bad.map((x) => x.map((c) => `"${String(c).replace(/^[=+@-]/, "'$&").replaceAll('"', '""')}"`).join(",")).join("\n"), "text/csv");
        if ($("skip")) $("skip").onclick = () => send(false, true);
      }
    };
    $("file").onchange = () => { $("save").disabled = true; $("result").innerHTML = ""; };
    $("check").onclick = () => send(true); $("save").onclick = () => send(false);
  },
  async Reports(v) {
    const all = await api("/hazards?size=200"), open = all.filter((h) => ["new", "acknowledged"].includes(h.status)), closed = all.filter((h) => !open.includes(h));
    const act = { acknowledged: "Take on", resolved: "Resolve", rejected: "Reject" };
    const list = (some, empty) => table(["Danger", "Status", "Place", "Received", ...(can("editor") && some.some((h) => open.includes(h)) ? ["Action"] : [])], some.map((h) => [`<b class="cap">${words(h.category)}</b>`, pill(h.status),
      h.lat == null ? esc(h.place || "–") : `<a href="https://www.openstreetmap.org/?mlat=${h.lat}&mlon=${h.lon}#map=18/${h.lat}/${h.lon}" target="_blank" rel="noopener">${h.lat}, ${h.lon}</a>`, when(h.created_at),
      ...(can("editor") && open.includes(h) ? [`<div class="row">${(h.status === "new" ? ["acknowledged"] : []).concat("resolved", "rejected").map((s, i) => `<button data-r="${esc(h.reference)}" data-s="${s}"${i ? "" : " class=go"}>${act[s]}</button>`).join("")}</div>`] : [])]), empty);
    badge(open.length);
    v.innerHTML = `<h1>${all.length ? `${open.length} public report${open.length === 1 ? "" : "s"} waiting` : "Reports from the public"}</h1>${list(open, all.length ? "Everything has been dealt with." : "No reports yet.")}
    ${closed.length ? `<h2>Closed</h2>${list(closed, "")}` : ""}`;
    v.onclick = guard(async (e) => { const b = e.target.closest("[data-r]"); if (!b) return; await api(`/hazards/${b.dataset.r}`, { method: "PATCH", json: { status: b.dataset.s } }); show("Reports"); });
  },
  async Works(v) {
    const [works, sites] = await Promise.all([api("/interventions"), api("/sites")]);
    v.innerHTML = `<h1>Did the works make the road safer?</h1><p>Each treated site is compared with similar untreated sites over the same period, so a general fall in crashes is not counted as success.</p>
    ${table(["Site", "Works", "Finished", "#Before", "#After", "#Expected without works", "Result"], works.map((i) => { const e = i.evaluation; return [esc(i.site), esc(i.kind), `<time>${esc(i.works_finished)}</time>`, e.crashes_before ?? "–", e.crashes_after ?? "–", num(e.expected_without_treatment), `${pill(e.verdict)}<br><small>${esc(e.reason)}</small>`]; }), "No works recorded yet.")}
    ${can("editor") && sites.length ? `<h2>Record works</h2><form id="work"><label>Site <select name="site_id">${sites.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join("")}</select></label><label>What was done <input name="kind" required placeholder="Raised crossing"></label><div class="row"><label>Started <input type="date" name="works_started" required></label><label>Finished <input type="date" name="works_finished" required></label></div><button class="go">Save</button></form>` : ""}`;
    if ($("work")) $("work").onsubmit = guard(async (e) => { e.preventDefault(); await api("/interventions", { method: "POST", json: Object.fromEntries(new FormData(e.target)) }); show("Works"); });
  },
  async Admin(v) {
    const [keys, people, log] = await Promise.all([api("/keys"), api("/users"), api("/audit?size=50")]);
    v.innerHTML = `<h1>Administration</h1><h2>Public portal</h2><p>${me.publish_screening ? "Your priority sites are public." : "Your priority sites are private."}</p><button id="pub">${me.publish_screening ? "Make private" : "Publish priority sites"}</button>
    <h2>People</h2><p>Each person has their own login, so the audit trail shows who did what.</p>${table(["Username", "Role", "State", ""], people.map((u) => [esc(u.username), u.state === "stopped" ? esc(u.role) : `<select data-role="${u.id}" aria-label="Role of ${esc(u.username)}">${["viewer", "editor", "admin"].map((r) => `<option${r === u.role ? " selected" : ""}>${r}</option>`).join("")}</select>`,
      { active: "Active", waiting: "Waiting for them to use the code", stopped: "No access" }[u.state], u.state === "stopped" ? `<button data-allow="${u.id}">Give access again</button>` : `<div class="row"><button data-reset="${u.id}">New code</button><button data-stop="${u.id}">Stop access</button></div>`]), "Nobody yet.")}
    <form id="newuser" style="margin-top:1rem"><label>Username <input name="username" required pattern="[A-Za-z0-9._\\-]{2,30}" placeholder="kc-041" autocapitalize="none"></label><p><small>A staff number or initials. Not a full name or an email address.</small></p><label>Role <select name="role"><option>viewer</option><option>editor</option><option>admin</option></select></label><button class="go">Add person</button></form><div id="coded" role="status"></div>
    <h2>Keys for machines</h2><p>For cameras and other systems. People should use their own login.</p>${table(["Label", "Role", "Created", "State", ""], keys.map((k) => [esc(k.label), esc(k.role), when(k.created_at), k.revoked_at ? "Revoked" : "Active", k.revoked_at ? "" : `<button data-k="${k.id}">Revoke</button>`]), "")}
    <form id="newkey" style="margin-top:1rem"><label>What is it for? <input name="label" required minlength="2" placeholder="Camera at Wandegeya"></label><label>Role <select name="role"><option>viewer</option><option>editor</option><option>admin</option></select></label><button class="go">Create key</button></form><div id="made" role="status"></div>
    <h2>Audit trail</h2><p class="state ${log.chain.intact ? "LIVE" : "STALE"}">${log.chain.intact ? `Intact: ${log.chain.events} events verified` : `Altered at event ${log.chain.broken_at}`}</p>
    ${table(["#No.", "When", "Who", "What"], log.events.map((e) => [e.seq, when(e.at), `<span title="${esc(e.actor)}">${esc(e.who)}</span>`, words(e.action.replace(".", " "))]), "Nothing recorded yet.")}
    <h2>Check an old report</h2><p>Type the audit record number and fingerprint printed at the end of the report.</p>
    <form id="mark"><div class="row"><label>Record number <input name="number" type="number" min="1" required></label><label>Fingerprint <input name="fingerprint" required minlength="20" autocomplete="off"></label></div><button class="go">Check</button></form><div id="marked" role="status"></div>`;
    $("mark").onsubmit = guard(async (e) => { e.preventDefault(); $("marked").innerHTML = ""; const r = await api(`/audit/check?${new URLSearchParams(new FormData(e.target))}`); $("marked").innerHTML = `<p class="state ${r.matches ? "LIVE" : "STALE"}" style="white-space:normal;margin-top:1rem">${r.matches ? "Match. The audit trail up to that point has not been altered." : "No match. Check the typing first. If it is right, the trail was changed after the report was printed."}</p>`; });
    $("pub").onclick = guard(async () => { me = { ...me, ...(await api("/portal", { method: "PATCH", json: { publish_screening: !me.publish_screening } })) }; show("Admin"); });
    const code = (r) => { $("coded").innerHTML = `<div class="note"><b>Give this code to ${esc(r.username)}, in person or by phone. It is shown once and works for 7 days.</b><br><code>${esc(r.code)}</code></div>`; };
    const sure = (b, text) => { if (b.dataset.sure) return true; b.dataset.sure = 1; b.textContent = text; return false; };
    v.onclick = guard(async (e) => {
      const b = e.target.closest("button"), d = b?.dataset; if (!b) return;
      if (d.k && sure(b, "Press again to revoke")) { await api(`/keys/${d.k}`, { method: "DELETE" }); await show("Admin"); }
      if (d.stop && sure(b, "Press again to stop")) { await api(`/users/${d.stop}`, { method: "PATCH", json: { active: false } }); await show("Admin"); }
      if (d.reset && sure(b, "Press again: ends their login")) { const r = await api(`/users/${d.reset}/reset`, { method: "POST" }); await show("Admin"); code(r); }
      if (d.allow) { await api(`/users/${d.allow}`, { method: "PATCH", json: { active: true } }); const r = await api(`/users/${d.allow}/reset`, { method: "POST" }); await show("Admin"); code(r); }
    });
    v.onchange = guard(async (e) => { const id = e.target.dataset.role; if (!id) return; try { await api(`/users/${id}`, { method: "PATCH", json: { role: e.target.value } }); await show("Admin"); say("Role changed. They need to sign in again."); } catch (x) { await show("Admin"); throw x; } });
    $("newuser").onsubmit = guard(async (e) => { e.preventDefault(); const r = await api("/users", { method: "POST", json: Object.fromEntries(new FormData(e.target)) }); await show("Admin"); code(r); });
    $("newkey").onsubmit = guard(async (e) => { e.preventDefault(); const k = await api("/keys", { method: "POST", json: Object.fromEntries(new FormData(e.target)) }); $("made").innerHTML = `<div class="note"><b>Copy this key now. It is shown once.</b><br><code style="overflow-wrap:anywhere">${esc(k.key)}</code></div>`; });
  },
};

// Reports still waiting, shown on the tab.
function badge(n) {
  if (!me) return; // signed out while loading
  me.open_hazards = n; const b = $("tabs").querySelector('[data-tab="Reports"]'); b.querySelector(".count")?.remove();
  if (n) b.insertAdjacentHTML("beforeend", `<span class="count" aria-label="${n} waiting">${n}</span>`);
}
async function show(name) {
  tab = name; say();
  const tabs = Object.keys(VIEWS).filter((n) => n !== "Admin" || can("admin"));
  $("tabs").innerHTML = tabs.map((n) => `<button data-tab="${n}" aria-pressed="${n === tab}">${n}</button>`).join(""); badge(me.open_hazards);
  const fresh = document.createElement("section"); fresh.id = "view"; $("view").replaceWith(fresh);
  try { await VIEWS[name](fresh); } catch (e) { say(e.message); if (e.status === 401) leave(); }
}
function leave() { sessionStorage.clear(); key = null; $("user").value = ""; $("view").replaceChildren(); me = null; $("login").hidden = false; $("view").hidden = $("tabs").hidden = $("out").hidden = true; $("who").textContent = ""; }
async function enter() {
  me = await api(""); sessionStorage.setItem("slug", slug); sessionStorage.setItem("key", key);
  $("login").hidden = true; $("tabs").hidden = $("out").hidden = false; $("who").textContent = `${me.name} (${me.role})`; for (const id of ["key", "pass", "code"]) $(id).value = "";
  choose("person");
  await show("Sites");
}
$("tabs").onclick = (e) => { const b = e.target.closest("[data-tab]"); if (b) show(b.dataset.tab); };
// Clear the screen at once, even on a slow line. If the server is not told, the login ends by itself.
$("out").onclick = () => { api("/session", { method: "DELETE" }).catch(() => {}); leave(); };

// Three ways in: a password, a one-time code to choose one, or a machine's key.
let way = "person";
function choose(to) {
  way = to; say();
  document.querySelectorAll("#signin [data-way]").forEach((d) => {
    const on = d.dataset.way.split(" ").includes(way);
    d.hidden = !on; d.querySelector("input").required = on;
  });
  document.querySelectorAll("#ways button").forEach((b) => { b.hidden = b.dataset.to === way; });
  $("passlabel").textContent = way === "code" ? "Choose a password, at least 12 characters" : "Password";
  $("pass").autocomplete = way === "code" ? "new-password" : "current-password";
  if (way === "code") $("pass").minLength = 12; else $("pass").removeAttribute("minlength");
}
$("ways").onclick = (e) => { const b = e.target.closest("[data-to]"); if (b) choose(b.dataset.to); };
$("signin").onsubmit = guard(async (e) => {
  e.preventDefault(); slug = $("slug").value.trim().toLowerCase(); key = null;
  if (way === "key") key = $("key").value.trim();
  else {
    const json = { username: $("user").value, password: $("pass").value };
    key = (await api(way === "code" ? "/login/activate" : "/login", { method: "POST", json: way === "code" ? { ...json, code: $("code").value } : json })).key;
  }
  await enter();
});
choose(way);
if (slug && key) enter().catch((e) => { leave(); say(e.message); });
