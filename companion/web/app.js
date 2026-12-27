"use strict";

const $ = (id) => document.getElementById(id);
const css = getComputedStyle(document.documentElement);
const color = (name) => css.getPropertyValue(`--${name}`).trim();
const C = Object.fromEntries(
  ["paper", "surface", "ink", "slate", "muted", "border", "navy", "protected", "warning", "warning-text", "risk"].map(
    (n) => [n, color(n)],
  ),
);
const SANS = '"Geist", "Inter", ui-sans-serif, system-ui, sans-serif';
const MONO = '"Geist Mono", "JetBrains Mono", ui-monospace, monospace';

const PLOT_SECONDS = 12;
const TRAIL_SECONDS = 6;
const EDGE_MARGIN = 8; // mm, keeps the whole ball on the plate
const TILT_SCALE = 3;
const GAINS = [
  { key: "P", label: "Kp", max: 0.2, step: 0.001, digits: 3 },
  { key: "I", label: "Ki", max: 0.02, step: 0.0005, digits: 4 },
  { key: "D", label: "Kd", max: 0.1, step: 0.001, digits: 3 },
];

// Row layout from the server: t, x, y, set x, set y, pitch, roll, ball, servo 1-3
const T = 0, X = 1, Y = 2, SX = 3, SY = 4, PITCH = 5, ROLL = 6, BALL = 7, SERVO = 8;

let socket, plate, state, version;
let rows = [];

// Playback clock: rows are drawn slightly late so there is always a newer one to
// interpolate toward. That turns 20-50 Hz telemetry into smooth 60 fps motion.
let clockOffset = null;
let receivedAt = 0;
let delay = 0.08;

function send(op, fields = {}) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ op, ...fields }));
}

function open() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onmessage = (event) => {
    const m = JSON.parse(event.data);
    if (m.plate) {
      plate = m.plate;
      restart(m.state.version);
    }
    if (m.version !== undefined && m.version !== version) restart(m.version);
    if (m.rows) receive(m.rows);
    if (m.state) {
      if (m.state.version !== version) restart(m.state.version);
      showState(m.state);
    }
  };
  socket.onclose = () => {
    note("Dashboard server stopped. Reconnecting", true);
    setTimeout(open, 1000);
  };
}

function restart(v) {
  version = v;
  rows = [];
  clockOffset = null;
}

function receive(fresh) {
  if (!fresh.length) return;
  receivedAt = performance.now();
  rows.push(...fresh);
  const newest = rows.at(-1)[T];
  const offset = newest - performance.now() / 1000;
  // Follow the source clock gently; jump only after a real gap.
  if (clockOffset === null || Math.abs(offset - clockOffset) > 0.5) clockOffset = offset;
  else clockOffset += (offset - clockOffset) * 0.02;
  if (rows.length > 4) {
    const spacing = (newest - rows.at(-5)[T]) / 4;
    delay += (Math.min(0.2, 0.05 + 1.5 * spacing) - delay) * 0.05;
  }
  let stale = 0;
  while (rows[stale][T] < newest - PLOT_SECONDS - 1) stale++;
  if (stale > 200) rows.splice(0, stale);
}

function playhead() {
  return clockOffset === null ? 0 : Math.min(performance.now() / 1000 + clockOffset - delay, rows.at(-1)[T]);
}

/** Row values at time t, linearly interpolated. */
function sampleAt(t) {
  let i = rows.length - 1;
  while (i > 0 && rows[i - 1][T] > t) i--;
  const b = rows[i], a = rows[i - 1] ?? b;
  const f = b[T] > a[T] ? Math.max(0, Math.min(1, (t - a[T]) / (b[T] - a[T]))) : 1;
  const mixed = a.map((v, k) => v + (b[k] - v) * f);
  mixed[SX] = a[SX];
  mixed[SY] = a[SY];
  mixed[BALL] = a[BALL];
  return mixed;
}

// Drawing helpers

function surface(id) {
  const canvas = $(id);
  const ratio = devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
  }
  const g = canvas.getContext("2d");
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  g.clearRect(0, 0, w, h);
  return { g, w, h, rem: parseFloat(css.fontSize) };
}

