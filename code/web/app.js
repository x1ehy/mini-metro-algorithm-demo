"use strict";

const $ = (id) => document.getElementById(id);
const dataset = JSON.parse($("dataset").textContent);
const localServer = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
const cities = [...new Map(dataset.cases.map((item) => [item.city, item.city_name]))];
const presets = [["tight", "紧预算"], ["standard", "标准预算"], ["expanded", "宽预算"]];
const mechanisms = [["standard", "全部开启"], ["feedback-off", "关闭 ACO 反反馈"], ["immune-off", "关闭免疫抑制"]];
const chartColors = ["#166579", "#67777d", "#905d13", "#a82f2c", "#264f85"];
const liveCases = new Map();
const state = {
  view: "network", city: cities[0][0], preset: "standard", mechanism: "standard",
  method: "memetic", frame: 0, station: null,
};
let timer = null;
let mapPoints = new Map();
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
  return dataset.cases.find((item) => item.city === city && item.preset === preset && item.mechanism === mechanism);
}

function methodIn(item, id) {
  return item.methods.find((method) => method.id === id);
}

const currentCase = () => findCase(state.city, state.preset, state.mechanism);
const currentMethod = () => methodIn(currentCase(), state.method);
const currentFrame = () => currentMethod().frames[state.frame] ?? currentMethod();
const num = (value, digits = 2) => value === null || value === undefined ? "—" : value.toFixed(digits);
const signed = (value) => value >= 0 ? "+" + num(value) : num(value);

function rows(target, entries) {
  target.replaceChildren(...entries.map(([label, value]) => {
    const row = make("div");
    row.append(make("dt", label), make("dd", value));
    return row;
  }));
}

function legend(target, entries) {
  target.replaceChildren(...entries.map(([label, color, ring]) => {
    const item = make("span");
    const symbol = make("i", undefined, ring ? "ring" : undefined);
    symbol.style.setProperty("--legend-color", color);
    item.append(symbol, document.createTextNode(label));
    return item;
  }));
}

