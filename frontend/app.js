import { TEXT } from "./i18n.js";

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
                set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
const API = "api/v1";
let lang = TEXT[store.get("lang")] ? store.get("lang") : (navigator.language || "en").slice(0, 2);
if (!TEXT[lang]) lang = "en";
let data = null, live = false, code = store.get("country") || "UG", place = null;
const t = (key, vars = {}) => (TEXT[lang][key] ?? TEXT.en[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k]);
const country = () => data.countries.find((c) => c.code === code) || data.countries[0];

// ── Map ─────────────────────────────────────────────────────────────────────
const map = L.map("map", { scrollWheelZoom: false, preferCanvas: true });
map.attributionControl.setPrefix(`<a href="https://leafletjs.com">Leaflet</a>`);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map);
map.setView([0.3, 32.6], 7);
const survey = L.layerGroup().addTo(map), roads = L.layerGroup().addTo(map), cities = L.layerGroup().addTo(map);
let pin = null;
const dot = (lat, lon, color, r) => L.circleMarker([lat, lon], { radius: r, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1 });
map.on("click", (e) => { if (!$("hazard").hidden) setPlace(e.latlng.lat, e.latlng.lng); });

function setPlace(lat, lon) {
  place = { lat, lon };
  if (pin) pin.remove();
  pin = dot(lat, lon, "#10202f", 10).addTo(map);
  $("spot").textContent = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

// ── Time ────────────────────────────────────────────────────────────────────
function ago(stamp) {
  if (!stamp) return "–";
  const minutes = Math.max(0, Math.round((Date.now() - new Date(stamp)) / 60000));
  if (minutes < 120) return t("ago", { t: t("mins", { n: minutes }) });
  if (minutes < 2880) return t("ago", { t: t("hours", { n: Math.round(minutes / 60) }) });
  return new Date(stamp).toLocaleDateString(lang, { day: "numeric", month: "short", year: "numeric" });
}

const older = (stamp, minutes) => Date.now() - new Date(stamp) > minutes * 60000;
// A static copy can outlive its last build, so age is judged here and not when the page was built.
const state = (f) => (f.status === "LIVE" && older(f.last_synced, f.stale_minutes) ? "STALE" : f.status);

// ── Drawing ─────────────────────────────────────────────────────────────────
function weatherText(w) {
  if (!w || older(w.observed_at, 180)) return `<span>${t("noWeather")}</span>`; // never call old rain "now"
  const now = w.advisories.find((a) => a.when === "now") || w.advisories[0];
  if (now) return `<span class="warn">${t(`${now.kind}_${now.when}`)}</span>`;
  const rain = w.rain_mm > 0 ? t("rain", { v: w.rain_mm }) : t("noRain");
  const sight = w.visibility_m == null ? "" : `, ${t("vis", { v: Math.round(w.visibility_m / 1000) })}`;
  return `<span>${rain}${sight}<br><small style="color:inherit">${ago(w.observed_at)}</small></span>`;
}

function drawText() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
  $("mt").textContent = t("mt"); $("mt").hidden = !t("mt");
  $("category").innerHTML = ["pothole", "signal_fault", "no_crossing", "poor_lighting", "blocked_drain", "missing_sign", "dangerous_driving_spot", "other"]
    .map((k) => `<option value="${k}">${t(k)}</option>`).join("");
  $("key").innerHTML = [["#c8102e", "survey"], ["#0b57a4", "city"], ["#1b7340", "crossing"]]
    .map(([c, k]) => `<span><i style="background:${c}"></i>${t(k)}</span>`).join("");
  $("countries").setAttribute("aria-label", t("choose"));
}

