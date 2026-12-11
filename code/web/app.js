"use strict";

const $ = (id) => document.getElementById(id);
const dataset = JSON.parse($("dataset").textContent);
const localServer = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
const cases = [...dataset.cases, ...dataset.examples];
const cities = [...new Map(cases.map((item) => [item.city, item.city_name]))];
const presets = [["tight", "紧预算"], ["standard", "标准预算"], ["expanded", "宽预算"]];
const mechanisms = [["standard", "全部开启"], ["feedback-off", "关闭 ACO 反反馈"], ["immune-off", "关闭免疫抑制"]];
const experimentOptions = Array.from($("experiment").options, ({value, text}) => [value, text]);
const chartColors = ["#245c50", "#6d716a", "#906024", "#9b4339", "#315b86"];
const routeColors = ["#b83631", "#285d9e", "#21816e", "#a66c20", "#6d5095"];
const mapPaper = "#f6f5f3";
const mapInk = "#292f2a";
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
  return item.methods.find((method) => method.id === id);
}

const currentCase = () => findCase(state.city, state.preset, state.mechanism);
const currentMethod = () => methodIn(currentCase(), state.method);
const currentFrame = () => currentMethod().frames[state.frame] ?? currentMethod();
const num = (value, digits = 2) => value === null || value === undefined ? "—" : value.toFixed(digits);
const signed = (value) => value >= 0 ? "+" + num(value) : num(value);
const dataStatus = (item) => item.archived_from ? "原始算例" : item.preset === "live" ? "本机求解结果" : "离线样例";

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
  $("expand-map").hidden = view !== "network";
  for (const name of ["network", "compare", "learn"]) $(name).hidden = name !== view;
  for (const button of document.querySelectorAll("[data-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  if (view === "network") {
    renderNetwork();
  } else if (view === "compare") {
    syncCompareExperiments();
    renderCompare();
  } else {
    renderExample();
  }
}

function syncNetworkControls() {
  const options = presets.flatMap(([id, label]) => {
    const item = findCase(state.city, id);
    return item ? [[id, label + " " + item.budget]] : [];
  });
  if (liveCases.has(state.city)) options.push(["live", "自定义 " + findCase(state.city, "live").budget]);
  putOptions($("budget"), options, state.preset);
  $("budget").disabled = options.length === 1;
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
  state.line = null;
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
  $("station-info").replaceChildren(
    make("strong", item.name),
    document.createTextNode(" · " + stationType + " · " + detail + " · 换乘客流 " + num(flow, 1) + " 人次"
      + (transfer?.overloaded ? " · 超载" : "")),
  );
}

function renderMapLegend(frame) {
  if (!frame.lines.some(({id}) => id === state.line)) state.line = null;
  const symbols = [["换乘站", mapInk, true], ["超载站", "#a03c34", true]];
  if ($("overlay").checked && state.method !== "mst") symbols.push(["MST 参考", "#7d8076"]);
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
  renderMapLegend(frame);
  const max = Math.max(0, method.frames.length - 1);
  $("frames").max = String(max);
  $("frames").value = String(state.frame);
  $("frames").disabled = max === 0;
  $("back").disabled = state.frame === 0;
  $("forward").disabled = state.frame >= max;
  $("play").disabled = max === 0;
  $("frame-label").textContent = frame.generation === undefined ? "最终方案" : "第 " + frame.generation + " 代";
  $("map-caption").textContent = (item.geography ? "地理底图 · 模拟线网" : "线网示意") + " · " + frame.lines.length + " 条线路";
  $("map-attribution").hidden = !item.geography;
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
  $("data-status").textContent = dataStatus(item);
  $("open-run").hidden = !localServer || Boolean(item.archived_from);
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
  const strokeWidth = Math.max(geographic ? 14 : 29, Math.min(geographic ? 29 : 50, height * (geographic ? .05 : .091)));
  ctx.strokeStyle = "#a6bac0";
  ctx.lineWidth = strokeWidth + 2;
  ctx.stroke();
  ctx.strokeStyle = "#c0d1d4";
  ctx.lineWidth = strokeWidth;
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
  ctx.fillStyle = "#42606a";
  ctx.font = '600 12px "Microsoft YaHei UI", system-ui, sans-serif';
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
  ctx.fillStyle = "#b4c9ce";
  ctx.fill("evenodd");
  ctx.strokeStyle = "#7898a3";
  ctx.lineJoin = "round";
  ctx.lineWidth = 1;
  ctx.stroke();
  const [x, y] = project(...lake.label);
  ctx.fillStyle = "#284c58";
  ctx.font = '650 14px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(lake.name, x, y);
  return [x - 17, y - 9, x + 17, y + 9];
}