function showView(view) {
  stopPlayback();
  state.view = view;
  for (const name of ["network", "compare", "learn"]) $(name).hidden = name !== view;
  for (const button of document.querySelectorAll("[data-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  if (view === "network") {
    renderNetwork();
    requestAnimationFrame(() => drawMap(performance.now()));
  } else if (view === "compare") {
    renderCompare();
  } else {
    renderExample();
  }
}

function syncNetworkControls() {
  const options = presets.map(([id, label]) => {
    const item = findCase(state.city, id);
    return [id, label + " " + item.budget];
  });
  if (liveCases.has(state.city)) options.push(["live", "自定义 " + findCase(state.city, "live").budget]);
  putOptions($("budget"), options, state.preset);
  const modes = state.preset === "live" ? [["live", "自定义参数"]]
    : mechanisms.filter(([key]) => findCase(state.city, state.preset, key));
  putOptions($("mechanism"), modes, state.mechanism);
  $("mechanism").disabled = modes.length === 1;
  putOptions($("method"), currentCase().methods.map((item) => [item.id, item.name]), state.method);
  putOptions($("station"), [["", "选择站点"], ...currentCase().stations.map((item) => [item.id, item.name])],
    state.station === null ? "" : String(state.station));
}

function resetFrame() {
  stopPlayback();
  state.frame = Math.max(0, currentMethod().frames.length - 1);
}

function stopPlayback() {
  if (timer !== null) clearInterval(timer);
  timer = null;
  $("play").textContent = "播放快照";
  $("play").setAttribute("aria-pressed", "false");
}

function setFrame(index) {
  const max = Math.max(0, currentMethod().frames.length - 1);
  state.frame = Math.max(0, Math.min(max, index));
  renderFrame();
}

function play() {
  if (timer !== null) {
    stopPlayback();
    return;
  }
  const last = currentMethod().frames.length - 1;
  if (last < 1) return;
  if (state.frame === last) setFrame(0);
  $("play").textContent = "暂停快照";
  $("play").setAttribute("aria-pressed", "true");
  timer = setInterval(() => {
    setFrame(state.frame + 1);
    if (state.frame >= last) stopPlayback();
  }, 1400);
}

function renderStation() {
  const frame = currentFrame();
  const item = currentCase().stations.find((station) => station.id === state.station);
  if (!item) {
    $("station-info").textContent = "点选地图或使用下拉框查看站点。";
    return;
  }
  const lines = frame.lines.filter((line) => line.stations.includes(item.id));
  const transfer = frame.transfers[item.id];
  const flow = transfer?.flow ?? 0;
  const stationType = {circle: "住宅", triangle: "商业", square: "高校或科创", star: "枢纽"}[item.type];
  const detail = lines.length ? lines.map((line) => (line.id + 1) + " 号线").join("、") : "未接入";
  $("station-info").textContent = item.name + " · " + stationType + " · " + detail + " · 换乘客流 " + num(flow, 1) + " 人次"
    + (transfer?.overloaded ? " · 超载" : "");
}

function renderFrame() {
  const item = currentCase();
  const method = currentMethod();
  const frame = currentFrame();
  const metrics = frame.metrics;
  const baseline = methodIn(item, "mst");
  const change = metrics.obj - baseline.metrics.obj;
  $("objective").textContent = num(metrics.obj);
  $("delta").textContent = method.id === "mst" ? "当前为对照基线" : "较 MST " + signed(change);
  $("delta").className = change < 0 ? "good" : change > 0 ? "bad" : "";
  $("metrics-label").textContent = method.name + " · " + (metrics.feasible ? "符合建设限制" : "超出建设限制");
  const failure = item.stations.find(({id}) => id === item.failure_station).name;
  rows($("metrics-list"), [
    ["平均通勤", num(metrics.commute_min) + " 分钟"],
    ["地铁需求覆盖率", num(metrics.served_pct, 1) + "%"],
    ["造价 / 预算", num(metrics.cost, 1) + " / " + item.budget],
    ["过江隧道", metrics.tunnels + " / " + item.max_tunnels],
    ["环线 / 超载站", metrics.loops + " / " + metrics.overloaded_hubs],
    [failure + "关闭后", metrics.hub_fail_pct === null ? "未测" : signed(metrics.hub_fail_pct) + "%"],
  ]);
  rows($("components"), [
    ["平均通勤", num(metrics.commute_min)],
    ["拥堵罚分", num(metrics.congestion_penalty)],
    ["锐角罚分", num(metrics.angle_penalty)],
    ["超限罚分", num(metrics.budget_penalty)],
  ]);
  const frameEntries = frame.lines.map(({id}) => [(id + 1) + " 号线", item.colors[id % item.colors.length]]);
  frameEntries.push(["换乘站", "#304349", true], ["超载站", "#a82f2c", true]);
  if ($("overlay").checked && method.id !== "mst") frameEntries.push(["MST 参考", "#83959c"]);
  legend($("legend"), frameEntries);
  const max = Math.max(0, method.frames.length - 1);
  $("frames").max = String(max);
  $("frames").value = String(state.frame);
  $("frames").disabled = max === 0;
  $("back").disabled = state.frame === 0;
  $("forward").disabled = state.frame >= max;
  $("play").disabled = max === 0;
  $("frame-label").textContent = frame.generation === undefined ? "最终方案" : "第 " + frame.generation + " 代";
  $("map-caption").textContent = "模拟坐标 · " + frame.lines.length + " 条线路 · 地铁需求覆盖率按 OD 客流计算";
  renderStation();
  drawMap(performance.now());
}

function renderNetwork() {
  const item = currentCase();
  $("city-title").textContent = item.city_name;
  $("city-summary").textContent = [
    item.stations.length + " 站", "预算 " + item.budget, "隧道上限 " + item.max_tunnels,
    "种子 " + item.config.seed, item.config.generations + " 代",
  ].join(" / ");
  $("data-status").textContent = (item.preset === "live" ? "本机实时计算" : "离线实验数据") + " · Python " + dataset.python;
  $("overlay").disabled = state.method === "mst";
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

function drawTrain(ctx, path, phase, color) {
  const segments = [];
  let length = 0;
  for (let index = 1; index < path.length; index += 1) {
    const [ax, ay] = path[index - 1];
    const [bx, by] = path[index];
    const span = Math.hypot(bx - ax, by - ay);
    if (span > 0) segments.push({ax, ay, bx, by, span});
    length += span;
  }
  let position = phase * length;
  for (const {ax, ay, bx, by, span} of segments) {
    if (position <= span) {
      const ratio = position / span;
      circle(ctx, ax + (bx - ax) * ratio, ay + (by - ay) * ratio, 4, color, "#fff", 1.6);
      return;
    }
    position -= span;
  }
}

function drawMap(time) {
  if (state.view !== "network") return;
  const drawing = fitCanvas($("map"));
  if (!drawing) return;
  const {ctx, width, height} = drawing;
  const item = currentCase();
  const frame = currentFrame();
  const padding = width < 550 ? 28 : 41;
  const project = (x, y) => [padding + x * (width - 2 * padding) / 100, height - 28 - y * (height - 56) / 100];
  const stationById = new Map(item.stations.map((station) => [station.id, station]));
  mapPoints = new Map(item.stations.map((station) => [station.id, project(station.x, station.y)]));
  const river = item.river.map(([x, y]) => project(x, y));
  const grid = "#e8eef0";
  for (let x = 20; x < width; x += 32) stroke(ctx, [[x, 0], [x, height]], grid, 1);
  for (let y = 20; y < height; y += 32) stroke(ctx, [[0, y], [width, y]], grid, 1);
  stroke(ctx, river, "#b9d6e1", 19);
  stroke(ctx, river, "#d4e7ee", 16);
  const linesByStation = new Map();
  const trackGroups = new Map();
  for (const line of frame.lines) {
    for (const station of line.stations) {
      if (!linesByStation.has(station)) linesByStation.set(station, []);
      linesByStation.get(station).push(line.id);
    }
    const edges = line.loop ? [...line.stations, line.stations[0]] : line.stations;
    for (let i = 1; i < edges.length; i += 1) {
      const [u, v] = [edges[i - 1], edges[i]].sort((a, b) => a - b);
      const key = u + "-" + v;
      if (!trackGroups.has(key)) trackGroups.set(key, {u, v, owners: []});
      trackGroups.get(key).owners.push(line.id);
    }
  }
  if ($("overlay").checked && state.method !== "mst") {
    ctx.setLineDash([6, 5]);
    for (const {u, v} of methodIn(item, "mst").edges) stroke(ctx, [mapPoints.get(u), mapPoints.get(v)], "#7f9299", 2);
    ctx.setLineDash([]);
  }
  for (const {u, v, owners} of trackGroups.values()) {
    const a = mapPoints.get(u), b = mapPoints.get(v);
    const length = Math.hypot(a[0] - b[0], a[1] - b[1]) || 1;
    const dx = (a[1] - b[1]) / length, dy = (b[0] - a[0]) / length;
    owners.forEach((id, index) => {
      const offset = (index - (owners.length - 1) / 2) * 4;
      const line = [[a[0] + dx * offset, a[1] + dy * offset], [b[0] + dx * offset, b[1] + dy * offset]];
      stroke(ctx, line, "#f5f8f9", 7);
      stroke(ctx, line, item.colors[id % item.colors.length], 4.1);
    });
  }
  if ($("motion").checked) {
    for (const line of frame.lines) {
      const path = line.stations.map((id) => mapPoints.get(id));
      if (line.loop) path.push(path[0]);
      const phase = (time / 9000 + line.id * .214) % 1;
      drawTrain(ctx, path, line.loop ? phase : 1 - Math.abs(2 * phase - 1), item.colors[line.id % item.colors.length]);
    }
  }
  const fontSize = width >= 940 ? 13 : width >= 470 ? 11 : 10;
  ctx.font = fontSize + 'px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  const occupied = [];
  for (const [id, [x, y]] of mapPoints) {
    const lines = linesByStation.get(id) ?? [];
    const selected = id === state.station;
    const overloaded = frame.transfers[id]?.overloaded;
    if (overloaded) circle(ctx, x, y, 10, "#f4dcdc", "#a82f2c");
    if (selected) circle(ctx, x, y, 13, "transparent", "#166579", 2);
    if (lines.length > 1) circle(ctx, x, y, 6.7, "#fff", "#253940", 1.8);
    circle(ctx, x, y, lines.length ? 3.9 : 3.1, "#fff", lines.length ? "#253940" : "#83959c");
    if (width < 520 && !selected && lines.length < 2 && id % 2) continue;
    const name = stationById.get(id).name;
    const size = ctx.measureText(name).width + 2;
    const labelOffset = fontSize + 2;
    const halfHeight = fontSize / 2 + 1;
    const candidates = [[x, y + labelOffset], [x, y - labelOffset], [x + size / 2 + 8, y], [x - size / 2 - 8, y]];
    const spot = candidates.find(([cx, cy]) => {
      const box = [cx - size / 2, cy - halfHeight, cx + size / 2, cy + halfHeight];
      return box[0] >= 2 && box[2] <= width - 2 && box[1] >= 2 && box[3] <= height - 2
        && !occupied.some(([l, t, r, b]) => box[0] < r && box[2] > l && box[1] < b && box[3] > t);
    });
    if (!spot && !selected) continue;
    const [cx, cy] = spot ?? candidates[0];
    occupied.push([cx - size / 2, cy - halfHeight, cx + size / 2, cy + halfHeight]);
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#f5f8f9";
    ctx.strokeText(name, cx, cy);
    ctx.fillStyle = selected ? "#166579" : "#23393f";
    ctx.fillText(name, cx, cy);
  }
}

function comparison() {
  const city = $("compare-city").value;
  const kind = $("experiment").value;
  const standard = findCase(city);
  if (kind === "method") {
    const item = city === state.city && state.preset === "live" ? findCase(city, "live") : standard;
    return {item, rows: item.methods.map((method) => [method.name, method, item]),
      focus: ["评价次数", (method) => String(method.evaluations)],
      note: "同一城市约束与评价器。关站增幅来自共同关闭基线选出的同一个站。"};
  }
  if (kind === "budget") {
    return {item: standard, rows: presets.map(([id, title]) => {
      const item = findCase(city, id);
      return [title + " " + item.budget, methodIn(item, "memetic"), item];
    }), focus: ["过江隧道", (method) => String(method.metrics.tunnels)],
    note: "三组均用 IM-SA-MA，只改变建设预算。各组使用相同种子、迭代参数、隧道上限和参考关站。"};
  }
  if (kind === "feedback") {
    const off = findCase(city, "standard", "feedback-off");
    return {item: standard, rows: [
      ["反反馈开启", methodIn(standard, "aco"), standard],
      ["反反馈关闭", methodIn(off, "aco"), off],
    ], focus: ["峰值负载 (%)", (method) => num(method.metrics.max_edge_load * 100, 1)],
    note: "保持预算、算法参数与随机种子，单独切换 ACO 的拥堵信息素衰减。"};
  }
  const off = findCase(city, "standard", "immune-off");
  return {item: standard, rows: [
    ["免疫开启", methodIn(standard, "memetic"), standard],
    ["免疫关闭", methodIn(off, "memetic"), off],
  ], focus: ["末代多样性", (method) => num(method.diversity.at(-1)?.[1], 3)],
  note: "抗毁重排、初始线网、其他算子和种子保持相同。多样性采用种群的平均 Jaccard 距离。"};
}

function renderCompare() {
  const result = comparison();
  const {item} = result;
  $("compare-summary").textContent = item.city_name + " · 种子 " + item.config.seed + " · 评价器采用同一口径";
  $("table-desc").textContent = "覆盖率为地铁更快的 OD 需求占比";
  $("compare-note").textContent = result.note;
  $("focus-column").textContent = result.focus[0];
  $("data-status").textContent = "实验对照 · Python " + dataset.python;
  const best = Math.min(...result.rows.map(([, method]) => method.metrics.obj));
  $("compare-rows").replaceChildren(...result.rows.map(([label, method]) => {
    const m = method.metrics, row = make("tr");
    const fields = [
      label, num(m.obj), num(m.commute_min), num(m.served_pct, 1), num(m.cost, 1),
      num(m.hub_fail_pct, 1), result.focus[1](method),
    ];
    fields.forEach((value, index) => row.append(make("td", value, index === 1 && m.obj === best ? "best-result" : undefined)));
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
    if (method.metrics.obj !== best) bar.style.backgroundColor = "#9aaeb3";
    row.append(header, bar);
    return row;
  }));
  const useDiversity = $("experiment").value === "immune";
  chartRows = result.rows.flatMap(([label, method]) => {
    const values = useDiversity ? method.diversity : method.history;
    return values.length ? [[label, values]] : [];
  });
  $("history-title").textContent = useDiversity ? "种群多样性" : "搜索过程";
  $("history-caption").textContent = useDiversity
    ? "各代 Jaccard 平均距离，数值越大表示候选边集越分散"
    : "累计最好目标值。横轴按各算法的轮数或代数计";
  legend($("history-legend"), chartRows.map(([label], index) => [label, chartColors[index]]));
  drawHistory(useDiversity);
}

function drawHistory(diversity = $("experiment").value === "immune") {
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
  ctx.fillStyle = "#52656b";
  ctx.textAlign = "right";
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = low + (high - low) / 4 * tick;
    const [, y] = point([0, value]);
    stroke(ctx, [[47, y], [width - 20, y]], "#dce7e9", 1);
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
  $("data-status").textContent = "模型参数 · 单次换线 4.5 min";
  const mode = $("example").value;
  const examples = {
    direct: ["A 站厅", "→ 1 号线 A → B → C →", "C 站厅", "2.25 + 1.60 + 1.60 + 2.25 = 7.70 分钟"],
    transfer: ["A 站厅", "→ 1 号线 A → B 站厅 → 2 号线 B → C →", "C 站厅", "7.70 + 4.50 = 12.20 分钟"],
    off: ["A 站厅", "→ 1 号线 A → B", "C 站断连", "地铁不可达，按地面交通 5.2 ÷ 0.6 + 15 ≈ 23.67 分钟计。"],
  };
  const [start, tracks, end, result] = examples[mode];
  $("example-figure").replaceChildren(...[start, tracks, end].map((text) => make("span", text)));
  $("example-result").textContent = result;
}

$("city").addEventListener("change", (event) => {
  state.city = event.target.value;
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
$("overlay").addEventListener("change", renderFrame);
$("motion").addEventListener("change", () => drawMap(performance.now()));
$("station").addEventListener("change", (event) => {
  state.station = event.target.value === "" ? null : Number(event.target.value);
  renderStation();
  drawMap(performance.now());
});
$("map").addEventListener("click", (event) => {
  const rect = event.target.getBoundingClientRect();
  let best = 17;
  state.station = null;
  for (const [id, [x, y]] of mapPoints) {
    const distance = Math.hypot(event.clientX - rect.left - x, event.clientY - rect.top - y);
    if (distance < best) {
      state.station = id;
      best = distance;
    }
  }
  $("station").value = state.station ?? "";
  renderStation();
  drawMap(performance.now());
});
$("play").addEventListener("click", play);
$("back").addEventListener("click", () => { stopPlayback(); setFrame(state.frame - 1); });
$("forward").addEventListener("click", () => { stopPlayback(); setFrame(state.frame + 1); });
$("frames").addEventListener("input", (event) => { stopPlayback(); setFrame(Number(event.target.value)); });
for (const id of ["compare-city", "experiment"]) $(id).addEventListener("change", renderCompare);
$("example").addEventListener("change", renderExample);
const loopCase = dataset.cases.find((item) => methodIn(item, "memetic").frames.some((frame) => frame.metrics.loops > 0));
$("open-loop").hidden = !loopCase;
$("open-loop").addEventListener("click", () => {
  state.city = loopCase.city;
  state.preset = loopCase.preset;
  state.mechanism = loopCase.mechanism;
  state.method = "memetic";
  state.station = null;
  state.frame = currentMethod().frames.findIndex((frame) => frame.metrics.loops > 0);
  $("city").value = loopCase.city;
  $("compare-city").value = loopCase.city;
  syncNetworkControls();
  showView("network");
});
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => showView(button.dataset.view));
}
for (const button of document.querySelectorAll("[data-open-experiment]")) {
  button.addEventListener("click", () => {
    $("experiment").value = button.dataset.openExperiment;
    showView("compare");
  });
}
document.querySelector(".brand").addEventListener("click", (event) => { event.preventDefault(); showView("network"); });
$("download").addEventListener("click", () => {
  const {item, rows: selected, note} = comparison();
  const data = {
    city: item.city, experiment: $("experiment").value, config: item.config, note,
    rows: selected.map(([label, method, source]) => ({
      label, budget: source.budget, config: source.config, ...method.metrics,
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

$("open-run").hidden = !localServer;
$("open-run").addEventListener("click", () => {
  $("live-budget").value = currentCase().budget;
  $("seed").value = currentCase().config.seed;
  $("run-status").textContent = "";
  $("run-dialog").showModal();
});
$("close-run").addEventListener("click", () => $("run-dialog").close());
$("run-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("run-submit").disabled = true;
  $("close-run").disabled = true;
  $("run-status").textContent = "正在计算，通常几秒到十几秒。";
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

const resize = new ResizeObserver(() => { drawMap(performance.now()); drawHistory(); });
resize.observe($("map"));
resize.observe($("history-chart"));
function animate(time) {
  if (state.view === "network" && $("motion").checked && !document.hidden) drawMap(time);
  requestAnimationFrame(animate);
}
putOptions($("city"), cities, state.city);
putOptions($("compare-city"), cities, state.city);
$("motion").checked = !matchMedia("(prefers-reduced-motion: reduce)").matches;
resetFrame();
syncNetworkControls();
showView("network");
requestAnimationFrame(animate);