function drawCountry(move = true) {
  const c = country();
  $("lead").textContent = t("lead", { n: data.countries.reduce((n, x) => n + x.areas.length, 0) });
  $("countries").innerHTML = data.countries.map((x) =>
    `<button type="button" data-c="${esc(x.code)}" aria-pressed="${x.code === c.code}">${esc(x.name)}</button>`).join("");
  // Warnings first: that is what a traveller looks for.
  const calm = (a) => !a.weather?.advisories.length || older(a.weather.observed_at, 180);
  $("cities").innerHTML = c.areas.toSorted((a, b) => calm(a) - calm(b)).map((a) =>
    `<li><button type="button" data-a="${esc(a.slug)}"><b>${esc(a.name)}</b>${weatherText(a.weather)}</button></li>`).join("");
  cities.clearLayers(); roads.clearLayers(); survey.clearLayers();
  if (c.code === "UG") for (const p of data.survey_hotspots.places)
    dot(p.lat, p.lon, "#c8102e", 5).bindPopup(`<b>${esc(p.highway)}</b><br>${esc(p.district)}, 2020: ${esc(p.crash_frequency)}`).addTo(survey);
  for (const a of c.areas) dot(a.lat, a.lon, "#0b57a4", 10).bindPopup(() => cityPopup(a)).addTo(cities);
  map.invalidateSize();
  if (move) map.fitBounds(L.latLngBounds(c.areas.map((a) => [a.lat, a.lon])).pad(0.25), { maxZoom: 11 });
  $("uganda").hidden = c.code !== "UG";
  $("news").innerHTML = c.news.length ? c.news.slice(0, 5).map((n) =>
    `<li><a href="${esc(/^https?:/.test(n.url) ? n.url : "#")}" rel="noopener nofollow" target="_blank">${esc(n.title)}</a><br><small>${esc(n.domain)}, ${ago(n.seen_at)}</small></li>`).join("")
    : `<li>${t("noNews")}</li>`;
  const open = live && c.areas.some((a) => a.enrolled);
  $("hazard").hidden = $("followbox").hidden = !open;
  $("reportnote").textContent = t(open ? "reportNote" : "reportOff");
  drawRate(c.death_rate);
}

function cityPopup(a) {
  const box = document.createElement("div"), total = Object.values(a.road_features).reduce((x, y) => x + y, 0);
  box.innerHTML = `<b>${esc(a.name)}</b><br>${weatherText(a.weather)}<br>`;
  if (live && total) {
    const b = document.createElement("button");
    b.textContent = `${t("loadRoads")} (${total})`;
    b.onclick = async () => {
      b.disabled = true;
      const geo = await (await fetch(`${API}/public/areas/${encodeURIComponent(a.slug)}/roads.geojson`)).json();
      roads.clearLayers();
      for (const f of geo.features) {
        const [lon, lat] = f.geometry.coordinates;
        dot(lat, lon, "#1b7340", 4).bindPopup(esc(`${f.properties.kind.replaceAll("_", " ")} ${f.properties.name}`)).addTo(roads);
      }
      map.closePopup(); map.setView([a.lat, a.lon], 13);
    };
    box.append(b);
  } else if (!total) box.append(`${t("crossing")}: ${t("roadsNone")}`);
  return box;
}