function line(g, points, stroke, width) {
  g.beginPath();
  points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.strokeStyle = stroke;
  g.lineWidth = width;
  g.stroke();
}

function plateView(w, h, rem) {
  const pad = 1.6 * rem;
  const scale = Math.min((w - 2 * pad) / plate.width, (h - 2 * pad) / plate.height);
  return { scale, px: (x) => w / 2 + x * scale, py: (y) => h / 2 - y * scale };
}

function drawPlate(now, s, message) {
  const { g, w, h, rem } = surface("plate");
  const { scale, px, py } = plateView(w, h, rem);
  const hw = plate.width / 2, hh = plate.height / 2;

  g.fillStyle = C.paper;
  g.fillRect(0, 0, w, h);
  g.strokeStyle = "rgba(15, 23, 42, 0.045)";
  g.lineWidth = 1;
  for (let x = 0; x <= w; x += 48) line(g, [[x + 0.5, 0], [x + 0.5, h]], "rgba(15, 23, 42, 0.045)", 1);
  for (let y = 0; y <= h; y += 48) line(g, [[0, y + 0.5], [w, y + 0.5]], "rgba(15, 23, 42, 0.045)", 1);

  const outline = new Path2D();
  outline.rect(px(-hw), py(hh), plate.width * scale, plate.height * scale);
  g.fillStyle = C.surface;
  g.fill(outline);
  g.save();
  g.clip(outline);
  for (let x = -70; x <= 70; x += 10) {
    line(g, [[px(x), py(hh)], [px(x), py(-hh)]], x ? "rgba(15, 23, 42, 0.06)" : "rgba(15, 23, 42, 0.18)", x ? 1 : 1.25);
  }
  for (let y = -40; y <= 40; y += 10) {
    line(g, [[px(-hw), py(y)], [px(hw), py(y)]], y ? "rgba(15, 23, 42, 0.06)" : "rgba(15, 23, 42, 0.18)", y ? 1 : 1.25);
  }
  g.restore();
  g.strokeStyle = C.ink;
  g.lineWidth = 1.25;
  g.stroke(outline);

  // Ruler ticks just outside the plate edge
  g.strokeStyle = C.slate;
  g.lineWidth = 1;
  for (let x = -70; x <= 70; x += 10) {
    const tick = x % 30 === 0 ? 0.42 * rem : 0.24 * rem;
    line(g, [[px(x), py(-hh)], [px(x), py(-hh) + tick]], C.slate, 1);
  }
  for (let y = -40; y <= 40; y += 10) {
    const tick = y % 30 === 0 ? 0.42 * rem : 0.24 * rem;
    line(g, [[px(-hw) - tick, py(y)], [px(-hw), py(y)]], C.slate, 1);
  }

  g.fillStyle = C.muted;
  g.font = `${0.78 * rem}px ${MONO}`;
  g.textAlign = "center";
  g.textBaseline = "top";
  for (const x of [-60, -30, 0, 30, 60]) g.fillText(String(x), px(x), py(-hh) + 0.5 * rem);
  g.textAlign = "right";
  g.textBaseline = "middle";
  for (const y of [-30, 0, 30]) g.fillText(String(y), px(-hw) - 0.55 * rem, py(y));
  if (message) {
    g.font = `500 ${1.15 * rem}px ${SANS}`;
    g.textAlign = "center";
    g.fillStyle = C.ink;
    g.fillText(message, px(0), py(22));
  }
  if (!s) return;

  // Tapered navy path, oldest samples thinnest
  const trail = rows.filter((q) => q[T] > now - TRAIL_SECONDS && q[T] < now);
  if (s[BALL]) trail.push(s);
  g.lineCap = "round";
  g.lineJoin = "round";
  for (let i = 1; i < trail.length; i++) {
    const a = trail[i - 1], b = trail[i];
    if (!a[BALL] || !b[BALL] || Math.hypot(b[X] - a[X], b[Y] - a[Y]) > 20) continue;
    const age = 1 - (now - b[T]) / TRAIL_SECONDS;
    g.globalAlpha = 0.18 + 0.72 * age;
    line(g, [[px(a[X]), py(a[Y])], [px(b[X]), py(b[Y])]], C.navy, (0.08 + 0.22 * age) * rem);
  }
  g.globalAlpha = 1;
  g.lineCap = "butt";

  if (s[BALL]) {
    const bx = px(s[X]), by = py(s[Y]), br = 5 * scale;
    const body = g.createRadialGradient(bx - br * 0.38, by - br * 0.42, br * 0.08, bx, by, br);
    body.addColorStop(0, "#f7f8fa");
    body.addColorStop(0.28, "#d5dbe3");
    body.addColorStop(0.62, "#8b95a3");
    body.addColorStop(1, "#4b5563");
    g.fillStyle = body;
    g.beginPath();
    g.arc(bx, by, br, 0, 2 * Math.PI);
    g.fill();
    g.strokeStyle = "#334155";
    g.lineWidth = 1;
    g.stroke();
    g.beginPath();
    g.ellipse(bx - br * 0.32, by - br * 0.36, br * 0.22, br * 0.12, -0.6, 0, 2 * Math.PI);
    g.fillStyle = "rgba(255,255,255,0.72)";
    g.fill();

    // Downhill arrow: positive pitch lowers +X, positive roll raises +Y
    const dx = s[PITCH] * 14, dy = -s[ROLL] * 14, length = Math.hypot(dx, dy);
    if (length > 2.5) {
      const ux = dx / length, uy = dy / length;
      const x0 = bx + ux * br * 1.45, y0 = by - uy * br * 1.45;
      const x1 = x0 + dx * scale * 0.55, y1 = y0 - dy * scale * 0.55, head = 0.48 * rem;
      line(g, [[x0, y0], [x1, y1]], C.navy, 1.25);
      line(g, [[x1 - (ux - uy * 0.7) * head, y1 + (uy + ux * 0.7) * head], [x1, y1], [x1 - (ux + uy * 0.7) * head, y1 + (uy - ux * 0.7) * head]], C.navy, 1.25);
    }
  }

  const controlled = state.mode === "PID" || state.mode === "CIRCLE";
  g.globalAlpha = controlled ? 1 : 0.4;
  const cx = px(s[SX]), cy = py(s[SY]), arm = 1.35 * rem, gap = 0.42 * rem;
  line(g, [[cx - arm, cy], [cx - gap, cy]], C.protected, 1.25);
  line(g, [[cx + gap, cy], [cx + arm, cy]], C.protected, 1.25);
  line(g, [[cx, cy - arm], [cx, cy - gap]], C.protected, 1.25);
  line(g, [[cx, cy + gap], [cx, cy + arm]], C.protected, 1.25);
  g.beginPath();
  g.arc(cx, cy, 0.22 * rem, 0, 2 * Math.PI);
  g.strokeStyle = C.protected;
  g.lineWidth = 1.25;
  g.stroke();
  g.globalAlpha = 1;
}

