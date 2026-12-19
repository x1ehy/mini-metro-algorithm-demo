"use strict";

const $ = (id) => document.getElementById(id);
const dataset = JSON.parse($("dataset").textContent);
const localServer = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
const cases = [...dataset.cases, ...dataset.examples];
const cities = [...new Map(cases.map((item) => [item.city, item.city_name]))];
const presets = [["tight", "紧预算"], ["standard", "标准预算"], ["expanded", "宽预算"]];
const mechanisms = [["standard", "标准配置"], ["feedback-off", "关闭 ACO 反反馈"], ["immune-off", "关闭免疫抑制"]];
const experimentOptions = Array.from($("experiment").options, ({value, text}) => [value, text]);
const chartColors = ["#276dbd", "#273e51", "#bb6332", "#00937c", "#566d7a"];
const routeColors = ["#e44143", "#2b73d4", "#009775", "#d98a18", "#8850a0"];
const mapPaper = "#f5f7f8";
const mapInk = "#19252d";
const componentColors = ["#286cb9", "#e29b34", "#8898a5", "#b64d4c"];
const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
const camera = {zoom: 1, targetZoom: 1, x: 0, y: 0};
let zoomRequest = null;
let hoveredStation = null;
let drag = null;
let drawRequest = null;
let trainRequest = null;
let trainDrawing = null;
const trainPositions = [];
const liveCases = new Map();
const state = {
  view: "network", city: cities[0][0], preset: "standard", mechanism: "standard",
  method: "memetic", frame: 0, station: null, line: null,
};
let timer = null;
let mapPoints = new Map();
let trainRoutes = [];
let chartRows = [];