function drawNorth(ctx) {
  ctx.fillStyle = "#61635a";
  ctx.font = '600 11px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.fillText("北", 38, 49);
  stroke(ctx, [[38, 75], [38, 55]], "#61635a", 1.25);
  stroke(ctx, [[34, 60], [38, 55], [42, 60]], "#61635a", 1.25);
}

function drawStationLabels(ctx, markers, width, height, occupied) {
  const font = width >= 1150 ? 15 : width >= 650 ? 13 : 11;
  ctx.font = '600 ' + font + 'px "Microsoft YaHei UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const labelHeight = font / 2 + 2;
  for (const marker of markers) {
    const {x, y, selected, active, lines, name} = marker;
    if (!selected && (!active || (!lines.length && width < 900))) continue;
    const halfWidth = ctx.measureText(name).width / 2 + 2;
    const distance = font + 4;
    const candidates = [
      [x, y + distance], [x, y - distance], [x + halfWidth + 13, y], [x - halfWidth - 13, y],
      [x + halfWidth + 4, y + distance], [x - halfWidth - 4, y - distance],
    ];
    const spot = candidates.find(([cx, cy]) => {
      const [l, t, r, b] = [cx - halfWidth, cy - labelHeight, cx + halfWidth, cy + labelHeight];
      return l >= 5 && r <= width - 5 && t >= 29 && b <= height - 3
        && !occupied.some(([left, top, right, bottom]) => l < right && r > left && t < bottom && b > top)
        && !markers.some((other) => other !== marker && l < other.x + 7 && r > other.x - 7
          && t < other.y + 7 && b > other.y - 7);
    });
    if (!spot && !selected) continue;
    const [cx, cy] = spot ?? candidates[0];
    occupied.push([cx - halfWidth, cy - labelHeight, cx + halfWidth, cy + labelHeight]);
    ctx.lineWidth = 3.5;
    ctx.lineJoin = "round";
    ctx.strokeStyle = mapPaper;
    ctx.strokeText(name, cx, cy);
    ctx.fillStyle = selected ? "#245c50" : lines.length ? mapInk : "#666b63";
    ctx.fillText(name, cx, cy);
  }
}