function drawPlot(id, now, value, target, limit) {
  const { g, w, h, rem } = surface(id);
  const left = 2.7 * rem, right = w - 0.35 * rem, top = 0.45 * rem, bottom = h - 1.45 * rem;
  const x = (t) => right - ((now - t) / PLOT_SECONDS) * (right - left);
  const y = (v) => top + ((limit - v) / (2 * limit)) * (bottom - top);
  g.font = `${0.78 * rem}px ${MONO}`;
  g.fillStyle = C.muted;
  g.textBaseline = "middle";
  g.textAlign = "right";
  const grid = limit > 60 ? [-60, -30, 0, 30, 60] : [-40, -20, 0, 20, 40];
  for (const v of grid) {
    line(g, [[left, y(v)], [right, y(v)]], v ? "rgba(15, 23, 42, 0.06)" : "rgba(15, 23, 42, 0.18)", 1);
    g.fillText(String(v), left - 0.45 * rem, y(v));
  }
  line(g, [[left, top], [left, bottom]], C.border, 1);
  line(g, [[left, bottom], [right, bottom]], C.border, 1);
  g.textAlign = "center";
  g.textBaseline = "bottom";
  for (let ago = 0; ago <= PLOT_SECONDS; ago += 3) {
    g.textAlign = ago ? (ago === PLOT_SECONDS ? "left" : "center") : "right";
    g.fillText(ago ? `-${ago} s` : "now", x(now - ago), h);
  }

  g.save();
  g.beginPath();
  g.rect(left, 0, right - left, bottom + 2);
  g.clip();
  const seen = rows.filter((q) => q[T] <= now && q[T] > now - PLOT_SECONDS - 0.3);
  const steps = [];
  seen.forEach((q, i) => {
    if (i && q[target] !== seen[i - 1][target]) steps.push([x(q[T]), y(seen[i - 1][target])]);
    steps.push([x(q[T]), y(q[target])]);
  });
  g.setLineDash([4, 3]);
  line(g, steps, C.protected, 1.25);
  g.setLineDash([]);
  g.lineJoin = "round";
  let run = [];
  for (const q of seen) {
    if (q[BALL]) run.push([x(q[T]), y(q[value])]);
    else if (run.length) { line(g, run, C.navy, 1.6); run = []; }
  }
  line(g, run, C.navy, 1.6);
  g.restore();
}