function drawRate(rows) {
  const svg = $("chart"), last = rows.at(-1);
  svg.toggleAttribute("hidden", !last); $("tip").hidden = true;
  $("rateline").textContent = last ? `${country().name}, ${last.year}: ${last.value.toFixed(1)} (${last.low?.toFixed(1)}–${last.high?.toFixed(1)})` : t("noRate");
  $("ratetable").innerHTML = `<thead><tr><th>${t("year")}</th><th class=n>${t("est")}</th><th class=n>${t("low")}</th><th class=n>${t("high")}</th></tr></thead><tbody>${
    rows.toReversed().map((r) => `<tr><td>${r.year}</td><td class=n>${r.value.toFixed(1)}</td><td class=n>${r.low?.toFixed(1) ?? "–"}</td><td class=n>${r.high?.toFixed(1) ?? "–"}</td></tr>`).join("")}</tbody>`;
  if (!last) return;
  const w = svg.clientWidth || 500, h = 300, left = 34, bottom = 26, top = 12, right = 44;
  const all = data.countries.flatMap((c) => c.death_rate.map((r) => r.high ?? r.value));
  const max = Math.ceil(Math.max(...all) / 10) * 10, y0 = rows[0].year, span = Math.max(1, last.year - y0);
  const x = (y) => left + ((y - y0) / span) * (w - left - right), y = (v) => top + (1 - v / max) * (h - top - bottom);
  const ticks = [0, max / 2, max], line = rows.map((r) => `${x(r.year)},${y(r.value)}`).join(" ");
  const band = [...rows.map((r) => `${x(r.year)},${y(r.high ?? r.value)}`), ...rows.toReversed().map((r) => `${x(r.year)},${y(r.low ?? r.value)}`)].join(" ");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("aria-label", `${t("rate")}, ${$("rateline").textContent}`);
  svg.innerHTML = ticks.map((v) => `<line x1="${left}" x2="${w - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${left - 8}" y="${y(v) + 5}" text-anchor="end">${v}</text>`).join("")
    + `<polygon points="${band}" fill="var(--band)"/><polyline points="${line}" fill="none" stroke="var(--mark)" stroke-width="2.5" stroke-linejoin="round"/>
    <circle cx="${x(last.year)}" cy="${y(last.value)}" r="5" fill="var(--mark)" stroke="var(--bg)" stroke-width="2"/><text x="${x(last.year) + 9}" y="${y(last.value) + 5}" style="fill:var(--ink);font-weight:700">${last.value.toFixed(1)}</text>
    <text x="${left}" y="${h - 6}">${y0}</text><text x="${w - right}" y="${h - 6}" text-anchor="end">${last.year}</text><line id="cross" y1="${top}" y2="${h - bottom}" stroke="var(--soft)" visibility="hidden"/>`;
  svg.onpointermove = (e) => {
    const at = e.clientX - svg.getBoundingClientRect().left;
    const r = rows.reduce((a, b) => (Math.abs(x(b.year) - at) < Math.abs(x(a.year) - at) ? b : a));
    const cross = svg.querySelector("#cross"), tip = $("tip");
    cross.setAttribute("x1", x(r.year)); cross.setAttribute("x2", x(r.year)); cross.setAttribute("visibility", "visible");
    tip.hidden = false; tip.textContent = `${r.year}: ${r.value.toFixed(1)} (${r.low?.toFixed(1)}–${r.high?.toFixed(1)})`;
    tip.style.top = "0"; tip.style.left = `${Math.min(Math.max(0, x(r.year) - tip.offsetWidth / 2), w - tip.offsetWidth)}px`;
  };
  svg.onpointerleave = () => { $("tip").hidden = true; svg.querySelector("#cross")?.setAttribute("visibility", "hidden"); };
}

function drawRest() {
  const kcca = data.published_hotspots[0], most = kcca.places[0].deaths, s = data.survey_hotspots;
  const link = (x) => `${t("source")}: <a href="${esc(x.link)}" rel="noopener">${esc(x.source)}</a>`;
  $("spots").innerHTML = kcca.places.slice(0, 10).map((p) => `<li data-r="${1 + kcca.places.filter((x) => x.deaths > p.deaths).length}"><span>${esc(p.name)}</span><i style="width:${(100 * p.deaths) / most}%"></i><b>${p.deaths}</b></li>`).join("");
  $("spotsrc").innerHTML = link(kcca); $("survsrc").innerHTML = link(s);
  const n = s.places.length, part = (count, key) =>
    `<div class="fig"><b>${count}</b><span>${t(key, { n })}</span><i><i style="width:${(100 * count) / n}%"></i></i></div>`;
  $("survwhen").textContent = t("survWhen", { n });
  $("survey").innerHTML = part(s.places.filter((p) => ["weekly", "daily"].includes(p.crash_frequency)).length, "survOften")
    + part(s.places.filter((p) => p.minutes_to_help >= 60).length, "survHelp");
  const every = (m) => (m < 120 ? t("mins", { n: m }) : t("hours", { n: m / 60 }));
  const heads = ["source", "state", "synced", "covers", "every", "licence"];
  $("fresh").innerHTML = `<thead><tr>${heads.map((k) => `<th>${t(k)}</th>`).join("")}</tr></thead><tbody>${data.freshness.map((f) => `<tr>${[
    `<a href="${esc(f.link)}" rel="noopener">${esc(f.title)}</a><br><small>${esc(f.note)}</small>`,
    `<span class="state ${esc(state(f))}">${t(state(f))}${f.status === "PARTIAL" ? ` (${esc(f.covered)})` : ""}</span>`,
    ago(f.last_synced), ago(f.newest_observation), every(f.refresh_minutes), esc(f.licence)]
    .map((cell, i) => `<td data-l="${esc(t(heads[i]))}">${cell}</td>`).join("")}</tr>`).join("")}</tbody>`;
}