function make(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function putOptions(select, pairs, current) {
  select.replaceChildren(...pairs.map(([value, label]) => new Option(label, value)));
  select.value = current;
}

function findCase(city, preset = "standard", mechanism = "standard") {
  if (preset === "live") return liveCases.get(city);
  return cases.find((item) => item.city === city && item.preset === preset && item.mechanism === mechanism);
}

function methodIn(item, id) {
  return [...item.methods, ...(item.steps ?? [])].find((method) => method.id === id);
}

const currentCase = () => findCase(state.city, state.preset, state.mechanism);
const currentMethod = () => methodIn(currentCase(), state.method);
const currentFrame = () => currentMethod().frames[state.frame] ?? currentMethod();
const num = (value, digits = 2) => value === null || value === undefined ? "—" : value.toFixed(digits);
const signed = (value) => value >= 0 ? "+" + num(value) : num(value);
const dataStatus = (item) => item.archived_from ? "抽象算例" : item.preset === "live" ? "本机求解结果" : "筛选案例";

function rows(target, entries) {
  target.replaceChildren(...entries.map(([label, value]) => {
    const row = make("div");
    row.append(make("dt", label), make("dd", value));
    return row;
  }));
}

function legend(target, entries) {
  target.replaceChildren(...entries.map(([label, color, shape]) => {
    const item = make("span");
    const symbol = make("i", undefined, shape);
    symbol.style.setProperty("--legend-color", color);
    item.append(symbol, document.createTextNode(label));
    return item;
  }));
}

function showView(view) {
  stopPlayback();
  stopZoom();
  state.view = view;
  $("expand-map").hidden = view !== "network";
  for (const name of ["network", "compare", "learn"]) $(name).hidden = name !== view;
  for (const button of document.querySelectorAll("[data-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  $("open-run").hidden = true;
  hoveredStation = null;
  if (view === "network") {
    renderNetwork();
  } else if (view === "compare") {
    syncCompareExperiments();
    renderCompare();
  } else {
    renderExample();
  }
  if (view !== "network") syncAnimation();
}

function syncNetworkControls() {
  const options = presets.flatMap(([id, label]) => {
    const item = findCase(state.city, id);
    return item ? [[id, label.replace("预算", "") + " " + item.budget]] : [];
  });
  if (liveCases.has(state.city)) options.push(["live", "自定义 " + findCase(state.city, "live").budget]);
  putOptions($("budget"), options, state.preset);
  $("budget").disabled = options.length === 1;
  const modes = state.preset === "live" ? [["live", "自定义参数"]]
    : mechanisms.filter(([key]) => findCase(state.city, state.preset, key));
  putOptions($("mechanism"), modes, state.mechanism);
  $("mechanism").disabled = modes.length === 1;
  const allMethods = [...currentCase().methods, ...(currentCase().steps ?? [])];
  putOptions($("method"), allMethods.map(item => [item.id, item.name]), state.method);
  putOptions($("station"), [["", "选择站点"], ...currentCase().stations.map((item) => [item.id, item.name])],
    state.station === null ? "" : String(state.station));
}

function resetFrame() {
  if (!methodIn(currentCase(), state.method)) state.method = "memetic";
  stopPlayback();
  $("changes").checked = false;
  state.frame = Math.max(0, currentMethod().frames.length - 1);
  state.line = null;
}

function stopPlayback() {
  clearInterval(timer);
  timer = null;
  $("play").title = "播放快照";
  $("play").setAttribute("aria-label", $("play").title);
  $("play").setAttribute("aria-pressed", "false");
}

function setFrame(index) {
  const max = Math.max(0, currentMethod().frames.length - 1);
  state.frame = Math.max(0, Math.min(max, index));
  renderFrame();
}

function startPlayback() {
  const last = currentMethod().frames.length - 1;
  if (last < 1) return;
  if (state.frame === last) setFrame(0);
  $("play").title = "暂停快照";
  $("play").setAttribute("aria-label", $("play").title);
  $("play").setAttribute("aria-pressed", "true");
  clearInterval(timer);
  timer = setInterval(() => {
    setFrame(state.frame + 1);
    if (state.frame >= last) stopPlayback();
  }, 1600 / Number($("speed").value));
}

function trackChanges(previous, frame) {
  const key = ({u, v}) => u + "-" + v;
  const before = new Set(previous.edges.map(key));
  const after = new Set(frame.edges.map(key));
  const added = frame.edges.filter(edge => !before.has(key(edge)));
  const removed = previous.edges.filter(edge => !after.has(key(edge)));
  return {added, removed};
}

function explainGeneration() {
  stopPlayback();
  const {population, generations} = currentCase().config;
  const method = currentMethod();
  $("generation-intro").textContent = "一代就是一批候选线网。第 0 代由 MST、需求贪心、蚁群方案和它们的变体组成，一共 " + population + " 张线网。";
  $("generation-step").textContent = "从这一批选出 2 个优秀方案，再生成 " + (population - 2) +
    " 个新方案，就得到下一代。生成新方案时，从两张线网中选取整条线路，再尝试插站或删站。" +
    (method.id !== "ga" ? "当前阶段用模拟退火精修部分方案。" : "纯 GA 不启用成环算子。");
  $("generation-record").textContent = "共更新 " + generations + " 轮，保存 " + method.frames.length +
    " 个快照。点击代数可查看截至该代保留下来的最低分可行线网。没有更低分时，画面会保留上次的方案。";
  $("generation-rows").replaceChildren(...method.frames.map(({generation, metrics}, index) => {
    const row = make("tr");
    if (index === state.frame) row.setAttribute("aria-current", "step");
    const jump = make("button", "第 " + generation + " 代", "text-action");
    jump.type = "button";
    jump.addEventListener("click", () => {
      $("generation-dialog").close();
      setFrame(index);
    });
    const cell = make("td");
    cell.append(jump);
    row.append(cell, make("td", num(metrics.obj)), make("td", num(metrics.commute_min)),
      make("td", num(metrics.served_pct, 1) + "%"), make("td", metrics.loops));
    return row;
  }));
  $("generation-dialog").showModal();
}

function snapshotNote(method, frame) {
  const previous = method.frames[state.frame - 1];
  if (!previous) {
    return "初始种群 · " + currentCase().config.population + " 个候选方案 · 最佳可行 J(G) " + num(frame.metrics.obj);
  }
  const {added, removed} = trackChanges(previous, frame);
  const start = "较第 " + previous.generation + " 代";
  if (previous.metrics.obj === frame.metrics.obj && !added.length && !removed.length) {
    return start + " · 暂无更低分，保留原方案";
  }
  const score = "J(G) " + num(previous.metrics.obj) + " → " + num(frame.metrics.obj);
  const track = added.length || removed.length ? "新增 " + added.length + " 段，移除 " + removed.length + " 段" : "调整线路组合";
  const loops = previous.metrics.loops === frame.metrics.loops ? "" : " · 环线 " + previous.metrics.loops + " → " + frame.metrics.loops;
  return start + " · " + score + " · " + track + loops;
}

function renderTimeline(method, frame) {
  const max = Math.max(0, method.frames.length - 1);
  $("frames").max = String(max);
  $("frames").value = String(state.frame);
  $("frames").disabled = max === 0;
  $("back").disabled = state.frame === 0;
  $("forward").disabled = state.frame >= max;
  $("play").disabled = max === 0;
  document.querySelector(".timeline").classList.toggle("static", max === 0);
  $("frame-label").textContent = max ? "第 " + frame.generation + " 代"
    : method.name + " · 最终方案 · " + method.evaluations.toLocaleString("zh-CN") + " 次评价";
  $("frames").setAttribute("aria-valuetext", $("frame-label").textContent);
  $("changes-option").hidden = !max;
  $("changes").disabled = state.frame === 0;
  if (!max) return;
  $("frame-note").textContent = snapshotNote(method, frame);
  $("progress").style.width = (100 * state.frame / max) + "%";
  $("ticks").replaceChildren(...method.frames.map(({generation}, index) => {
    const tick = make("span", generation);
    tick.style.left = (100 * index / max) + "%";
    tick.classList.toggle("passed", index <= state.frame);
    tick.classList.toggle("current", index === state.frame);
    return tick;
  }));
}

function renderStation() {
  const id = hoveredStation ?? state.station;
  const info = $("station-info");
  const point = mapPoints.get(id);
  const item = currentCase().stations.find((station) => station.id === id);
  info.hidden = !item || !point;
  if (info.hidden) return;
  const [x, y] = point;
  const width = $("map").clientWidth;
  const height = $("map").clientHeight;
  if (x < 0 || x > width || y < 0 || y > height) {
    info.hidden = true;
    return;
  }
  const frame = currentFrame();
  const lines = frame.lines.filter((line) => line.stations.includes(item.id));
  const transfer = frame.transfers[item.id];
  const stationType = {circle: "住宅", triangle: "商业", square: "高校或科创", star: "枢纽"}[item.type];
  const detail = lines.length ? lines.map((line) => (line.id + 1) + " 号线").join("、") : "未接入";
  const title = item.name + " · " + stationType;
  const description = detail + " · 换乘 " + num(transfer?.flow ?? 0, 1) + " 人次" + (transfer?.overloaded ? " · 超载" : "");
  if (info.textContent !== title + description) {
    info.replaceChildren(make("strong", title), document.createTextNode(description));
  }
  info.style.left = Math.max(8, Math.min(x - info.offsetWidth / 2, width - info.offsetWidth - 8)) + "px";
  const above = y - info.offsetHeight - 20;
  info.style.top = (above < document.querySelector(".map-head").offsetHeight + 12 ? y + 20 : above) + "px";
}

function renderMapLegend(frame) {
  if (!frame.lines.some(({id}) => id === state.line)) state.line = null;
  const symbols = [["换乘站", mapInk, "ring"], ["超载站", "#a03c34", "ring"]];
  if ($("overlay").checked && state.method !== "mst") symbols.push(["MST 基线", "#7d8076"]);
  if ($("changes").checked && state.frame > 0) {
    const changes = trackChanges(currentMethod().frames[state.frame - 1], frame);
    if (changes.added.length) symbols.push(["新增", "#087353"]);
    if (changes.removed.length) symbols.push(["移除", "#b53836", "dashed"]);
  }
  legend($("legend"), symbols);
  $("legend").prepend(...frame.lines.map(({id, loop}) => {
    const button = make("button", undefined, "line-key");
    button.type = "button";
    button.dataset.line = id;
    button.setAttribute("aria-label", (id + 1) + " 号线" + (loop ? "（环线）" : ""));
    button.setAttribute("aria-pressed", String(state.line === id));
    button.style.setProperty("--legend-color", routeColors[id % routeColors.length]);
    button.append(make("b", String(id + 1)), document.createTextNode(loop ? "环线" : "号线"));
    return button;
  }));
}

function renderMetrics(item, metrics) {
  const baseline = methodIn(item, "mst");
  const change = metrics.obj - baseline.metrics.obj;
  $("objective").textContent = num(metrics.obj);
  $("delta").textContent = state.method === "mst" ? "对照基线" : "较 MST " + signed(change);
  $("delta").className = change < 0 ? "good" : change > 0 ? "bad" : "";
  $("metrics-label").textContent = metrics.feasible ? "符合建设约束" : "超出建设约束";
  $("metrics-label").classList.toggle("bad", !metrics.feasible);
  rows($("key-metrics"), [["平均通勤", num(metrics.commute_min)], ["需求覆盖率", num(metrics.served_pct, 1)]]);
  const [commute, coverage] = $("key-metrics").querySelectorAll("dd");
  commute.append(make("small", "分钟"));
  coverage.append(make("small", "%"));

  const limits = [
    ["建设造价", metrics.cost, item.budget, 1],
    ["跨江区段", metrics.tunnels, item.max_tunnels, 0],
  ];
  rows($("limits"), limits.map(([name, used, limit, digits]) => [name, num(used, digits) + " / " + limit]));
  limits.forEach(([, used, limit], index) => {
    const meter = make("div", undefined, "meter");
    const fill = make("i");
    fill.style.width = Math.min(100, 100 * used / limit) + "%";
    fill.classList.toggle("over", used > limit);
    meter.append(fill);
    $("limits").children[index].append(meter);
  });

  const failure = item.stations.find(({id}) => id === item.failure_station).name;
  rows($("metrics-list"), [
    ["环线", metrics.loops + " 条"],
    ["超载换乘站", metrics.overloaded_hubs + " 座"],
    [failure + "关闭后通勤", metrics.hub_fail_pct === null ? "仅测最终方案" : signed(metrics.hub_fail_pct) + "%"],
  ]);
  const parts = [
    ["平均通勤", metrics.commute_min],
    ["拥堵罚分", metrics.congestion_penalty],
    ["锐角罚分", metrics.angle_penalty],
    ["超限罚分", metrics.budget_penalty],
  ];
  rows($("components"), parts.map(([name, value]) => [name, num(value)]));
  $("components").title = parts.map(([, value]) => num(value, 4)).join(" + ") + " ≈ " + num(metrics.obj, 4);
  $("composition").replaceChildren();
  parts.forEach(([, value], index) => {
    $("components").children[index].style.setProperty("--part", componentColors[index]);
    if (!value) return;
    const segment = make("i");
    segment.style.setProperty("--part", componentColors[index]);
    segment.style.flexGrow = value;
    $("composition").append(segment);
  });
}

function renderFrame() {
  const item = currentCase();
  const method = currentMethod();
  const frame = currentFrame();
  renderMetrics(item, frame.metrics);
  renderMapLegend(frame);
  renderTimeline(method, frame);
  const layer = item.geography ? "地理底图 · 模拟线网" : "线网示意";
  $("city-summary").textContent = item.stations.length + " 站 · " + frame.lines.length + " 条线路 · " + layer;
  $("map-attribution").hidden = !item.geography;
  $("motion").disabled = $("changes").checked && state.frame > 0;
  drawMap();
  syncAnimation();
}

function renderNetwork() {
  const item = currentCase();
  $("city-title").setAttribute("aria-label", item.city_name);
  $("config").textContent = currentMethod().name + " · 种子 " + item.config.seed
    + (currentMethod().frames.length ? " · " + item.config.generations + " 代" : "");
  $("data-status").textContent = dataStatus(item);
  $("open-run").hidden = !localServer || Boolean(item.archived_from);
  $("overlay").disabled = state.method === "mst";
  if ($("overlay").disabled) $("overlay").checked = false;
  renderFrame();
}

function fitCanvas(canvas) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width || !height) return null;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const pixelsWide = Math.round(width * dpr);
  const pixelsHigh = Math.round(height * dpr);
  if (canvas.width !== pixelsWide || canvas.height !== pixelsHigh) {
    canvas.width = pixelsWide;
    canvas.height = pixelsHigh;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return {ctx, width, height};
}

function stroke(ctx, points, color, width) {
  if (points.length < 2) return;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(...points[0]);
  for (const point of points.slice(1)) ctx.lineTo(...point);
  ctx.stroke();
}

function circle(ctx, x, y, radius, fill, outline, width = 1.2) {
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fillStyle = fill;
  ctx.fill();
  if (outline) {
    ctx.strokeStyle = outline;
    ctx.lineWidth = width;
    ctx.stroke();
  }
}

function schematicTrack([ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const diagonal = Math.min(Math.abs(dx), Math.abs(dy));
  const sx = Math.sign(dx) * diagonal, sy = Math.sign(dy) * diagonal;
  const midX = ax + (dx - sx) / 2, midY = ay + (dy - sy) / 2;
  return [[ax, ay], [midX, midY], [midX + sx, midY + sy], [bx, by]]
    .filter(([x, y], i, points) => i === 0 || Math.hypot(x - points[i - 1][0], y - points[i - 1][1]) > 0.01);
}

function offsetTrack(points, offset) {
  if (!offset || points.length < 2) return points;
  const normals = points.slice(1).map(([x, y], i) => {
    const dx = x - points[i][0], dy = y - points[i][1], length = Math.hypot(dx, dy);
    return [-dy / length, dx / length];
  });
  return points.map(([x, y], i) => {
    const [ax, ay] = normals[Math.max(0, i - 1)], [bx, by] = normals[Math.min(i, normals.length - 1)];
    const scale = offset / Math.max(0.35, 1 + ax * bx + ay * by);
    return [x + (ax + bx) * scale, y + (ay + by) * scale];
  });
}

function drawRiver(ctx, points, width, height, name, geographic = false) {
  if (points.length < 2) return;
  ctx.beginPath();
  ctx.moveTo(...points[0]);
  for (let i = 1; i < points.length - 1; i += 1) {
    const [x, y] = points[i], [nx, ny] = points[i + 1];
    ctx.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2);
  }
  ctx.lineTo(...points.at(-1));
  ctx.lineCap = "round";
  const strokeWidth = Math.max(geographic ? 16 : 29, Math.min(geographic ? 33 : 50, height * (geographic ? .047 : .075)));
  ctx.strokeStyle = "#bfdeed";
  ctx.lineWidth = strokeWidth * camera.zoom;
  ctx.stroke();
  const target = width * .76;
  let labelIndex = points.length - 2;
  let closest = Infinity;
  for (let i = 0; i < points.length - 1; i += 1) {
    const [x, y] = points[i];
    if (y < 25 || y > height - 20) continue;
    const delta = Math.abs(x - target);
    if (delta < closest) {
      closest = delta;
      labelIndex = i;
    }
  }
  const [x, y] = points[labelIndex], [nx, ny] = points[labelIndex + 1];
  ctx.save();
  ctx.translate(x + (nx - x) * .23, y + (ny - y) * .23);
  ctx.rotate(Math.atan2(ny - y, nx - x));
  ctx.fillStyle = "#366a83";
  ctx.font = '600 13px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(name, 0, 0);
  ctx.restore();
}

function drawLake(ctx, lake, project) {
  ctx.beginPath();
  for (const polygon of lake.polygons) {
    for (const ring of polygon) {
      ctx.moveTo(...project(...ring[0]));
      for (const point of ring.slice(1)) ctx.lineTo(...project(...point));
      ctx.closePath();
    }
  }
  ctx.fillStyle = "#b4d9ed";
  ctx.fill("evenodd");
  const [x, y] = project(...lake.label);
  ctx.fillStyle = "#275774";
  ctx.font = '650 14px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(lake.name, x, y);
  return [x - 17, y - 9, x + 17, y + 9];
}

function drawNorth(ctx, x, y) {
  ctx.save();
  ctx.translate(x, y);
  ctx.fillStyle = mapPaper;
  ctx.fillRect(-11, -20, 22, 42);
  ctx.font = '600 12px "Segoe UI", sans-serif';
  ctx.textAlign = "center";
  ctx.fillStyle = "#596873";
  ctx.fillText("N", 0, -10);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(6, 18);
  ctx.lineTo(0, 14);
  ctx.lineTo(-6, 18);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

// Keep the label clear of the approach tracks whenever space permits.
function touchesTrack(points, x, y, halfWidth, halfHeight) {
  return points.some(([ax, ay], i) => {
    if (!i) return false;
    const [bx, by] = points[i - 1];
    const dx = bx - ax, dy = by - ay;
    const t = Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
    return Math.abs(ax + dx * t - x) <= halfWidth + 2 && Math.abs(ay + dy * t - y) <= halfHeight + 2;
  });
}

function drawStationLabels(ctx, markers, width, height, occupied, ribbons) {
  const font = width >= 1200 ? 15 : width >= 1020 ? 14 : width >= 650 ? 13 : 12;
  ctx.font = '550 ' + font + 'px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const labelHeight = font / 2 + 2;
  for (const marker of markers) {
    const {x, y, selected, active, lines, name} = marker;
    if (x < 0 || x > width || y < 0 || y > height) continue;
    if (!selected && (!active || (!lines.length && width < 900))) continue;
    const halfWidth = ctx.measureText(name).width / 2 + 2;
    const d = font + 5;
    const candidates = [
      [x, y + d], [x, y - d], [x + halfWidth + 12, y], [x - halfWidth - 12, y],
      [x + halfWidth + 5, y + d], [x - halfWidth - 5, y + d],
      [x + halfWidth + 5, y - d], [x - halfWidth - 5, y - d],
    ];
    const open = candidates.filter(([cx, cy]) => {
      const [l, t, r, b] = [cx - halfWidth, cy - labelHeight, cx + halfWidth, cy + labelHeight];
      return l >= 5 && r <= width - 5 && t >= 5 && b <= height - 5
        && !occupied.some(([left, top, right, bottom]) => l < right && r > left && t < bottom && b > top)
        && !markers.some((other) => other !== marker && l < other.x + 8 && r > other.x - 8
          && t < other.y + 8 && b > other.y - 8);
    });
    if (!open.length) continue;
    const spot = open.find(([cx, cy]) => !ribbons.some(({points, active}) =>
      active && touchesTrack(points, cx, cy, halfWidth, labelHeight)));
    const [cx, cy] = spot ?? open[0];
    occupied.push([cx - halfWidth, cy - labelHeight, cx + halfWidth, cy + labelHeight]);
    ctx.lineWidth = 4;
    ctx.lineJoin = "round";
    ctx.strokeStyle = mapPaper;
    ctx.strokeText(name, cx, cy);
    ctx.fillStyle = selected ? "#175e9d" : lines.length ? mapInk : "#67737c";
    ctx.fillText(name, cx, cy);
  }
}

function drawTrains(time) {
  if (!trainDrawing) return;
  const {ctx} = trainDrawing;
  // Each train occupies at most a 26 px square at any angle. Clear just its last position.
  for (const [x, y] of trainPositions) ctx.clearRect(x - 16, y - 16, 32, 32);
  trainPositions.length = 0;
  if (!$("motion").checked || $("motion").disabled) return;
  for (const {id, loop, length, segments} of trainRoutes) {
    if (state.line !== null && id !== state.line) continue;
    const phase = (time / Math.max(9500, length / camera.zoom * 24) + id * .219) % 1;
    let position = (loop ? phase : 1 - Math.abs(2 * phase - 1)) * length;
    for (const {ax, ay, dx, dy, span} of segments) {
      if (position > span) {
        position -= span;
        continue;
      }
      const x = ax + dx * position / span, y = ay + dy * position / span;
      trainPositions.push([x, y]);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(Math.atan2(dy, dx));
      ctx.beginPath();
      ctx.roundRect(-10, -4.8, 20, 9.6, 2.6);
      ctx.fillStyle = mapPaper;
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = routeColors[id % routeColors.length];
      ctx.stroke();
      ctx.fillStyle = routeColors[id % routeColors.length];
      ctx.fillRect(-5, -1.8, 3.5, 3.6);
      ctx.fillRect(1.5, -1.8, 3.5, 3.6);
      ctx.restore();
      break;
    }
  }
}

function drawMap(time = performance.now()) {
  if (state.view !== "network") return;
  const drawing = fitCanvas($("map"));
  if (!drawing) return;

  const {ctx, width, height} = drawing;
  const item = currentCase(), frame = currentFrame();
  const side = Math.min(94, width * .09);
  const header = document.querySelector(".map-head");
  const footer = document.querySelector(".map-footer");
  const top = header.offsetHeight + (width < 710 ? 28 : 2);
  const bottom = footer.offsetHeight - 5;
  const usableHeight = height - top - bottom;
  const [worldWidth, worldHeight] = item.geography?.extent ?? [100, 100];
  const fit = Math.min((width - 2 * side) / worldWidth, usableHeight / worldHeight);
  const scaleX = (item.geography ? fit : (width - 2 * side) / worldWidth) * camera.zoom;
  const scaleY = (item.geography ? fit : usableHeight / worldHeight) * camera.zoom;
  camera.centerX = width / 2;
  camera.centerY = top + usableHeight / 2;
  const maxX = worldWidth * scaleX * (1 - 1 / camera.zoom) / 2;
  const maxY = worldHeight * scaleY * (1 - 1 / camera.zoom) / 2;
  camera.x = Math.max(-maxX, Math.min(maxX, camera.x));
  camera.y = Math.max(-maxY, Math.min(maxY, camera.y));
  const project = (x, y) => [
    camera.centerX + camera.x + (x - worldWidth / 2) * scaleX,
    camera.centerY + camera.y + (worldHeight / 2 - y) * scaleY,
  ];
  const trackShape = item.geography ? (a, b) => [a, b] : schematicTrack;
  mapPoints = new Map(item.stations.map(({id, x, y}) => [id, project(x, y)]));
  const river = item.river.map(([x, y]) => project(x, y));
  if (river.length >= 2) {
    if (!item.geography) {
      river[0][0] = -30;
      river.at(-1)[0] = width + 30;
    }
    drawRiver(ctx, river, width, height, item.geography ? "钱塘江" : "跨江河道", Boolean(item.geography));
  }
  const labelExclusions = [[0, 0, width, header.offsetHeight], [0, height - bottom, width, height]];
  const panel = $("map").getBoundingClientRect();
  for (const selector of [".map-options", ".map-tools", "#map-attribution"]) {
    const rect = document.querySelector(selector).getBoundingClientRect();
    labelExclusions.push([rect.left - panel.left - 4, rect.top - panel.top - 4, rect.right - panel.left + 4, rect.bottom - panel.top + 4]);
  }
  if (item.geography) {
    labelExclusions.push(drawLake(ctx, item.geography.lake, project));
    if (width > 710) {
      const northX = document.querySelector(".location").offsetLeft + 8;
      drawNorth(ctx, northX, top + 38);
      labelExclusions.push([northX - 10, top + 12, northX + 10, top + 60]);
    }
  }

  const tracks = new Map();
  const linesByStation = new Map();
  const routes = frame.lines.map((line) => {
    const stops = line.loop ? [...line.stations, line.stations[0]] : line.stations;
    const edges = [];
    for (const station of line.stations) {
      if (!linesByStation.has(station)) linesByStation.set(station, []);
      linesByStation.get(station).push(line.id);
    }
    for (let i = 1; i < stops.length; i += 1) {
      const from = stops[i - 1], to = stops[i];
      const u = Math.min(from, to), v = Math.max(from, to), key = u + "-" + v;
      if (!tracks.has(key)) tracks.set(key, {u, v, owners: []});
      tracks.get(key).owners.push(line.id);
      edges.push({key, forward: from === u});
    }
    return {id: line.id, loop: line.loop, edges};
  });
  const edgePaths = new Map();
  if ($("overlay").checked && state.method !== "mst") {
    ctx.setLineDash([5, 6]);
    for (const {u, v} of methodIn(item, "mst").edges) {
      stroke(ctx, trackShape(mapPoints.get(u), mapPoints.get(v)), "#7d8076", 2);
    }
    ctx.setLineDash([]);
  }

  const weight = (width >= 1100 ? 7.4 : 6.4) * Math.min(1.35, Math.sqrt(camera.zoom));
  const changes = $("changes").checked && state.frame > 0
    ? trackChanges(currentMethod().frames[state.frame - 1], frame) : null;
  const compareTracks = changes && (changes.added.length || changes.removed.length);
  const ribbons = [];
  for (const [key, {u, v, owners}] of tracks) {
    const center = trackShape(mapPoints.get(u), mapPoints.get(v));
    edgePaths.set(key, new Map());
    owners.forEach((id, i) => {
      const points = offsetTrack(center, (i - (owners.length - 1) / 2) * (weight + 1.3));
      edgePaths.get(key).set(id, points);
      ribbons.push({id, points, active: state.line === null || state.line === id});
    });
  }
  ribbons.sort((a, b) => Number(a.active) - Number(b.active));
  for (const {points, active} of ribbons) stroke(ctx, points, mapPaper, active ? weight + 3 : weight + 1);
  for (const {id, points, active} of ribbons) {
    ctx.globalAlpha = compareTracks ? .25 : active ? 1 : .23;
    stroke(ctx, points, routeColors[id % routeColors.length], weight);
  }
  ctx.globalAlpha = 1;
  if (compareTracks) {
    for (const {u, v} of changes.added) {
      stroke(ctx, trackShape(mapPoints.get(u), mapPoints.get(v)), "#087353", weight);
    }
    ctx.setLineDash([6, 7]);
    for (const {u, v} of changes.removed) {
      stroke(ctx, trackShape(mapPoints.get(u), mapPoints.get(v)), "#b53836", 3.5);
    }
    ctx.setLineDash([]);
  }

  trainRoutes = routes.map(({id, loop, edges}) => {
    const points = edges.flatMap(({key, forward}) => {
      const path = edgePaths.get(key).get(id);
      return forward ? path : path.slice().reverse();
    });
    const segments = [];
    let length = 0;
    for (let index = 1; index < points.length; index += 1) {
      const [ax, ay] = points[index - 1], [bx, by] = points[index];
      const dx = bx - ax, dy = by - ay, span = Math.hypot(dx, dy);
      if (span > 0) segments.push({ax, ay, dx, dy, span});
      length += span;
    }
    return {id, loop, length, segments};
  });

  const endpoints = new Set(frame.lines.filter(({loop}) => !loop)
    .flatMap(({stations}) => [stations[0], stations.at(-1)]));
  const markers = item.stations.map(({id, name}) => {
    const [x, y] = mapPoints.get(id);
    const lines = linesByStation.get(id) ?? [];
    const selected = id === state.station;
    const active = selected || state.line === null || lines.includes(state.line);
    const congested = frame.transfers[id]?.overloaded;
    const priority = selected ? 4 : lines.length >= 2 ? 3 : endpoints.has(id) ? 2 : lines.length ? 1 : 0;
    return {x, y, name, lines, selected, active, congested, priority};
  });
  for (const {x, y, lines, active, congested, selected} of markers) {
    ctx.globalAlpha = active ? 1 : .36;
    if (congested) circle(ctx, x, y, 13, "#fad7d1", "#bc3737", 1.7);
    if (selected) circle(ctx, x, y, 15.2, "transparent", "#175e9d", 2);
    if (lines.length >= 2) {
      circle(ctx, x, y, 8.4, "#fff", mapInk, 2.3);
      circle(ctx, x, y, 3.1, mapInk);
    } else {
      circle(ctx, x, y, lines.length ? 5.5 : 3.6, "#fff", lines.length ? mapInk : "#8997a1", lines.length ? 2.1 : 1.5);
    }
  }
  ctx.globalAlpha = 1;
  drawStationLabels(ctx, markers.sort((a, b) => b.priority - a.priority), width, height, labelExclusions, ribbons);
  renderStation();
  trainDrawing = fitCanvas($("trains"));
  drawTrains(time);
}

function methodNote(item) {
  const score = id => methodIn(item,id).history.at(-1)[1];
  const gain = 100 * (1-score("memetic")/score("ga"));
  const label = methodIn(item,"memetic").name;
  const intro = item.preset === "live" ? "本机自定义求解。" : "事后筛选的单次案例。";
  return intro + label + " 相对纯 GA 的评分" + (gain >= 0 ? "降低 " : "提高 ") +
    num(Math.abs(gain)) + "%。两者评价次数均不含前置 ACO。";
}

function comparison() {
  const city = $("compare-city").value;
  const kind = $("experiment").value;
  const standard = findCase(city);
  if ((kind === "steps" || kind === "spread") && standard.steps) {
    const methods = [methodIn(standard, "ga"), ...standard.steps, methodIn(standard, "memetic")];
    const labels = ["纯 GA", "+ 模拟退火", "+ 成环", "+ 免疫"];
    return {item: standard, rows: methods.map((m,i) => [labels[i],m,standard]),
      focus: kind === "spread"
        ? ["末代距离", m => num(m.diversity.at(-1)[1],4)]
        : ["较上步降幅", m => m.gain_pct == null ? "—" : num(m.gain_pct)+"%"],
      note: "杭州 · 固定同一初始种群，逐步增加模块。第四步为完整 IM-SA-MA。种子经事后筛选，结果仅解释本例。"};
  }
  if (kind === "method") {
    const item = city === state.city ? currentCase() : standard;
    return {item, rows: item.methods.map((method) => [method.name, method, item]),
      focus: ["评价次数", (method) => method.evaluations.toLocaleString("zh-CN")],
      note: item.archived_from ? "早期手设坐标按同一种子重算，仅供回放。"
         : methodNote(item)};
  }
  if (kind === "budget") {
    return {item: standard, rows: presets.map(([id, title]) => {
      const item = findCase(city, id);
      return [title + " " + item.budget, methodIn(item, "memetic"), item];
    }), focus: ["跨江区段", (method) => String(method.metrics.tunnels)],
    note: "三组均用 IM-SA-MA，只改变建设预算。跨江区段按站点对计数，多条线路共用同一区段只计一次。"};
  }
  if (kind === "feedback") {
    const off = findCase(city, "standard", "feedback-off");
    return {item: standard, rows: [
      ["反反馈开启", methodIn(standard, "aco"), standard],
      ["反反馈关闭", methodIn(off, "aco"), off],
    ], focus: ["峰值负载 (%)", (method) => num(method.metrics.max_edge_load * 100, 1)],
    note: "只切换拥堵反反馈。它让蚂蚁少选过载区段，最后仍按整张线网的 J(G) 选优，峰值负载可能上升。"};
  }
  const off = findCase(city, "standard", "immune-off");
  return {item: standard, rows: [
    ["免疫开启", methodIn(standard, "memetic"), standard],
    ["免疫关闭", methodIn(off, "memetic"), off],
  ], focus: ["末代多样性", (method) => num(method.diversity.at(-1)?.[1], 3)],
  note: "仅切换免疫抑制。杭州标准预算下的关闭与开启方案分别对应分步融合的第三、四步。"};
}

function syncCompareExperiments() {
  const item = findCase($("compare-city").value);
  const options = item.archived_from ? experimentOptions.slice(0, 1)
    : experimentOptions.filter(([id]) => item.steps || !["steps","spread"].includes(id));
  const before = $("experiment").value;
  putOptions($("experiment"), options, options.some(([value]) => value === before) ? before : "method");
  $("experiment").disabled = options.length === 1;
}

function renderCompare() {
  const result = comparison();
  const {item} = result;
  const experiment = $("experiment").value;
  const budget = experiment === "budget" ? "三档预算" : "预算 " + item.budget;
  const setting = experiment === "method" ? [
    !item.config.feedback && "ACO 反反馈关闭", !item.config.immune && "免疫关闭",
  ].filter(Boolean).join("、") : "";
  const failure = item.stations.find(station => station.id === item.failure_station).name;
  $("compare-summary").textContent = [item.city_name, budget, "种子 " + item.config.seed, setting].filter(Boolean).join(" · ");
  $("table-desc").textContent = "覆盖率按地铁更快的出行人次计算 · 关站增幅按关闭" + failure + "后的平均通勤计算";
  $("compare-note").textContent = result.note;
  $("focus-column").textContent = result.focus[0];
  $("data-status").textContent = dataStatus(item);
  const best = Math.min(...result.rows.map(([, method]) => method.metrics.obj));
  $("compare-rows").replaceChildren(...result.rows.map(([label, method, source]) => {
    const m = method.metrics, row = make("tr");
    const fields = [
      num(m.obj, 4), num(m.commute_min), num(m.served_pct, 2), num(m.cost, 2),
      num(m.hub_fail_pct, 2), result.focus[1](method),
    ];
    const open = make("button", label, "text-action");
    open.type = "button";
    open.title = "在地图上查看该方案";
    open.addEventListener("click", () => openNetwork(source, method.id));
    const cell = make("td");
    cell.append(open);
    row.append(cell);
    fields.forEach((value, index) => row.append(make("td", value, index === 0 && m.obj === best ? "best-result" : undefined)));
    return row;
  }));
  const max = Math.max(...result.rows.map(([, method]) => method.metrics.obj), 1);
  $("chart-caption").textContent = "从零起算，数值越低越好";
  $("chart").replaceChildren(...result.rows.map(([label, method]) => {
    const row = make("div", undefined, "bar-row");
    const header = make("div", undefined, "bar-description");
    header.append(make("span", label), make("strong", num(method.metrics.obj)));
    const bar = make("div", undefined, "bar");
    bar.style.width = (100 * method.metrics.obj / max) + "%";
    if (method.metrics.obj !== best) bar.style.backgroundColor = "#aebcc6";
    row.append(header, bar);
    return row;
  }));
  const useDiversity = ["immune","spread"].includes($("experiment").value);
  chartRows = result.rows.flatMap(([label, method]) => {
    const values = useDiversity ? method.diversity : method.history;
    return values.length ? [[label, values]] : [];
  });
  $("history-title").textContent = useDiversity ? "种群多样性" : "搜索过程";
  $("history-chart").setAttribute("aria-label", useDiversity ? "各代种群的平均 Jaccard 距离" : "各轮次或代次的累计最优目标值");
  $("history-caption").textContent = useDiversity
    ? "各代 Jaccard 平均距离，数值越大表示候选边集越分散"
    : "累计最好目标值。横轴按各算法的轮数或代数计";
  legend($("history-legend"), chartRows.map(([label], index) => [label, chartColors[index]]));
  drawHistory(useDiversity);
}

function drawHistory(diversity = ["immune","spread"].includes($("experiment").value)) {
  if (state.view !== "compare") return;
  const drawing = fitCanvas($("history-chart"));
  if (!drawing || !chartRows.length) return;
  const {ctx, width, height} = drawing;
  const values = chartRows.flatMap(([, series]) => series);
  const xMax = Math.max(1, ...values.map(([x]) => x));
  const low = diversity ? 0 : Math.floor(Math.min(...values.map(([, y]) => y)) - 1);
  const high = diversity ? 1 : Math.ceil(Math.max(...values.map(([, y]) => y)) + 1);
  const point = ([x, y]) => [47 + x / xMax * (width - 67), 14 + (high - y) / (high - low) * (height - 39)];
  ctx.font = '12px "Segoe UI", system-ui, sans-serif';
  ctx.fillStyle = "#58646d";
  ctx.textAlign = "right";
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = low + (high - low) / 4 * tick;
    const [, y] = point([0, value]);
    stroke(ctx, [[47, y], [width - 20, y]], "#e3e7ea", 1);
    ctx.fillText(num(value, diversity ? 2 : 1), 41, y + 4);
  }
  ctx.textAlign = "center";
  for (let index = 0; index <= 4; index += 1) {
    const x = Math.round(xMax / 4 * index);
    ctx.fillText(String(x), point([x, low])[0], height - 7);
  }
  chartRows.forEach(([, series], index) => stroke(ctx, series.map(point), chartColors[index], 2.2));
}

function renderExample() {
  $("data-status").textContent = "";
  const mode = $("example").value;
  document.querySelector(".mini-route").dataset.mode = mode;
  const example = dataset.lesson[mode];
  const [ab, bc, ac] = example.trips;
  const paths = {
    direct: "A → B → C，全程乘 1 号线",
    transfer: "B 站 1 号线站台 → B 站厅 → B 站 2 号线站台",
    off: "C 站未接入，A 到 C 全程走地面交通",
  };
  const times = {
    direct: "2.25 + 1.60 + 1.60 + 2.25",
    transfer: num(dataset.lesson.direct.trips[2].minutes) + " + 2.25 + 2.25",
    off: "5.2 ÷ 0.60 + 15",
  };
  $("example-figure").textContent = paths[mode];
  $("example-result").textContent = "A → C 用时　" + times[mode] + (ac.rail ? " = " : " ≈ ") + num(ac.minutes) + " 分钟";
  const description = example.trips.map(trip =>
    trip.from + "→" + trip.to + "  " + trip.demand + " 人 × " + num(trip.minutes) + " 分钟");
  $("example-trips").textContent = description.join("　 · 　") + "　 · 　B 站换乘 " + example.transfers + " 人次";
  const demand = ab.demand + bc.demand + ac.demand;
  $("example-total").textContent = "总耗时 ÷ " + demand + " 人次 = " + num(example.commute) +
    " 分钟　　J(G) = " + num(example.commute) + " + 拥堵罚分 " + num(example.congestion) + " = " + num(example.objective);
  const direct = dataset.lesson.direct;
  const notes = {
    direct: "两段各有 " + (ab.demand + ac.demand) + " 人次，超过每段容量的 85%，所以有拥堵罚分。",
    transfer: "只有 A → C 的乘客要换线，平均通勤多了 " + ac.demand + " ÷ " + demand + " × " +
      num(ac.minutes - direct.trips[2].minutes) + " = " + num(example.commute - direct.commute) + " 分钟。两段客流不变，拥堵罚分也相同。",
    off: "去 C 站的 " + (ac.demand + bc.demand) + " 人次改走地面交通，用时仍计入平均通勤。",
  };
  $("example-note").textContent = notes[mode];
}

$("city").addEventListener("change", (event) => {
  state.city = event.target.value;
  resetCamera();
  state.preset = "standard";
  state.mechanism = "standard";
  state.station = null;
  $("compare-city").value = state.city;
  resetFrame();
  syncNetworkControls();
  renderNetwork();
});
$("budget").addEventListener("change", (event) => {
  state.preset = event.target.value;
  state.mechanism = state.preset === "live" ? "live" : "standard";
  resetFrame();
  syncNetworkControls();
  renderNetwork();
});
$("mechanism").addEventListener("change", (event) => {
  state.mechanism = event.target.value;
  resetFrame();
  syncNetworkControls();
  renderNetwork();
});
$("method").addEventListener("change", (event) => {
  state.method = event.target.value;
  resetFrame();
  renderNetwork();
});
$("overlay").addEventListener("change", () => {
  $("changes").checked = false;
  renderFrame();
});
$("changes").addEventListener("change", () => {
  $("overlay").checked = false;
  state.line = null;
  renderFrame();
});
$("motion").addEventListener("change", syncAnimation);
motionPreference.addEventListener("change", () => {
  $("motion").checked = !motionPreference.matches;
  syncAnimation();
});
$("legend").addEventListener("click", (event) => {
  const line = event.target.closest("button[data-line]");
  if (!line) return;
  const id = Number(line.dataset.line);
  $("changes").checked = false;
  $("motion").disabled = false;
  state.line = state.line === id ? null : id;
  renderMapLegend(currentFrame());
  $("legend").querySelector('[data-line="' + id + '"]').focus({preventScroll: true});
  syncAnimation();
  drawMap();
});
function queueMapDraw() {
  if (drawRequest !== null) return;
  drawRequest = requestAnimationFrame((time) => {
    drawRequest = null;
    drawMap(time);
  });
}

function updateMapControls() {
  $("map").classList.toggle("zoomed", camera.targetZoom > 1);
  $("zoom-in").disabled = camera.targetZoom >= 4;
  $("zoom-fit").disabled = $("zoom-out").disabled = camera.targetZoom <= 1;
}

function stopZoom() {
  cancelAnimationFrame(zoomRequest);
  zoomRequest = null;
  camera.targetZoom = camera.zoom;
  updateMapControls();
}

function resetCamera() {
  camera.zoom = 1;
  camera.x = camera.y = 0;
  hoveredStation = null;
  $("map").classList.remove("over-station");
  stopZoom();
}

function zoomAt(factor, x = camera.centerX, y = camera.centerY) {
  const start = performance.now();
  const initial = camera.zoom;
  const target = Math.max(1, Math.min(4, camera.targetZoom * factor));
  if (target === camera.targetZoom) return;
  cancelAnimationFrame(zoomRequest);
  camera.targetZoom = target;
  hoveredStation = null;
  updateMapControls();
  function step(time) {
    const elapsed = Math.max(0, time - start);
    const progress = motionPreference.matches ? 1 : Math.min(1, elapsed / 160);
    const zoom = target + (initial - target) * (1 - progress) ** 3;
    const ratio = zoom / camera.zoom;
    // Keep the map point under the cursor fixed while scaling.
    camera.x = camera.x * ratio + (x - camera.centerX) * (1 - ratio);
    camera.y = camera.y * ratio + (y - camera.centerY) * (1 - ratio);
    camera.zoom = zoom;
    drawMap(time);
    zoomRequest = progress < 1 ? requestAnimationFrame(step) : null;
  }
  zoomRequest = requestAnimationFrame(step);
}

function stationAt(event) {
  const rect = $("map").getBoundingClientRect();
  let nearest = null;
  let best = 16;
  for (const [id, [x, y]] of mapPoints) {
    const distance = Math.hypot(event.clientX - rect.left - x, event.clientY - rect.top - y);
    if (distance < best) {
      nearest = id;
      best = distance;
    }
  }
  return nearest;
}

$("zoom-in").addEventListener("click", () => zoomAt(1.35));
$("zoom-out").addEventListener("click", () => zoomAt(1 / 1.35));
$("zoom-fit").addEventListener("click", () => zoomAt(1 / camera.targetZoom));
$("map").addEventListener("wheel", (event) => {
  if (event.ctrlKey || event.metaKey || !event.deltaY) return;
  event.preventDefault();
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : 1);
  zoomAt(Math.exp(-Math.max(-160, Math.min(160, delta)) * .002), event.offsetX, event.offsetY);
}, {passive: false});

$("station").addEventListener("change", (event) => {
  stopZoom();
  state.station = event.target.value === "" ? null : Number(event.target.value);
  hoveredStation = null;
  if (state.station !== null && camera.zoom > 1) {
    const [x, y] = mapPoints.get(state.station);
    camera.x += camera.centerX - x;
    camera.y += camera.centerY - y;
  }
  drawMap();
});
$("map").addEventListener("pointerdown", (event) => {
  if (event.button || !event.isPrimary) return;
  stopZoom();
  drag = {pointer: event.pointerId, x: event.clientX, y: event.clientY, startX: camera.x, startY: camera.y};
  $("map").setPointerCapture(event.pointerId);
});
$("map").addEventListener("pointermove", (event) => {
  if (drag) {
    if (drag.pointer !== event.pointerId || camera.zoom <= 1) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    hoveredStation = null;
    $("map").classList.remove("over-station");
    $("map").classList.add("dragging");
    camera.x = drag.startX + dx;
    camera.y = drag.startY + dy;
    queueMapDraw();
    return;
  }
  const id = stationAt(event);
  if (hoveredStation === id) return;
  hoveredStation = id;
  $("map").classList.toggle("over-station", id !== null);
  renderStation();
});
$("map").addEventListener("pointerleave", () => {
  hoveredStation = null;
  $("map").classList.remove("over-station");
  renderStation();
});
$("map").addEventListener("pointerup", (event) => {
  if (drag?.pointer !== event.pointerId || drag.moved) return;
  const id = stationAt(event);
  state.station = state.station === id ? null : id;
  hoveredStation = null;
  $("station").value = state.station ?? "";
  drawMap();
});
$("map").addEventListener("lostpointercapture", () => {
  drag = null;
  $("map").classList.remove("dragging");
});
$("play").addEventListener("click", () => timer === null ? startPlayback() : stopPlayback());
$("speed").addEventListener("change", () => {
  if (timer !== null) startPlayback();
});
$("back").addEventListener("click", () => { stopPlayback(); setFrame(state.frame - 1); });
$("forward").addEventListener("click", () => { stopPlayback(); setFrame(state.frame + 1); });
$("frames").addEventListener("input", (event) => { stopPlayback(); setFrame(Number(event.target.value)); });
$("compare-city").addEventListener("change", () => {
  syncCompareExperiments();
  renderCompare();
});
$("experiment").addEventListener("change", renderCompare);
$("example").addEventListener("change", renderExample);
$("explain-generation").addEventListener("click", explainGeneration);

function openNetwork(item, method, frame = null, comparePrevious = false) {
  resetCamera();
  if ($("network").classList.contains("map-expanded")) $("expand-map").click();
  state.city = item.city;
  state.preset = item.preset;
  state.mechanism = item.mechanism;
  state.method = method;
  state.station = null;
  resetFrame();
  if (frame !== null) state.frame = frame;
  $("overlay").checked = false;
  $("changes").checked = comparePrevious;
  $("city").value = $("compare-city").value = item.city;
  syncNetworkControls();
  showView("network");
}

$("open-evolution").addEventListener("click", () => openNetwork(findCase("hangzhou"), "memetic", 0));
function firstNewLoop(item) {
  return methodIn(item, "memetic").frames.findIndex((frame, index, frames) =>
    index > 0 && frames[index - 1].metrics.loops === 0 && frame.metrics.loops > 0);
}
const loopCase = dataset.cases.find(item => item.mechanism === "standard" && firstNewLoop(item) > 0)
  ?? dataset.cases.find(item => firstNewLoop(item) > 0);
$("open-loop").hidden = !loopCase;
$("open-loop").addEventListener("click", () => {
  openNetwork(loopCase, "memetic", firstNewLoop(loopCase), true);
});
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => {
    if (button.dataset.view === "compare" && state.view === "network") {
      $("compare-city").value = state.city;
      $("experiment").value = "method";
    }
    showView(button.dataset.view);
  });
}
for (const button of document.querySelectorAll("[data-open-experiment]")) {
  button.addEventListener("click", () => {
    if (button.dataset.openExperiment === "steps") $("compare-city").value = "hangzhou";
    if (findCase($("compare-city").value).archived_from) $("compare-city").value = cities[0][0];
    syncCompareExperiments();
    $("experiment").value = button.dataset.openExperiment;
    showView("compare");
  });
}
document.querySelector(".brand").addEventListener("click", (event) => { event.preventDefault(); showView("network"); });
$("expand-map").addEventListener("click", () => {
  const expanded = $("network").classList.toggle("map-expanded");
  $("expand-map").setAttribute("aria-pressed", String(expanded));
  $("expand-map").querySelector("span").textContent = expanded ? "显示指标" : "专注地图";
});
document.addEventListener("keydown", (event) => {
  if (state.view !== "network" || document.querySelector("dialog[open]") || event.ctrlKey || event.altKey || event.metaKey) return;
  if (event.key === "Escape") {
    if (state.station !== null || state.line !== null || hoveredStation !== null) {
      state.station = state.line = hoveredStation = null;
      $("station").value = "";
      renderFrame();
    } else if (camera.zoom > 1) {
      resetCamera();
      drawMap();
    } else if ($("network").classList.contains("map-expanded")) {
      $("expand-map").click();
    }
    return;
  }
  if (event.target !== document.body || currentMethod().frames.length < 2) return;
  if (event.code === "Space") {
    event.preventDefault();
    if (!event.repeat) $("play").click();
  }
  if (event.key === "ArrowLeft") $("back").click();
  if (event.key === "ArrowRight") $("forward").click();
});
$("download").addEventListener("click", () => {
  const {item, rows: selected, note} = comparison();
  const data = {
    city: item.city, experiment: $("experiment").value, config: item.config, note,
    seed_selection: item.preset === "live" ? "自定义" : "事后筛选的典型案例",
    rows: selected.map(([label, method, source]) => ({
      label, budget: source.budget,
      config: {...source.config, ...method.switches},
      initial_digest: method.initial_digest, gain_pct: method.gain_pct,
      history: method.history, diversity: method.diversity, ...method.metrics,
      final_diversity: method.diversity.at(-1)?.[1] ?? null,
      evaluations: method.evaluations, time_sec: method.time_sec,
    })),
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  const link = make("a");
  link.href = url;
  link.download = item.city + "-" + data.experiment + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$("open-run").addEventListener("click", () => {
  $("live-budget").value = currentCase().budget;
  $("seed").value = currentCase().config.seed;
  $("live-feedback").checked = currentCase().config.feedback;
  $("live-immune").checked = currentCase().config.immune;
  $("run-status").textContent = "";
  $("run-dialog").showModal();
});
$("close-run").addEventListener("click", () => $("run-dialog").close());
$("run-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("run-submit").disabled = true;
  $("close-run").disabled = true;
  $("run-status").textContent = "正在本机计算五种方案，请稍候。";
  try {
    const response = await fetch("/api/run", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        city: state.city, budget: Number($("live-budget").value), seed: Number($("seed").value),
        feedback: $("live-feedback").checked, immune: $("live-immune").checked,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    liveCases.set(data.city, data);
    state.city = data.city;
    state.preset = "live";
    state.mechanism = "live";
    state.method = "memetic";
    resetFrame();
    syncNetworkControls();
    renderNetwork();
    $("run-dialog").close();
  } catch (error) {
    $("run-status").textContent = error.message || "实验执行失败，请重试。";
  } finally {
    $("run-submit").disabled = false;
    $("close-run").disabled = false;
  }
});
$("run-dialog").addEventListener("cancel", (event) => {
  if ($("run-submit").disabled) event.preventDefault();
});

const resize = new ResizeObserver(() => {
  if (state.view === "network") drawMap();
  if (state.view === "compare") drawHistory();
});
resize.observe($("map"));
resize.observe($("history-chart"));

function animate(time) {
  drawTrains(time);
  trainRequest = requestAnimationFrame(animate);
}

function syncAnimation() {
  cancelAnimationFrame(trainRequest);
  trainRequest = null;
  if (state.view !== "network" || document.hidden) return;
  if ($("motion").checked && !$("motion").disabled) trainRequest = requestAnimationFrame(animate);
  else drawTrains(performance.now());
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopPlayback();
  syncAnimation();
});
putOptions($("city"), cities, state.city);
putOptions($("compare-city"), cities, state.city);
$("motion").checked = !motionPreference.matches;
resetCamera();
resetFrame();
syncNetworkControls();
showView("network");