/** Three-quarter view of the plate and its three legs, seen from the -Y side. */
function drawAttitude(s) {
  const { g, w, h, rem } = surface("attitude");
  const yaw = -0.3, lift = 0.4;
  const scale = Math.min(w / 220, h / 135);
  const project = ([x, y, z]) => {
    const across = x * Math.cos(yaw) - y * Math.sin(yaw), away = x * Math.sin(yaw) + y * Math.cos(yaw);
    return [w / 2 + across * scale, h * 0.53 - (away * lift + (z - 30) * 0.9) * scale];
  };
  const rad = Math.PI / 180;
  const p = (s?.[PITCH] ?? 0) * TILT_SCALE * rad, r = (s?.[ROLL] ?? 0) * TILT_SCALE * rad;
  const onPlate = (x, y) => [x, y, plate.neutral + r * y - p * x];

  const base = [];
  for (let a = 0; a <= 360; a += 10) base.push(project([62 * Math.cos(a * rad), 62 * Math.sin(a * rad), 0]));
  line(g, base, "#94a3b8", 1.15);

  g.lineCap = "round";
  g.font = `500 ${0.82 * rem}px ${MONO}`;
  g.textAlign = "center";
  g.textBaseline = "middle";
  plate.azimuth.forEach((azimuth, i) => {
    const u = Math.cos(azimuth * rad), v = Math.sin(azimuth * rad);
    const crank = (s?.[SERVO + i] ?? 0) * TILT_SCALE * rad;
    const reach = plate.radius + plate.crank * Math.cos(crank);
    const pivot = [plate.radius * u, plate.radius * v, 0];
    const tip = [reach * u, reach * v, plate.crank * Math.sin(crank)];
    const joint = onPlate(plate.radius * u, plate.radius * v);
    line(g, [project(tip), project(joint)], "#94a3b8", 1.35);
    line(g, [project(pivot), project(tip)], C.navy, 2);
    g.fillStyle = C.ink;
    const [tx, ty] = project([(reach + 13) * u, (reach + 13) * v, tip[2]]);
    g.fillText(`S${i + 1}`, tx, ty);
  });

  const hw = plate.width / 2, hh = plate.height / 2;
  const corners = [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]].map(([x, y]) => project(onPlate(x, y)));
  g.beginPath();
  corners.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
  g.fillStyle = "#f8fafc";
  g.fill();
  g.strokeStyle = C.ink;
  g.lineWidth = 1.25;
  g.stroke();
  if (s?.[BALL]) {
    const [bx, by] = project(onPlate(s[X], s[Y]));
    const br = 5.2 * scale;
    const body = g.createRadialGradient(bx - br * 0.3, by - 5 * scale - br * 0.35, br * 0.1, bx, by - 5 * scale, br);
    body.addColorStop(0, "#f7f8fa");
    body.addColorStop(0.55, "#8b95a3");
    body.addColorStop(1, "#4b5563");
    g.fillStyle = body;
    g.beginPath();
    g.arc(bx, by - 5 * scale, br, 0, 2 * Math.PI);
    g.fill();
    g.strokeStyle = "#334155";
    g.lineWidth = 1;
    g.stroke();
  }
}