// ── Loading ─────────────────────────────────────────────────────────────────
async function load() {
  let next = null, isLive = false;
  for (const url of [`${API}/public/snapshot`, "live.json"]) {
    try {
      const r = await fetch(url);
      if (r.ok) { next = await r.json(); isLive = url !== "live.json"; break; }
    } catch { /* try the next one */ }
  }
  $("problem").hidden = !!next;
  if (!next) { $("problem").textContent = t("offline"); return; }
  const first = !data;
  data = next; live = isLive;
  drawCountry(first); drawRest();
}

$("lang").innerHTML = Object.entries(TEXT).map(([k, v]) => `<option value="${k}">${v.lang}</option>`).join("");
$("lang").value = lang;
$("lang").onchange = (e) => { lang = e.target.value; store.set("lang", lang); drawText(); if (data) { drawCountry(false); drawRest(); } };
$("countries").onclick = (e) => { const c = e.target.closest("[data-c]"); if (c) { code = c.dataset.c; store.set("country", code); place = null; drawCountry(); } };
$("cities").onclick = (e) => { const b = e.target.closest("[data-a]"); if (!b) return;
  const a = country().areas.find((x) => x.slug === b.dataset.a); map.setView([a.lat, a.lon], 12); L.popup().setLatLng([a.lat, a.lon]).setContent(cityPopup(a)).openOn(map); };
$("locate").onclick = () => navigator.geolocation?.getCurrentPosition(
  (p) => { setPlace(p.coords.latitude, p.coords.longitude); map.setView([place.lat, place.lon], 16); },
  () => { $("answer").textContent = t("needPlace"); }, { enableHighAccuracy: true, timeout: 15000 });
$("hazard").onsubmit = async (e) => {
  e.preventDefault();
  if (!place) { $("answer").textContent = t("needPlace"); return; }
  const near = country().areas.filter((a) => a.enrolled).sort((a, b) => map.distance([a.lat, a.lon], place) - map.distance([b.lat, b.lon], place))[0];
  const button = e.target.querySelector(".go"); button.disabled = true;
  try {
    const r = await fetch(`${API}/public/areas/${encodeURIComponent(near.slug)}/hazards`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ category: $("category").value, ...place }) });
    const j = await r.json();
    $("answer").textContent = r.ok ? t("sent", { r: j.reference }) : t("failed", { e: typeof j.detail === "string" ? j.detail : r.status });
    if (r.ok) { place = null; pin?.remove(); $("spot").textContent = t("pickMap"); }
  } catch (err) { $("answer").textContent = t("failed", { e: err.message }); }
  button.disabled = false;
};
$("follow").onsubmit = async (e) => {
  e.preventDefault();
  const ref = $("ref").value.trim().toUpperCase();
  const r = await fetch(`${API}/public/hazards/${encodeURIComponent(ref)}`).catch(() => null), j = r && await r.json();
  $("followed").textContent = r?.ok ? `${j.reference}: ${t(j.status)}` : t("failed", { e: r?.status === 404 ? "404" : r?.status ?? "–" });
};
new ResizeObserver(() => { if (data) drawRate(country().death_rate); }).observe($("chart").parentElement);
drawText(); load(); setInterval(load, 60000);
