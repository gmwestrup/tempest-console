/* Tempest Console dashboard */
"use strict";
const $ = (id) => document.getElementById(id);
const isLocal = document.body.dataset.local === "yes";
let UNITS = {};
let lastSnap = null;

// ------------------------------------------------------------ helpers
const fmt = (v, d = null) => (v === null || v === undefined) ? "--" : (d === null ? v : Number(v).toFixed(d));
const tStr = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
const dtStr = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
const ago = (s) => s === null || s === undefined ? "--" : s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} hr ago`;
const api = (url, opt) => fetch(url, opt).then(r => { if (!r.ok) throw new Error(r.status); return r; });
const esc = (x) => String(x ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const setText = (id, v) => { const e = $(id); if (e) e.textContent = v; };

function applyUnits(u) {
  UNITS = u || UNITS;
  document.querySelectorAll("[data-u]").forEach(el => { el.textContent = UNITS[el.dataset.u] || ""; });
}

function icon(name) {
  const n = (name || "").toLowerCase();
  if (n.includes("thunder")) return "⛈️";
  if (n.includes("snow") || n.includes("sleet")) return "🌨️";
  if (n.includes("rain")) return n.includes("possibly") ? "🌦️" : "🌧️";
  if (n.includes("fog")) return "🌫️";
  if (n.includes("wind")) return "💨";
  if (n.includes("partly")) return n.includes("night") ? "☁️" : "⛅";
  if (n.includes("cloud")) return "☁️";
  if (n.includes("clear")) return n.includes("night") ? "🌙" : "☀️";
  return "🌡️";
}

// ------------------------------------------------------------ tabs
document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".tabs button").forEach(x => x.classList.toggle("active", x === b));
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("active", t.id === "tab-" + b.dataset.tab));
  const tab = b.dataset.tab;
  if (tab === "history") loadHistory();
  if (tab === "reports") loadReport();
  if (tab === "events") loadEvents();
  if (tab === "settings") loadSettings();
  if (tab === "feeds") loadFeeds();
  if (tab === "networks") loadNetworks();
}));

// ------------------------------------------------------------ compass
(function buildTicks() {
  const g = $("ticks");
  for (let i = 0; i < 72; i++) {
    const a = i * 5, major = a % 45 === 0;
    const r1 = major ? 74 : 79, r2 = 86;
    const rad = (a - 90) * Math.PI / 180;
    const l = document.createElementNS("http://www.w3.org/2000/svg", "line");
    l.setAttribute("x1", 100 + r1 * Math.cos(rad)); l.setAttribute("y1", 100 + r1 * Math.sin(rad));
    l.setAttribute("x2", 100 + r2 * Math.cos(rad)); l.setAttribute("y2", 100 + r2 * Math.sin(rad));
    l.setAttribute("class", "tick" + (major ? " major" : ""));
    g.appendChild(l);
  }
})();
const rot = { needle: 0, avg: 0 };
function rotateTo(elId, key, deg) {
  if (deg === null || deg === undefined) return;
  let cur = rot[key], diff = ((deg - cur) % 360 + 540) % 360 - 180;  // shortest path
  rot[key] = cur + diff;
  $(elId).setAttribute("transform", `rotate(${rot[key]} 100 100)`);
}
function showRapidWind(w) {
  setText("windNow", fmt(w.speed, 1));
  setText("windDirNow", w.speed ? `${w.compass} ${w.dir}°` : "Calm");
  if (w.speed) rotateTo("needle", "needle", w.dir);
}

// ------------------------------------------------------------ live render
function render(s) {
  lastSnap = s;
  $("noData").classList.toggle("hidden", !!s.has_data);
  renderStatus(s.status);
  if (!s.has_data) return;
  applyUnits(s.units);
  setText("temp", fmt(s.temp, 1));
  setText("feels", fmt(s.feels_like, 1));
  setText("tHigh", fmt(s.today.temp_high, 1)); setText("tHighT", tStr(s.today.temp_high_time));
  setText("tLow", fmt(s.today.temp_low, 1)); setText("tLowT", tStr(s.today.temp_low_time));

  setText("wAvg", `${fmt(s.wind_avg, 1)} ${s.units.wind}`);
  setText("wGust", `${fmt(s.wind_gust, 1)} ${s.units.wind}`);
  setText("wLull", `${fmt(s.wind_lull, 1)} ${s.units.wind}`);
  setText("wDir", s.wind_avg ? `${s.wind_compass} (${s.wind_dir}°)` : "Calm");
  setText("wBft", fmt(s.beaufort));
  setText("wGustHigh", `${fmt(s.today.gust_high, 1)} ${s.units.wind} ${s.today.gust_high_time ? "at " + tStr(s.today.gust_high_time) : ""}`);
  rotateTo("avgMark", "avg", s.wind_dir);
  if (!s.rapid_wind && !lastWindAt) { showRapidWind({ speed: s.wind_avg, dir: s.wind_dir, compass: s.wind_compass }); }

  setText("press", fmt(s.pressure));
  setText("pTrend", s.pressure_trend);
  $("pTrendIcon").textContent = s.pressure_trend === "Rising" ? "↗" : s.pressure_trend === "Falling" ? "↘" : "→";
  setText("pChange", s.pressure_change_3h === null ? "" : (s.pressure_change_3h > 0 ? "+" : "") + s.pressure_change_3h);
  setText("pHigh", fmt(s.today.pressure_high)); setText("pLow", fmt(s.today.pressure_low));

  setText("rainToday", fmt(s.rain_today));
  setText("rainIntensity", s.rain_intensity);
  setText("rainRate", fmt(s.rain_rate));
  const r = (v) => `${fmt(v)} ${s.units.rain}`;
  setText("rainYday", r(s.rain_yesterday)); setText("rain24", r(s.rain_24h));
  setText("rainMonth", r(s.rain_month)); setText("rainYear", r(s.rain_year));

  setText("hum", fmt(s.humidity)); setText("dew", fmt(s.dew_point, 1));
  setText("hHigh", fmt(s.today.humidity_high)); setText("hLow", fmt(s.today.humidity_low));
  $("humBar").style.width = (s.humidity || 0) + "%";

  setText("uv", fmt(s.uv, 1)); setText("uvCat", s.uv_category);
  setText("solar", fmt(s.solar)); setText("lux", s.lux === null ? "--" : Number(s.lux).toLocaleString());
  setText("uvHigh", fmt(s.today.uv_high, 1));

  setText("strikes1h", fmt(s.strikes_1h)); setText("strikes3h", fmt(s.strikes_3h));
  setText("strikesToday", fmt(s.strikes_today));
  setText("lastStrike", s.last_strike_distance === null ? "--" : `${s.last_strike_distance} ${s.units.distance}`);
  setText("lastStrikeT", s.last_strike_time ? tStr(s.last_strike_time) : "--");

  setText("updated", tStr(s.time));
  setText("battery", s.battery ? `${s.battery} V` : "--");
}

function renderStatus(st) {
  if (!st) return;
  const dot = $("connDot");
  dot.className = "dot " + (st.online ? "on" : (st.packets ? "off" : ""));
  setText("connText", st.online ? `Station online · ${ago(st.last_packet_age)}`
    : st.listen_error ? "Listener error" : st.packets ? `No data for ${ago(st.last_packet_age)}` : "Waiting for station…");
  setText("listenErr", st.listen_error ? "Listener error: " + st.listen_error : "");
  setText("rssi", st.station_rssi ? `${st.station_rssi} dBm` : "--");
  setText("hubRssi", st.hub_rssi ? `${st.hub_rssi} dBm` : "--");
  setText("hubFw", st.hub_firmware || "--");
  const probs = st.sensor_problems || [];
  setText("sensors", st.station_serial ? (probs.length ? probs.join(", ") : "All OK") : "--");
  if (st.station_voltage) setText("battery", `${st.station_voltage} V`);
  if (st.lightning_source) setText("ltgSrc", st.lightning_source + (st.lightning_error ? " (error)" : ""));
}

// ------------------------------------------------------------ sparklines
const sparks = {};
function spark(id, color, data) {
  const cfg = {
    type: "line",
    data: { labels: data.map(d => d.t), datasets: [{ data: data.map(d => d.v), borderColor: color, borderWidth: 1.5, pointRadius: 0, tension: .35, fill: { target: "origin", above: color + "22" } }] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { display: false }, tooltip: { enabled: false } }, scales: { x: { display: false }, y: { display: false, grace: "10%" } } }
  };
  if (sparks[id]) { sparks[id].data = cfg.data; sparks[id].update(); } else sparks[id] = new Chart($(id), cfg);
}
async function loadSparks() {
  try {
    const h = await (await api("/api/history?range=24h")).json();
    spark("sparkTemp", "#ff9f43", h.rows.map(r => ({ t: r.t, v: r.temp })));
    spark("sparkPress", "#4cc2ff", h.rows.map(r => ({ t: r.t, v: r.pressure })));
  } catch (e) { }
}

// ------------------------------------------------------------ forecast
async function loadForecast() {
  try {
    const f = await (await api("/api/forecast")).json();
    if (!f.configured) { setText("fcMsg", "Add your Station ID and access token in Settings to see the Tempest forecast."); return; }
    if (f.error && !f.forecast) { setText("fcMsg", "Forecast unavailable: " + f.error); return; }
    renderForecast(f.forecast);
  } catch (e) { }
}
function renderForecast(fc) {
  if (!fc) return;
  setText("fcMsg", "");
  setText("fcCond", fc.conditions ? "· " + fc.conditions : "");
  $("hourly").innerHTML = (fc.hourly || []).map(h => `
    <div class="hour">${new Date(h.time * 1000).toLocaleTimeString([], { hour: "numeric" })}
      <div>${icon(h.icon)}</div><b>${fmt(h.temp, 0)}°</b>${h.precip_probability ? `<span style="color:var(--accent)">${h.precip_probability}%</span>` : "&nbsp;"}</div>`).join("");
  $("daily").innerHTML = (fc.daily || []).map((d, i) => `
    <div class="day"><div class="dname">${i === 0 ? "Today" : new Date(d.time * 1000).toLocaleDateString([], { weekday: "short", day: "numeric" })}</div>
      <div class="icon">${icon(d.icon)}</div><div class="cond">${d.conditions || ""}</div>
      <div class="temps"><b>${fmt(d.high, 0)}°</b><span>${fmt(d.low, 0)}°</span></div>
      <div class="pop">${d.precip_probability ? "💧 " + d.precip_probability + "%" : "&nbsp;"}</div></div>`).join("");
}

// ------------------------------------------------------------ alerts
function showAlert(a) {
  const bar = $("alertBar");
  bar.innerHTML = `<b>⚠ ${a.title}</b><span>${a.message}</span><small>${tStr(a.time)}</small><button class="btn ghost small" onclick="this.parentNode.classList.add('hidden')">Dismiss</button>`;
  bar.classList.remove("hidden");
}

// ------------------------------------------------------------ live stream
let lastWindAt = 0;
function connectStream() {
  const es = new EventSource("/api/stream");
  es.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "obs") { render(m.data); }
    else if (m.type === "wind") { lastWindAt = Date.now(); showRapidWind(m.data); }
    else if (m.type === "status") { renderStatus(m.data); }
    else if (m.type === "forecast") { renderForecast(m.data); }
    else if (m.type === "alert") { showAlert(m.data); }
    else if (m.type === "nws") { renderNws(m.data); }
    else if (m.type === "strike") { refreshCurrent(); }
  };
  es.onerror = () => { $("connDot").className = "dot off"; setText("connText", "Reconnecting to app…"); };
}
async function refreshCurrent() {
  try {
    const s = await (await api("/api/current")).json();
    render(s);
    if (s.rapid_wind) showRapidWind(s.rapid_wind);
  } catch (e) { }
}

// ------------------------------------------------------------ history
const charts = {};
let currentRange = "24h";
const gridColor = "#263142", tickColor = "#8b98a9";
function baseOpts(extra = {}) {
  return Object.assign({
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { labels: { color: tickColor, boxWidth: 12 } } },
    scales: {
      x: { ticks: { color: tickColor, maxTicksLimit: 8, maxRotation: 0 }, grid: { color: gridColor } },
      y: { ticks: { color: tickColor }, grid: { color: gridColor } }
    }
  }, extra);
}
function chart(id, type, labels, datasets, opts) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart($(id), { type, data: { labels, datasets }, options: opts || baseOpts() });
}
function line(label, data, color, fill = false) {
  return { label, data, borderColor: color, backgroundColor: color + "33", borderWidth: 1.6, pointRadius: 0, tension: .3, fill, spanGaps: true };
}
async function loadHistory() {
  const h = await (await api("/api/history?range=" + currentRange)).json();
  const u = h.units, rows = h.rows;
  const long = ["30d", "1y"].includes(currentRange), mid = ["3d", "7d"].includes(currentRange);
  const labels = rows.map(r => {
    const d = new Date(r.t * 1000);
    return long ? d.toLocaleDateString([], { month: "short", day: "numeric" })
      : mid ? d.toLocaleString([], { weekday: "short", hour: "numeric" })
        : d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  });
  const col = (k) => rows.map(r => r[k]);
  chart("chTemp", "line", labels, [line(`Temp ${u.temp}`, col("temp"), "#ff9f43"), line(`Dew point ${u.temp}`, col("dew"), "#4cc2ff")]);
  chart("chWind", "line", labels, [line(`Avg ${u.wind}`, col("wind_avg"), "#3fd68f", true), line(`Gust ${u.wind}`, col("wind_gust"), "#ffd166")]);
  chart("chPress", "line", labels, [line(`Pressure ${u.pressure}`, col("pressure"), "#4cc2ff")]);
  let acc = 0;
  const cum = rows.map(r => { acc += r.rain || 0; return +acc.toFixed(3); });
  chart("chRain", "bar", labels, [
    { type: "bar", label: `Rain per period ${u.rain}`, data: col("rain"), backgroundColor: "#4cc2ff99", yAxisID: "y" },
    Object.assign(line(`Accumulated ${u.rain}`, cum, "#8f7bff"), { type: "line", yAxisID: "y1" })
  ], baseOpts({ scales: { x: { ticks: { color: tickColor, maxTicksLimit: 8, maxRotation: 0 }, grid: { color: gridColor } }, y: { ticks: { color: tickColor }, grid: { color: gridColor }, beginAtZero: true }, y1: { position: "right", ticks: { color: tickColor }, grid: { display: false }, beginAtZero: true } } }));
  chart("chHum", "line", labels, [line("Humidity %", col("humidity"), "#8f7bff", true)]);
  chart("chSolar", "line", labels, [
    Object.assign(line("Solar W/m²", col("solar"), "#ffd166", true), { yAxisID: "y" }),
    Object.assign(line("UV index", col("uv"), "#ff5d6c"), { yAxisID: "y1" })
  ], baseOpts({ scales: { x: { ticks: { color: tickColor, maxTicksLimit: 8, maxRotation: 0 }, grid: { color: gridColor } }, y: { ticks: { color: tickColor }, grid: { color: gridColor }, beginAtZero: true }, y1: { position: "right", ticks: { color: tickColor }, grid: { display: false }, beginAtZero: true } } }));
  chart("chDir", "scatter", labels, [{ label: "Direction °", data: rows.map((r, i) => ({ x: i, y: r.wind_dir })), backgroundColor: "#3fd68f", pointRadius: 2 }],
    baseOpts({ scales: { x: { type: "linear", ticks: { color: tickColor, maxTicksLimit: 8, callback: (v) => labels[Math.round(v)] || "" }, grid: { color: gridColor } }, y: { min: 0, max: 360, ticks: { color: tickColor, stepSize: 90, callback: (v) => ({ 0: "N", 90: "E", 180: "S", 270: "W", 360: "N" })[v] }, grid: { color: gridColor } } } }));
  chart("chStrikes", "bar", labels, [{ label: "Strikes", data: col("strikes"), backgroundColor: "#ffd166aa" }]);
  // CSV export
  const header = ["time", ...Object.keys(rows[0] || {}).filter(k => k !== "t")];
  const csv = [header.join(",")].concat(rows.map(r => [new Date(r.t * 1000).toISOString(), ...header.slice(1).map(k => r[k] ?? "")].join(","))).join("\n");
  const a = $("csvBtn");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `tempest_${currentRange}.csv`;
}
$("rangeSeg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  currentRange = b.dataset.r;
  $("rangeSeg").querySelectorAll("button").forEach(x => x.classList.toggle("active", x === b));
  loadHistory();
});

// ------------------------------------------------------------ reports
let repKind = "month";
(function initReportPickers() {
  const now = new Date();
  for (let y = now.getFullYear(); y >= now.getFullYear() - 10; y--) $("repYear").add(new Option(y, y));
  for (let m = 1; m <= 12; m++) $("repMonth").add(new Option(new Date(2000, m - 1, 1).toLocaleString([], { month: "long" }), m));
  $("repMonth").value = now.getMonth() + 1;
  ["repYear", "repMonth"].forEach(id => $(id).addEventListener("change", loadReport));
  $("repSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    repKind = b.dataset.k;
    $("repSeg").querySelectorAll("button").forEach(x => x.classList.toggle("active", x === b));
    $("repMonth").classList.toggle("hidden", repKind === "year");
    loadReport();
  });
  $("repPrint").addEventListener("click", () => window.print());
})();
async function loadReport() {
  const y = $("repYear").value, m = $("repMonth").value;
  if (repKind === "month") {
    const r = await (await api(`/api/report/month?year=${y}&month=${m}`)).json();
    const u = r.units;
    const title = new Date(y, m - 1, 1).toLocaleString([], { month: "long", year: "numeric" });
    const rows = r.days.map(d => d.n ? `<tr><td>${d.date.slice(8)}</td><td>${fmt(d.temp_avg)}</td><td>${fmt(d.temp_high)}</td><td>${tStr(d.temp_high_time)}</td><td>${fmt(d.temp_low)}</td><td>${tStr(d.temp_low_time)}</td><td>${fmt(d.rain)}</td><td>${fmt(d.wind_avg)}</td><td>${fmt(d.gust)}</td><td>${tStr(d.gust_time)}</td><td>${fmt(d.humidity_low)}–${fmt(d.humidity_high)}</td><td>${fmt(d.pressure_low)}–${fmt(d.pressure_high)}</td><td>${fmt(d.uv)}</td><td>${d.strikes}</td></tr>`
      : `<tr><td>${d.date.slice(8)}</td><td colspan="13" class="muted" style="text-align:left">no data</td></tr>`).join("");
    const t = r.total;
    $("reportBody").innerHTML = `<h3>Climatological summary · ${title} · ${lastSnap?.station || ""}</h3>
      <table class="tbl"><thead><tr><th>Day</th><th>Mean ${u.temp}</th><th>High</th><th>Time</th><th>Low</th><th>Time</th><th>Rain ${u.rain}</th><th>Avg wind ${u.wind}</th><th>High gust</th><th>Time</th><th>Humidity %</th><th>Pressure ${u.pressure}</th><th>UV</th><th>Strikes</th></tr></thead>
      <tbody>${rows}</tbody>
      <tfoot><tr><td>Month</td><td>${fmt(t.temp_avg)}</td><td>${fmt(t.temp_high)}</td><td>${dtStr(t.temp_high_time)}</td><td>${fmt(t.temp_low)}</td><td>${dtStr(t.temp_low_time)}</td><td>${fmt(t.rain)}</td><td>${fmt(t.wind_avg)}</td><td>${fmt(t.gust)}</td><td>${dtStr(t.gust_time)}</td><td>${fmt(t.humidity_low)}–${fmt(t.humidity_high)}</td><td>${fmt(t.pressure_low)}–${fmt(t.pressure_high)}</td><td>${fmt(t.uv)}</td><td>${t.strikes}</td></tr></tfoot></table>`;
  } else {
    const r = await (await api(`/api/report/year?year=${y}`)).json();
    const u = r.units;
    const rows = r.months.map(d => `<tr><td>${new Date(2000, d.month - 1, 1).toLocaleString([], { month: "short" })}</td>${d.n ? `<td>${fmt(d.temp_avg)}</td><td>${fmt(d.temp_high)}</td><td>${dtStr(d.temp_high_time)}</td><td>${fmt(d.temp_low)}</td><td>${dtStr(d.temp_low_time)}</td><td>${fmt(d.rain)}</td><td>${fmt(d.wind_avg)}</td><td>${fmt(d.gust)}</td><td>${dtStr(d.gust_time)}</td><td>${d.strikes}</td>` : `<td colspan="10" class="muted" style="text-align:left">no data</td>`}</tr>`).join("");
    const t = r.total;
    $("reportBody").innerHTML = `<h3>Annual summary · ${y} · ${lastSnap?.station || ""}</h3>
      <table class="tbl"><thead><tr><th>Month</th><th>Mean ${u.temp}</th><th>High</th><th>Date</th><th>Low</th><th>Date</th><th>Rain ${u.rain}</th><th>Avg wind ${u.wind}</th><th>High gust</th><th>Date</th><th>Strikes</th></tr></thead>
      <tbody>${rows}</tbody><tfoot><tr><td>Year</td><td>${fmt(t.temp_avg)}</td><td>${fmt(t.temp_high)}</td><td>${dtStr(t.temp_high_time)}</td><td>${fmt(t.temp_low)}</td><td>${dtStr(t.temp_low_time)}</td><td>${fmt(t.rain)}</td><td>${fmt(t.wind_avg)}</td><td>${fmt(t.gust)}</td><td>${dtStr(t.gust_time)}</td><td>${t.strikes}</td></tr></tfoot></table>`;
  }
}

// ------------------------------------------------------------ events
async function loadEvents() {
  const ev = await (await api("/api/events")).json();
  const names = { strike: "⚡ Lightning", rain_start: "🌧 Rain started", alert: "⚠ Alert", feed_error: "⛔ Feed error" };
  $("eventsTbl").querySelector("tbody").innerHTML = ev.map(e => `<tr><td>${dtStr(e.time)}</td><td>${names[e.kind] || e.kind}</td><td>${esc(e.detail)}</td></tr>`).join("")
    || `<tr><td colspan="3" class="muted">Nothing yet.</td></tr>`;
}

// ------------------------------------------------------------ settings
let settingsData = null;
const getPath = (o, p) => p.split(".").reduce((a, k) => a?.[k], o);
const setPath = (o, p, v) => { const ks = p.split("."); let a = o; ks.slice(0, -1).forEach(k => a = a[k] ??= {}); a[ks.at(-1)] = v; };
async function loadSettings() {
  settingsData = await (await api("/api/settings")).json();
  loadSettingsStatus();
  $("settingsForm").querySelectorAll("[name]").forEach(el => {
    const v = getPath(settingsData, el.name);
    if (el.type === "checkbox") el.checked = !!v; else el.value = v ?? "";
  });
}
async function saveSettings(extra) {
  const out = JSON.parse(JSON.stringify(settingsData || await (await api("/api/settings")).json()));
  if (!extra) {
    $("settingsForm").querySelectorAll("[name]").forEach(el => {
      let v = el.type === "checkbox" ? el.checked : el.value;
      if (el.type === "number") v = v === "" ? null : Number(v);
      setPath(out, el.name, v);
    });
  } else Object.assign(out, extra);
  const r = await (await api("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(out) })).json();
  settingsData = await (await api("/api/settings")).json();
  return r;
}
$("settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await saveSettings();
  setText("saveMsg", r.restart_needed ? "Saved. Restart the app for network changes to take effect." : "Saved.");
  setText("stationName", settingsData.station.name);
  refreshCurrent(); loadForecast(); loadSparks();
  setTimeout(() => setText("saveMsg", ""), 6000);
});

// ------------------------------------------------------------ web feeds
let feedsData = [], tplFile = null;
const INTERVALS = [5, 10, 15, 20, 30, 60, 120, 240, 360, 720, 1440];
async function loadWd() {
  const f = $("wdForm");
  f.querySelectorAll("[name]").forEach(el => {
    const v = getPath(settingsData, el.name);
    if (el.type === "checkbox") el.checked = v === undefined ? (el.name.includes("upload_") || el.name.endsWith("passive")) : !!v;
    else el.value = v ?? (el.name.endsWith("port") ? 21 : el.name.endsWith("realtime_seconds") ? 30 : el.name.endsWith("standard_minutes") ? 5 : "");
  });
  try {
    const st = await (await api("/api/wd/status")).json();
    const line = (k, label) => {
      const s = st.state[k] || {};
      const files = (s.files || []).map(n => `<a href="/api/wd/preview/${encodeURIComponent(n)}" target="_blank">${esc(n)}</a>`).join("");
      return `<div><b>${label}:</b> ${s.last_ok ? `<span class="ok">✔ ${dtStr(s.last_ok)}</span>` : "<span class='muted'>not yet</span>"} ${s.last_error ? `<span class="bad">✖ ${esc(s.last_error)}</span>` : ""}<div class="wd-files">${files}</div></div>`;
    };
    $("wdStatus").innerHTML = line("realtime", "Live") + line("standard", "Regular") + line("daily", "Daily") +
      "";
  } catch (e) { }
}
$("wdForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = JSON.parse(JSON.stringify(settingsData));
  $("wdForm").querySelectorAll("[name]").forEach(el => {
    let v = el.type === "checkbox" ? el.checked : el.value;
    if (el.type === "number" || el.tagName === "SELECT") v = Number(v);
    setPath(out, el.name, v);
  });
  await saveSettings({ wd: out.wd });
  loadWd();
});
document.querySelectorAll("[data-wd]").forEach(b => b.addEventListener("click", async () => {
  const old = b.textContent; b.textContent = "Working…";
  const r = await (await api("/api/wd/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: b.dataset.wd }) })).json();
  b.textContent = old; alertMsg((r.ok ? "✔ " : "✖ ") + r.message); loadWd();
}));
async function loadFeeds() {
  settingsData = await (await api("/api/settings")).json();
  loadWd();
  feedsData = settingsData.feeds || [];
  renderFeeds();
  loadTags();
  if (!tplFile && feedsData[0]) openTemplate(feedsData[0].template);
}
async function renderFeeds() {
  const st = await (await api("/api/feeds/status")).json();
  $("feedList").innerHTML = feedsData.length ? "" : `<p class="muted">No feeds yet. Click “Add feed”.</p>`;
  feedsData.forEach((f, i) => {
    f.transport = f.transport || {};
    const s = st[f.name] || {};
    const mins = Math.round((f.interval_seconds || 300) / 60);
    const div = document.createElement("div");
    div.className = "feed";
    div.innerHTML = `
      <label class="chk"><input type="checkbox" data-k="enabled" ${f.enabled ? "checked" : ""}> <b>Enabled</b></label>
      <div class="two"><label>Feed name<input data-k="name" value="${esc(f.name)}"></label>
      <label>Upload every<select data-k="interval">${INTERVALS.map(m => `<option value="${m}" ${m === mins ? "selected" : ""}>${m < 60 ? m + " min" : (m / 60) + " hr"}</option>`).join("")}</select></label></div>
      <div class="two"><label>Template file<input data-k="template" value="${esc(f.template)}"></label>
      <label>Remote file name<input data-k="output_name" value="${esc(f.output_name)}"></label></div>
      <div class="two"><label>FTP server<input data-k="t.host" value="${esc(f.transport.host)}"></label>
      <label>Port<input data-k="t.port" type="number" value="${f.transport.port || 21}"></label></div>
      <div class="two"><label>Username<input data-k="t.username" value="${esc(f.transport.username)}"></label>
      <label>Password<input data-k="t.password" type="password" value="${esc(f.transport.password)}"></label></div>
      <label>Remote folder<input data-k="t.remote_dir" value="${esc(f.transport.remote_dir)}" placeholder="/public_html/weather"></label>
      <div class="two"><label class="chk"><input type="checkbox" data-k="t.passive" ${f.transport.passive !== false ? "checked" : ""}> Passive mode</label>
      <label class="chk"><input type="checkbox" data-k="t.tls" ${f.transport.tls ? "checked" : ""}> Secure (FTPS)</label></div>
      <div class="fstatus">${s.last_ok ? `<span class="ok">✔ Last upload ${dtStr(s.last_ok)}</span>` : ""} ${s.last_error ? `<span class="bad">✖ ${esc(s.last_error)}</span>` : ""}</div>
      <div class="row-btns"><button class="btn small" data-act="save">Save</button><button class="btn ghost small" data-act="run">Upload now</button><button class="btn ghost small" data-act="edit">Edit template</button><button class="btn danger small" data-act="del">Delete</button></div>`;
    div.addEventListener("click", async (e) => {
      const act = e.target.dataset?.act; if (!act) return;
      e.preventDefault();
      collect(div, f);
      if (act === "del") { if (!confirm(`Delete feed "${f.name}"?`)) return; feedsData.splice(i, 1); await saveSettings({ feeds: feedsData }); return loadFeeds(); }
      await saveSettings({ feeds: feedsData });
      if (act === "run") { e.target.textContent = "Uploading…"; const r = await (await api("/api/feeds/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: f.name }) })).json(); alertMsg(r.ok ? "Upload OK: " + r.message : "Upload failed: " + r.message); }
      if (act === "edit") openTemplate(f.template);
      loadFeeds();
    });
    $("feedList").appendChild(div);
  });
}
function collect(div, f) {
  div.querySelectorAll("[data-k]").forEach(el => {
    const k = el.dataset.k, v = el.type === "checkbox" ? el.checked : el.value;
    if (k === "interval") f.interval_seconds = Number(v) * 60;
    else if (k.startsWith("t.")) f.transport[k.slice(2)] = el.type === "number" ? Number(v) : v;
    else f[k] = v;
  });
  f.transport.type = "ftp";
}
function alertMsg(m) { alert(m); }
$("addFeed").addEventListener("click", async () => {
  const n = feedsData.length + 1;
  feedsData.push({ name: `Website feed ${n}`, enabled: false, template: `feed${n}.txt`, output_name: `weather${n}.txt`, interval_seconds: 300, missing: "--", transport: { type: "ftp", port: 21, passive: true } });
  await saveSettings({ feeds: feedsData });
  loadFeeds();
});
async function openTemplate(name) {
  if (!name) return;
  tplFile = name;
  setText("tplName", "· " + name);
  $("tplText").value = await (await api("/api/feeds/template?file=" + encodeURIComponent(name))).text();
}
$("tplSave").addEventListener("click", async () => {
  if (!tplFile) return alertMsg("Pick a feed's template first (Edit template).");
  await api("/api/feeds/template?file=" + encodeURIComponent(tplFile), { method: "POST", body: $("tplText").value });
  $("tplSave").textContent = "Saved ✔"; setTimeout(() => $("tplSave").textContent = "Save template", 2000);
});
$("tplPreview").addEventListener("click", async () => {
  $("tplOut").textContent = await (await api("/api/feeds/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ template: $("tplText").value }) })).text();
});
async function loadTags() {
  const t = await (await api("/api/tags")).json();
  $("tagList").innerHTML = Object.entries(t).map(([k, v]) => `<div data-tag="${esc(k)}"><b>${esc(k)}</b><span>${esc(v)}</span></div>`).join("");
  $("tagList").onclick = (e) => {
    const d = e.target.closest("[data-tag]"); if (!d) return;
    const ta = $("tplText"), ins = `{{${d.dataset.tag}}}`;
    ta.setRangeText(ins, ta.selectionStart, ta.selectionEnd, "end"); ta.focus();
  };
}

// ------------------------------------------------------------ boot
setInterval(() => { $("clock").textContent = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" }); }, 1000);
setInterval(async () => { try { renderStatus(await (await api("/api/status")).json()); } catch (e) { } }, 15000);
setInterval(loadSparks, 10 * 60 * 1000);
setInterval(loadForecast, 15 * 60 * 1000);
refreshCurrent(); loadSparks(); loadForecast(); connectStream();

// ------------------------------------------------------------ import
async function pollImport() {
  const st = await (await api("/api/import/status")).json();
  $("impStatus").innerHTML = st.error ? `<span class="bad">✖ ${esc(st.error)}</span>`
    : `${esc(st.message || "")} ${st.running ? `(${st.done}/${st.total})` : ""}`;
  if (st.running) setTimeout(pollImport, 1500);
}
$("impWd").addEventListener("click", async () => {
  const r = await fetch("/api/import/wd", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ folder: $("impFolder").value, since: $("impSince").value }) });
  const j = await r.json(); if (!j.ok) return alertMsg(j.message); pollImport();
});
$("impCloud").addEventListener("click", async () => {
  const r = await fetch("/api/import/cloud", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ start: $("cloudStart").value }) });
  const j = await r.json(); if (!j.ok) return alertMsg(j.message || "Failed"); pollImport();
});

// ------------------------------------------------------------ weather networks
const NET_INTERVALS = [[5, "5 sec"], [10, "10 sec"], [15, "15 sec"], [60, "1 min"], [120, "2 min"], [300, "5 min"], [600, "10 min"], [900, "15 min"], [1800, "30 min"], [3600, "1 hr"]];
let netTimer = null;
async function loadNetworks() {
  settingsData = await (await api("/api/settings")).json();
  const list = await (await api("/api/services")).json();
  const box = $("netList");
  box.innerHTML = "";
  list.forEach(svc => {
    const c = (settingsData.services || {})[svc.key] || {};
    const st = svc.state || {};
    const div = document.createElement("div");
    div.className = "card net" + (c.enabled ? " on" : "");
    const opts = NET_INTERVALS.filter(([v]) => v >= svc.min_interval || (svc.key === "wu" && v >= 5))
      .map(([v, l]) => `<option value="${v}" ${Number(c.interval || svc.interval) === v ? "selected" : ""}>${l}</option>`).join("");
    div.innerHTML = `
      <div class="label">${esc(svc.name)} ${svc.url ? `<a href="${esc(svc.url)}" target="_blank">site ↗</a>` : ""}</div>
      ${svc.help ? `<p class="help">${esc(svc.help)}</p>` : ""}
      <label class="chk"><input type="checkbox" data-f="enabled" ${c.enabled ? "checked" : ""}> <b>Send to ${esc(svc.name)}</b></label>
      ${svc.fields.map(f => `<label>${esc(f.label)}<input data-f="${f.key}" ${f.secret ? 'type="password"' : ""} value="${esc(c[f.key] ?? "")}" placeholder="${esc(f.placeholder || "")}"></label>`).join("")}
      ${svc.extra.map(x => `<label class="chk"><input type="checkbox" data-f="${x.key}" ${c[x.key] ? "checked" : ""}> ${esc(x.label)}</label>`).join("")}
      <label>Send every<select data-f="interval">${opts}</select></label>
      <div class="fstatus">${st.last_ok ? `<span class="ok">✔ ${dtStr(st.last_ok)}</span>` : ""} ${st.last_error ? `<span class="bad">✖ ${esc(st.last_error)}</span>` : ""}
        ${st.reply && !st.last_error ? `<span class="reply">${esc(st.reply)}</span>` : ""}</div>
      <div class="row-btns"><button class="btn small" data-act="save">Save</button><button class="btn ghost small" data-act="send">Save &amp; send now</button></div>`;
    div.addEventListener("click", async (e) => {
      const act = e.target.dataset?.act; if (!act) return;
      const conf = Object.assign({}, c);
      div.querySelectorAll("[data-f]").forEach(el => {
        conf[el.dataset.f] = el.type === "checkbox" ? el.checked : (el.tagName === "SELECT" ? Number(el.value) : el.value.trim());
      });
      const services = Object.assign({}, settingsData.services || {}, { [svc.key]: conf });
      await saveSettings({ services });
      if (act === "send") {
        e.target.textContent = "Sending…";
        const r = await (await api("/api/services/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: svc.key }) })).json();
        alertMsg((r.ok ? "✔ Sent. Reply: " : "✖ ") + r.message);
      }
      loadNetworks();
    });
    box.appendChild(div);
  });
  clearTimeout(netTimer);
  netTimer = setTimeout(() => { if ($("tab-networks").classList.contains("active")) refreshNetStatus(); }, 30000);
}
async function refreshNetStatus() {
  // light refresh: reload only if nobody is typing in a field
  if (!document.activeElement || !$("netList").contains(document.activeElement)) loadNetworks();
  else netTimer = setTimeout(refreshNetStatus, 30000);
}

// ------------------------------------------------------------ NWS warnings
let nwsOpen = null;
function renderNws(d) {
  const bar = $("nwsBar");
  const list = (d && d.alerts) || [];
  if (!list.length) { bar.classList.add("hidden"); bar.innerHTML = ""; return; }
  const when = (iso) => iso ? new Date(iso).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "";
  bar.innerHTML = list.map((a, i) => `
    <div class="nws-item ${esc(a.severity)}" data-i="${i}"><b>⚠ ${esc(a.event)}</b><span class="nws-head">${esc(a.ends ? "until " + when(a.ends) : "")} · ${esc(a.severity)}</span></div>
    ${nwsOpen === a.id ? `<div class="nws-detail"><span class="muted">${esc(a.sender)} · ${esc(a.area)}</span><b>${esc(a.headline)}</b>\n\n${esc(a.description)}${a.instruction ? "\n\n" + esc(a.instruction) : ""}</div>` : ""}`).join("");
  bar.classList.remove("hidden");
  bar.querySelectorAll(".nws-item").forEach(el => el.addEventListener("click", () => {
    const a = list[+el.dataset.i]; nwsOpen = nwsOpen === a.id ? null : a.id; renderNws(d);
  }));
}
async function loadNws() { try { renderNws(await (await api("/api/nws")).json()); } catch (e) { } }
setInterval(loadNws, 5 * 60 * 1000);
loadNws();

// ------------------------------------------------------------ settings status lines
async function loadSettingsStatus() {
  try {
    const n = await (await api("/api/nws")).json();
    setHtml("nwsStatus", !n.enabled ? '<span class="muted">Off, or latitude/longitude not set yet.</span>'
      : n.error ? `<span class="bad">✖ ${esc(n.error)}</span>`
      : `<span class="ok">✔ ${n.alerts.length ? n.alerts.length + " active" : "No active warnings"}</span> <span class="muted">checked ${n.updated ? tStr(n.updated) : "--"}</span>`);
    const s = await (await api("/api/sync/status")).json();
    let txt;
    if (!s.active) txt = '<span class="muted">Off, or Station ID / token not set.</span>';
    else if (s.error) txt = `<span class="bad">✖ ${esc(s.error)}</span>`;
    else txt = `<span class="ok">✔</span> ` + (s.backfill_done ? `History complete${s.station_since ? " back to " + s.station_since : ""}.`
      : `Working back… now at ${s.back_to || "today"}${s.station_since ? " (station registered " + s.station_since + ")" : ""}.`)
      + ` <span class="muted">Gaps checked ${s.last_catchup ? tStr(s.last_catchup) : "--"}; ${s.filled_recent + s.filled_backfill} minutes added this session.</span>`;
    setHtml("syncStatus", txt);
  } catch (e) { }
}
const setHtml = (id, h) => { const e = $(id); if (e) e.innerHTML = h; };
$("pushTest").addEventListener("click", async () => {
  await saveSettings();
  setHtml("pushStatus", "Sending…");
  const r = await (await api("/api/push/test", { method: "POST" })).json();
  setHtml("pushStatus", r.ok ? `<span class="ok">✔ Sent. ${esc(r.message)}</span>` : `<span class="bad">✖ ${esc(r.message)}</span>`);
});