/** Why there is no current ball position to show, or null when there is one. */
function silence() {
  if (state.source === "sim") return null;
  if (!state.connected) return state.device ? "Waiting for the UNO" : "Not connected";
  if (state.mode === "HOME" || state.mode === "SWEEP") return `The UNO sends no telemetry in ${state.mode}`;
  return performance.now() - receivedAt > 1000 ? "No telemetry. Is the latest firmware uploaded?" : null;
}

const signed = (v, digits = 1) => (Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v).toFixed(digits).replace("-", "\u2212");

function draw() {
  requestAnimationFrame(draw);
  if (!plate || !state) return;
  const now = playhead();
  const silent = silence();
  const s = rows.length && !silent ? sampleAt(now) : null;
  drawPlate(now, s, silent ?? (s && !s[BALL] ? "No ball on the plate" : null));
  drawPlot("plot-x", now, X, SX, plate.width / 2);
  drawPlot("plot-y", now, Y, SY, plate.height / 2);
  drawAttitude(s);
  $("ball-xy").textContent = s?.[BALL] ? `${signed(s[X])}, ${signed(s[Y])} mm` : "none";
  $("set-xy").textContent = s ? `${signed(s[SX])}, ${signed(s[SY])} mm` : "\u2013";
  const raw = state.mode === "TOUCH" && state.raw;
  $("tilt-label").textContent = raw ? "Raw ADC" : "Tilt";
  $("tilt").textContent = raw ? raw.join(", ") : s ? `${signed(s[PITCH], 2)}\u00b0, ${signed(s[ROLL], 2)}\u00b0` : "\u2013";
  document.querySelectorAll(".servo output").forEach((o, i) => (o.textContent = s ? `${signed(s[SERVO + i])}\u00b0` : "\u2013"));
}

// State and controls

function note(text, bad = false) {
  $("note").textContent = text;
  $("note").classList.toggle("bad", bad);
}

function metric(n, value, digits, small, pending) {
  $(`m${n}`).textContent = value === null || value === undefined ? "\u2013" : value.toFixed(digits);
  $(`m${n}-note`).textContent = small;
  $(`m${n}`).closest(".metric").classList.toggle("pending", !!pending);
}

function showMetrics(m) {
  const tracking = m?.kind === "tracking", nudge = m?.kind === "nudge";
  $("m1-label").textContent = nudge ? "Recovery time" : "Settling time";
  $("m2-label").textContent = nudge ? "Peak deviation" : "Overshoot";
  $("m2-unit").textContent = nudge ? "mm" : "%";
  $("m3-label").textContent = tracking ? "Tracking error" : "Steady-state error";
  if (!m) {
    metric(1, null, 2, state.preparing ? "Moving to start" : "Run a step test");
    metric(2, null, 1, "");
    metric(3, null, 2, "");
  } else if (tracking) {
    metric(1, null, 2, "Setpoint is moving");
    metric(2, null, 1, "Setpoint is moving");
    metric(3, m.rms, 1, "RMS over 10 s");
  } else if (state.preparing) {
    metric(1, null, 2, "Moving to start");
    metric(2, null, 1, "");
    metric(3, null, 2, "");
  } else {
    const running = m.state === "running", lost = m.state === "lost";
    const status = { lost: "Ball lost", timeout: "Not settled in 20 s" }[m.state];
    metric(1, m.settling ?? (running ? m.elapsed : null), 2, status ?? `Within \u00b1${m.band.toFixed(1)} mm`, running && m.settling === null);
    if (nudge) metric(2, m.peak, 1, "From the setpoint");
    else metric(2, m.overshoot, 1, m.overshoot === null ? "Move too small" : `${m.peak.toFixed(1)} mm of a ${m.size.toFixed(0)} mm step`);
    metric(3, m.steady_error, 2, lost ? "" : "Mean over last 1 s");
  }
}