function drawTrains(time) {
  const drawing = fitCanvas($("trains"));
  if (!drawing || !$("motion").checked) return;
  const {ctx} = drawing;
  for (const {id, loop, length, segments} of trainRoutes) {
    if (state.line !== null && id !== state.line) continue;
    const phase = (time / Math.max(8200, length * 20) + id * .219) % 1;
    let position = (loop ? phase : 1 - Math.abs(2 * phase - 1)) * length;
    for (const {ax, ay, dx, dy, span} of segments) {
      if (position > span) {
        position -= span;
        continue;
      }
      ctx.save();
      ctx.translate(ax + dx * position / span, ay + dy * position / span);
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
  const side = Math.max(26, Math.min(116, width * .087));
  const top = height > 500 ? 43 : 34;
  const bottom = height > 500 ? 35 : 27;
  const usableHeight = height - top - bottom;
  const [worldWidth, worldHeight] = item.geography?.extent ?? [100, 100];
  const fit = Math.min((width - 2 * side) / worldWidth, usableHeight / worldHeight);
  const project = item.geography
    ? (x, y) => [(width - fit * worldWidth) / 2 + x * fit, top + (usableHeight + worldHeight * fit) / 2 - y * fit]
    : (x, y) => [side + x * (width - 2 * side) / 100, height - bottom - y * usableHeight / 100];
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
  const labelExclusions = [];
  if (item.geography) {
    labelExclusions.push(drawLake(ctx, item.geography.lake, project), [29, 38, 47, 80]);
    drawNorth(ctx);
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

  const weight = width >= 1100 ? 6.8 : 5.6;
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
    ctx.globalAlpha = active ? 1 : .23;
    stroke(ctx, points, routeColors[id % routeColors.length], weight);
  }
  ctx.globalAlpha = 1;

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
    if (congested) circle(ctx, x, y, 12, "#edd1c8", "#a03c34", 1.7);
    if (selected) circle(ctx, x, y, 15.2, "transparent", "#245c50", 2);
    if (lines.length >= 2) {
      circle(ctx, x, y, 8.2, mapPaper, mapInk, 2);
      circle(ctx, x, y, 3.1, mapInk);
    } else {
      circle(ctx, x, y, lines.length ? 5 : 3.1, mapPaper, lines.length ? mapInk : "#929489", lines.length ? 2 : 1.25);
    }
  }
  ctx.globalAlpha = 1;
  drawStationLabels(ctx, markers.sort((a, b) => b.priority - a.priority), width, height, labelExclusions);
  drawTrains(time);
}

function comparison() {
  const city = $("compare-city").value;
  const kind = $("experiment").value;
  const standard = findCase(city);
  if (kind === "method") {
    const item = city === state.city && state.preset === "live" ? findCase(city, "live") : standard;
    return {item, rows: item.methods.map((method) => [method.name, method, item]),
      focus: ["评价次数", (method) => String(method.evaluations)],
      note: item.archived_from ? "早期抽象坐标下的原始结果，供课程算例回放。"
        : "同一城市约束与评价器。关站增幅来自共同关闭基线选出的同一个站。"};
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

function syncCompareExperiments() {
  const item = findCase($("compare-city").value);
  const options = item.archived_from ? experimentOptions.slice(0, 1) : experimentOptions;
  const before = $("experiment").value;
  putOptions($("experiment"), options, options.some(([value]) => value === before) ? before : "method");
  $("experiment").disabled = options.length === 1;
}

function renderCompare() {
  const result = comparison();
  const {item} = result;
  $("compare-summary").textContent = item.city_name + " · 种子 " + item.config.seed + " · 评价器采用同一口径";
  $("table-desc").textContent = "覆盖率为地铁更快的 OD 需求占比";
  $("compare-note").textContent = result.note;
  $("focus-column").textContent = result.focus[0];
  $("data-status").textContent = dataStatus(item);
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
    if (method.metrics.obj !== best) bar.style.backgroundColor = "#a19f92";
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
  ctx.fillStyle = "#61635a";
  ctx.textAlign = "right";
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = low + (high - low) / 4 * tick;
    const [, y] = point([0, value]);
    stroke(ctx, [[47, y], [width - 20, y]], "#d5d2c6", 1);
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
$("motion").addEventListener("change", () => drawTrains(performance.now()));
$("legend").addEventListener("click", (event) => {
  const line = event.target.closest("button[data-line]");
  if (!line) return;
  const id = Number(line.dataset.line);
  state.line = state.line === id ? null : id;
  for (const button of $("legend").querySelectorAll("[data-line]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.line) === state.line));
  }
  drawMap();
});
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
$("compare-city").addEventListener("change", () => {
  syncCompareExperiments();
  renderCompare();
});
$("experiment").addEventListener("change", renderCompare);
$("example").addEventListener("change", renderExample);
const loopCase = dataset.cases.find((item) => methodIn(item, "memetic").frames.some((frame) => frame.metrics.loops > 0));
$("open-loop").hidden = !loopCase;
$("open-loop").addEventListener("click", () => {
  state.city = loopCase.city;
  state.preset = loopCase.preset;
  state.mechanism = loopCase.mechanism;
  state.method = "memetic";
  state.station = null;
  state.line = null;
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
  $("expand-map").textContent = expanded ? "显示指标" : "专注地图";
});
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
  if (state.view === "network" && $("motion").checked && !document.hidden) drawTrains(time);
  requestAnimationFrame(animate);
}
putOptions($("city"), cities, state.city);
putOptions($("compare-city"), cities, state.city);
$("motion").checked = !matchMedia("(prefers-reduced-motion: reduce)").matches;
resetFrame();
syncNetworkControls();
showView("network");
requestAnimationFrame(animate);