function showState(next) {
  state = next;
  const live = state.source === "live", ready = !live || state.connected;
  note(state.note, /could not|lost|rejected|ignored|no reply/i.test(state.note));
  document.querySelectorAll("[data-source]").forEach((b) => b.classList.toggle("active", b.dataset.source === state.source));
  document.querySelectorAll("[data-mode]").forEach((b) => {
    b.classList.toggle("active", ready && b.dataset.mode === state.mode);
    b.disabled = !ready;
  });
  document.querySelectorAll("[data-preset]").forEach((b) => {
    b.classList.toggle("active", b.dataset.preset === state.preset);
    b.disabled = !ready;
  });
  $("disturb").hidden = live;
  $("connection").hidden = !live;
  if (live) showPorts();
  GAINS.forEach((gain, i) => showGain(gain, state.gains[i]));
  state.trim.forEach((v, i) => {
    const input = $(`trim${i + 1}`);
    if (document.activeElement !== input) input.value = v.toFixed(1);
  });
  showMetrics(state.metrics);
}

let shownPorts = "";
function showPorts() {
  const signature = JSON.stringify(state.ports);
  if (signature !== shownPorts) {
    shownPorts = signature;
    const options = state.ports.map((p) => new Option(p.label ? `${p.device} (${p.label})` : p.device, p.device));
    $("port").replaceChildren(...(options.length ? options : [new Option("No serial ports found", "")]));
  }
  const open = !!state.device;
  $("connect").textContent = open ? "Disconnect" : "Connect";
  $("connect").disabled = !open && !state.ports.length;
  $("port").disabled = $("refresh").disabled = open;
}

function showGain(gain, value) {
  if (gain.busyUntil > performance.now()) return;
  gain.range.value = value;
  if (document.activeElement !== gain.number) gain.number.value = value.toFixed(gain.digits);
}

for (const gain of GAINS) {
  const row = document.createElement("div");
  row.className = "gain";
  row.innerHTML = `<span>${gain.label}</span>
    <input type="range" min="0" max="${gain.max}" step="${gain.step}" aria-label="${gain.label} slider">
    <input type="number" min="0" max="10" step="${gain.step}" aria-label="${gain.label}">`;
  $("gains").append(row);
  [gain.range, gain.number] = row.querySelectorAll("input");
  gain.busyUntil = 0;
  // Each gain change resets the PID history, so send it when the slider pauses, not on every pixel.
  let timer;
  gain.range.addEventListener("input", () => {
    const value = +gain.range.value;
    gain.busyUntil = performance.now() + 600;
    gain.number.value = value.toFixed(gain.digits);
    clearTimeout(timer);
    timer = setTimeout(() => send("gain", { key: gain.key, value }), 150);
  });
  gain.number.addEventListener("change", () => {
    if (gain.number.value !== "") send("gain", { key: gain.key, value: +gain.number.value });
    gain.number.blur();
  });
}

for (let i = 1; i <= 3; i++) {
  const row = document.createElement("div");
  row.className = "servo";
  row.innerHTML = `<b>S${i}</b><label>Trim <input id="trim${i}" type="number" min="-10" max="10" step="0.5"></label><output></output>`;
  $("servos").append(row);
  $(`trim${i}`).addEventListener("change", (e) => {
    if (e.target.value !== "") send("trim", { servo: i, value: +e.target.value });
    e.target.blur();
  });
}

document.querySelectorAll("[data-source]").forEach((b) => (b.onclick = () => send("source", { value: b.dataset.source })));
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => send("mode", { value: b.dataset.mode })));
document.querySelectorAll("[data-preset]").forEach((b) => (b.onclick = () => send("preset", { value: b.dataset.preset })));
$("nudge").onclick = () => send("nudge");
$("drop").onclick = () => send("drop");
$("refresh").onclick = () => send("ports");
$("connect").onclick = () => (state.device ? send("disconnect") : send("connect", { device: $("port").value }));
$("plate").onclick = (event) => {
  if (!plate) return;
  const canvas = $("plate");
  const { scale } = plateView(canvas.clientWidth, canvas.clientHeight, parseFloat(css.fontSize));
  const clamp = (v, limit) => Math.max(-limit, Math.min(limit, v));
  const x = (event.offsetX - canvas.clientWidth / 2) / scale, y = (canvas.clientHeight / 2 - event.offsetY) / scale;
  send("target", { x: clamp(x, plate.width / 2 - EDGE_MARGIN), y: clamp(y, plate.height / 2 - EDGE_MARGIN) });
};

open();
draw();
