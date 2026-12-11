"""
Scandinavian Mini-Metro Vector SVG & Interactive HTML5 Live-Train Renderer.
100% Pure Python — zero matplotlib/PIL required!
"""
import json
import math
from html import escape
from typing import Dict, List, Tuple

from core.city_model import City, Station
from core.evaluator import EvalResult, LINE_COLORS, MetroNetwork


def _map_xy(
    x: float, y: float, ox: float, oy: float, width: float, height: float, pad: float = 42.0,
    extent: Tuple[float, float] | None = None,
) -> Tuple[float, float]:
    if extent:
        scale = min((width - 2 * pad) / extent[0], (height - 2 * pad) / extent[1])
        return ox + width / 2 + (x - extent[0] / 2) * scale, oy + height / 2 - (y - extent[1] / 2) * scale
    sx = ox + pad + (x / 100.0) * (width - 2.0 * pad)
    sy = oy + height - pad - (y / 100.0) * (height - 2.0 * pad)
    return sx, sy


def _station_svg(st: Station, sx: float, sy: float, is_transfer: bool, overload_ratio: float) -> str:
    parts: List[str] = []
    # Congestion halo if overloaded
    if overload_ratio > 1.0:
        r_halo = 15.0 + min(overload_ratio - 1.0, 1.5) * 10.0
        parts.append(
            f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="{r_halo:.1f}" '
            f'fill="#E63946" fill-opacity="0.22" stroke="#E63946" stroke-opacity="0.55" stroke-width="1.5" stroke-dasharray="3,2"/>'
        )
    # Transfer hub subtle ring
    if is_transfer:
        parts.append(
            f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="11.2" fill="#F7F5F0" stroke="#222222" stroke-width="2.0"/>'
        )

    sw = "2.5"
    fill = "#FFFFFF"
    stroke = "#1D1D1F"
    if st.stype == "circle":
        parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="6.8" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
    elif st.stype == "square":
        parts.append(
            f'<rect x="{sx - 6.2:.1f}" y="{sy - 6.2:.1f}" width="12.4" height="12.4" rx="1.5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
    elif st.stype == "triangle":
        r = 8.2
        pts = [
            (sx, sy - r),
            (sx - r * 0.88, sy + r * 0.68),
            (sx + r * 0.88, sy + r * 0.68),
        ]
        pstr = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        parts.append(f'<polygon points="{pstr}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>')
    else:  # star hub
        pts = []
        for k in range(10):
            ang = -math.pi / 2.0 + k * math.pi / 5.0
            rad = 9.2 if k % 2 == 0 else 4.3
            pts.append((sx + rad * math.cos(ang), sy + rad * math.sin(ang)))
        pstr = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        parts.append(f'<polygon points="{pstr}" fill="#FFF8E1" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>')

    # Crisp label with paper halo
    parts.append(
        f'<text x="{sx:.1f}" y="{sy + 18.5:.1f}" text-anchor="middle" '
        f'font-family="PingFang SC, Helvetica Neue, Arial, sans-serif" font-size="10.5" font-weight="600" '
        f'fill="#2B2D42" stroke="#F7F5F0" stroke-width="3.2" paint-order="stroke">{st.name}</text>'
    )
    return "\n".join(parts)


def _render_panel_svg(
    city: City,
    net: MetroNetwork,
    ev: EvalResult,
    title: str,
    subtitle: str,
    ox: float,
    oy: float,
    pw: float,
    ph: float,
) -> str:
    elems: List[str] = []
    # Panel background card
    elems.append(
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="14" '
        f'fill="#F7F5F0" stroke="#DDD8CE" stroke-width="1.5"/>'
    )

    # Header bar
    elems.append(
        f'<text x="{ox + 22:.1f}" y="{oy + 30:.1f}" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        f'font-size="16" font-weight="700" fill="#1D1D1F">{title}</text>'
    )
    elems.append(
        f'<text x="{ox + 22:.1f}" y="{oy + 50:.1f}" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        f'font-size="11.5" fill="#5C6270">{subtitle}</text>'
    )

    # Map viewport inside panel
    map_oy = oy + 58.0
    map_ph = ph - 118.0
    extent = city.geography["extent"] if city.geography else None

    def map_point(x: float, y: float) -> Tuple[float, float]:
        return _map_xy(x, y, ox, map_oy, pw, map_ph, extent=extent)

    clip_id = f"map-{int(ox)}-{int(oy)}"
    elems.append(f'<clipPath id="{clip_id}"><rect x="{ox}" y="{map_oy}" width="{pw}" height="{map_ph}"/></clipPath>')
    elems.append(f'<g clip-path="url(#{clip_id})">')

    # Smooth Qiantang River ribbon
    rpts = [map_point(rx, ry) for rx, ry in city.river_polyline]
    path_d = f"M {rpts[0][0]:.1f} {rpts[0][1]:.1f}"
    for i in range(1, len(rpts)):
        mx = (rpts[i - 1][0] + rpts[i][0]) * 0.5
        my = (rpts[i - 1][1] + rpts[i][1]) * 0.5
        path_d += f" Q {rpts[i - 1][0]:.1f} {rpts[i - 1][1]:.1f} {mx:.1f} {my:.1f}"
    path_d += f" L {rpts[-1][0]:.1f} {rpts[-1][1]:.1f}"
    elems.append(
        f'<path d="{path_d}" fill="none" stroke="#B7E1F4" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    elems.append(
        f'<path d="{path_d}" fill="none" stroke="#D7EFFA" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    if city.geography:
        lake = city.geography["lake"]
        for polygon in lake["polygons"]:
            rings = []
            for ring in polygon:
                points = " L ".join(f"{x:.1f} {y:.1f}" for x, y in (map_point(*point) for point in ring))
                rings.append(f"M {points} Z")
            path = " ".join(rings)
            elems.append(f'<path d="{path}" fill="#B4C9CE" stroke="#7898A3" fill-rule="evenodd"/>')
        x, y = map_point(*lake["label"])
        elems.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" fill="#284C58" font-size="13">{lake["name"]}</text>')
    elems.append("</g>")

    # Count shared edges so parallel lines offset cleanly like Mini Metro!
    edge_owners: Dict[Tuple[int, int], List[int]] = {}
    for ln in net.lines:
        for u, v in ln.edges():
            ek = (u, v) if u < v else (v, u)
            edge_owners.setdefault(ek, []).append(ln.line_id)

    # Draw metro lines
    for ln in net.lines:
        color, _ = LINE_COLORS[ln.line_id % len(LINE_COLORS)]
        for u, v in ln.edges():
            ek = (u, v) if u < v else (v, u)
            owners = edge_owners[ek]
            idx = owners.index(ln.line_id)
            offset = (idx - (len(owners) - 1) * 0.5) * 5.2

            su, sv = city.stations[u], city.stations[v]
            x1, y1 = map_point(su.x, su.y)
            x2, y2 = map_point(sv.x, sv.y)
            dx, dy = x2 - x1, y2 - y1
            length = max(math.hypot(dx, dy), 1e-6)
            nx, ny = -dy / length, dx / length
            x1 += nx * offset
            y1 += ny * offset
            x2 += nx * offset
            y2 += ny * offset

            # River tunnel dashed border highlight
            if city.crosses_river[u][v]:
                elems.append(
                    f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="#FFFFFF" stroke-width="8.2" stroke-linecap="round" opacity="0.85"/>'
                )
            elems.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{color}" stroke-width="5.2" stroke-linecap="round"/>'
            )

    # Draw stations on top
    for st in city.stations:
        sx, sy = map_point(st.x, st.y)
        is_transfer = len(ev.station_lines.get(st.id, [])) >= 2
        ov_ratio = ev.station_transfers.get(st.id, 0.0) / 1350.0
        elems.append(_station_svg(st, sx, sy, is_transfer, ov_ratio))

    # Bottom KPI Metrics strip
    by = oy + ph - 48.0
    elems.append(
        f'<rect x="{ox + 16:.1f}" y="{by:.1f}" width="{pw - 32:.1f}" height="36" rx="8" fill="#ECE7DC"/>'
    )
    loops = sum(1 for ln in net.lines if ln.is_loop)
    headline = (f"J(G) {ev.objective:.2f}  ·  通勤 {ev.avg_commute_min:.2f} min  ·  "
                f"地铁需求覆盖率 {ev.served_ratio * 100:.1f}%")
    detail = (f"造价 {ev.total_cost:.1f}/{city.budget_max:.0f}  ·  "
              f"过江隧道 {ev.num_tunnels}/{city.max_tunnels}  ·  环线 {loops}  ·  超载站 {ev.overloaded_hubs}")
    for offset, text in ((15, headline), (30, detail)):
        elems.append(
            f'<text x="{ox + pw * 0.5:.1f}" y="{by + offset:.1f}" text-anchor="middle" '
            f'font-family="Microsoft YaHei UI, sans-serif" font-size="11.5" font-weight="600" fill="#1D1D1F">{text}</text>'
        )
    return "\n".join(elems)


def render_comparison_svg(
    city: City,
    mst_net: MetroNetwork,
    mst_ev: EvalResult,
    opt_net: MetroNetwork,
    opt_ev: EvalResult,
    history: List[Tuple[int, float, float]],
    out_path: str,
) -> None:
    """Renders side-by-side Mini Metro comparison (MST Baseline vs Memetic-SA) + Convergence Chart."""
    total_w = 1320
    total_h = 820
    pw = 630
    ph = 600

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}">',
        f'<rect width="{total_w}" height="{total_h}" fill="#EAE5DB"/>',
        '<text x="660" y="34" text-anchor="middle" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        f'font-size="20" font-weight="800" fill="#1D1D1F">Mini Metro · {escape(city.name)} · 线网对照</text>',
    ]
    if city.geography:
        parts.append(
            '<a href="https://www.openstreetmap.org/copyright">'
            '<text x="1280" y="34" text-anchor="end" font-size="11" fill="#5C6270">© OpenStreetMap 贡献者</text></a>'
        )

    parts.append(
        _render_panel_svg(
            city,
            mst_net,
            mst_ev,
            "Baseline: Kruskal MST 骨干网 (Lec.8)",
            "按建设造价构建骨干树，再拆分为线路",
            20,
            52,
            pw,
            ph,
        )
    )
    parts.append(
        _render_panel_svg(
            city,
            opt_net,
            opt_ev,
            "Proposed: 免疫混合 Memetic + SA 引擎 (Lec.12-15)",
            "在建设限制内比较通勤、拥堵与综合目标",
            670,
            52,
            pw,
            ph,
        )
    )

    # Bottom convergence curve panel
    cy = 668
    ch = 136
    cw = 1280
    parts.append(
        f'<rect x="20" y="{cy}" width="{cw}" height="{ch}" rx="12" fill="#F7F5F0" stroke="#DDD8CE" stroke-width="1.5"/>'
    )
    parts.append(
        f'<text x="42" y="{cy + 24}" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        f'font-size="13.5" font-weight="700" fill="#1D1D1F">Memetic-SA 进化收敛曲线 (综合目标函数 J(G) vs 迭代代数)</text>'
    )
    if len(history) >= 2:
        max_gen = max(h[0] for h in history) or 1
        ys = [h[1] for h in history]
        y_min, y_max = min(ys) * 0.96, max(ys) * 1.03
        span = max(y_max - y_min, 1e-3)
        gx0, gx1 = 80.0, 1250.0
        gy0, gy1 = cy + 38.0, cy + ch - 22.0

        # Grid lines
        for frac in (0.0, 0.5, 1.0):
            yy = gy1 - frac * (gy1 - gy0)
            val = y_min + frac * span
            parts.append(f'<line x1="{gx0}" y1="{yy:.1f}" x2="{gx1}" y2="{yy:.1f}" stroke="#E0DAD0" stroke-width="1"/>')
            parts.append(
                f'<text x="{gx0 - 8}" y="{yy + 4:.1f}" text-anchor="end" font-family="Menlo, monospace" font-size="10" fill="#666">{val:.1f}</text>'
            )

        pts = []
        for g, obj, _ in history:
            px = gx0 + (g / max_gen) * (gx1 - gx0)
            py = gy1 - ((obj - y_min) / span) * (gy1 - gy0)
            pts.append(f"{px:.1f},{py:.1f}")
        parts.append(
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="#1D70B8" stroke-width="3.0" stroke-linejoin="round"/>'
        )
        # Mark start & end
        parts.append(
            f'<text x="{gx1 - 6}" y="{gy0 + 14}" text-anchor="end" font-family="Menlo, monospace" font-size="11.5" font-weight="700" fill="#2A9D8F">'
            f'Start Obj: {history[0][1]:.2f} -> Final Obj: {history[-1][1]:.2f} (Avg Commute: {opt_ev.avg_commute_min:.2f} min)</text>'
        )

    parts.append("</svg>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def render_interactive_html(
    city: City,
    snapshots: List[Tuple[str, MetroNetwork, EvalResult]],
    out_path: str,
) -> None:
    """
    Generates a standalone HTML5 interactive Mini Metro evolution + live moving trains viewer!
    Open directly in Safari/Chrome — zero server or libraries required!
    """
    payload = {
        "cityName": city.name,
        "budgetMax": city.budget_max,
        "maxTunnels": city.max_tunnels,
        "river": city.river_polyline,
        "geography": city.geography,
        "stations": [
            {"id": s.id, "name": s.name, "x": s.x, "y": s.y, "stype": s.stype}
            for s in city.stations
        ],
        "colors": [c[0] for c in LINE_COLORS],
        "snapshots": [
            {
                "label": label,
                "lines": [
                    {"id": ln.line_id, "stations": ln.stations, "isLoop": ln.is_loop}
                    for ln in net.lines
                ],
                "metrics": {
                    "objective": round(ev.objective, 2),
                    "commute": round(ev.avg_commute_min, 2),
                    "served": round(ev.served_ratio * 100.0, 1),
                    "cost": round(ev.total_cost, 1),
                    "tunnels": ev.num_tunnels,
                    "overloaded": ev.overloaded_hubs,
                    "loops": sum(1 for ln in net.lines if ln.is_loop),
                },
                "transfers": {str(k): round(v, 1) for k, v in ev.station_transfers.items()},
                "stationLines": {str(k): v for k, v in ev.station_lines.items()},
            }
            for label, net, ev in snapshots
        ],
    }

    attribution = (
        '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap 贡献者</a>'
        if city.geography else ""
    )
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"/>
<title>Mini Metro 智能线网生长引擎 — 交互演示</title>
<style>
  body {{ margin:0; font-family: -apple-system, "PingFang SC", sans-serif; background:#EAE5DB; color:#1D1D1F; display:flex; flex-direction:column; align-items:center; padding:18px; }}
  h2 {{ margin:0 0 8px 0; font-weight:800; letter-spacing:0.5px; }}
  .controls {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:12px; background:#F7F5F0; padding:10px 16px; border-radius:12px; box-shadow:0 2px 8px rgba(0,0,0,0.06); }}
  button {{ border:none; background:#1D70B8; color:white; padding:7px 14px; border-radius:8px; cursor:pointer; font-weight:600; font-size:13px; }}
  button.secondary {{ background:#4A5568; }}
  button.active {{ background:#E63946; }}
  .kpi {{ display:flex; gap:16px; font-family:Menlo, monospace; font-size:13px; font-weight:700; margin-bottom:10px; background:#F7F5F0; padding:9px 18px; border-radius:10px; }}
  canvas {{ background:#F7F5F0; border-radius:16px; box-shadow:0 6px 24px rgba(0,0,0,0.10); }}
</style>
</head>
<body>
  <h2>Mini Metro 城市地铁线网智能生长引擎 (Live Demo)</h2>
  <div class="controls" id="btnBar"></div>
  <div class="kpi" id="kpiBar"></div>
  <canvas id="metroCanvas" width="960" height="620"></canvas>
  {attribution}
<script>
const DATA = {json.dumps(payload, ensure_ascii=False)};
const canvas = document.getElementById('metroCanvas');
const ctx = canvas.getContext('2d');
let curIdx = DATA.snapshots.length - 1;
let autoPlaying = false;
let autoTimer = null;
let trainPhase = 0;

function mapXY(x, y) {{
  const pad = 56;
  if (DATA.geography) {{
    const [width, height] = DATA.geography.extent;
    const scale = Math.min((canvas.width - 2 * pad) / width, (canvas.height - 2 * pad) / height);
    return [canvas.width / 2 + (x - width / 2) * scale, canvas.height / 2 - (y - height / 2) * scale];
  }}
  return [
    pad + (x / 100) * (canvas.width - 2 * pad),
    canvas.height - pad - (y / 100) * (canvas.height - 2 * pad)
  ];
}}

function buildButtons() {{
  const bar = document.getElementById('btnBar');
  bar.innerHTML = '';
  DATA.snapshots.forEach((snap, idx) => {{
    const b = document.createElement('button');
    b.textContent = snap.label;
    b.className = idx === curIdx ? 'active' : 'secondary';
    b.onclick = () => {{ curIdx = idx; stopAuto(); buildButtons(); }};
    bar.appendChild(b);
  }});
  const playBtn = document.createElement('button');
  playBtn.textContent = autoPlaying ? '⏸ 暂停进化回放' : '▶ 自动播放进化史';
  playBtn.onclick = () => {{
    if (autoPlaying) {{ stopAuto(); buildButtons(); }}
    else {{
      autoPlaying = true;
      curIdx = 0;
      buildButtons();
      autoTimer = setInterval(() => {{
        curIdx = (curIdx + 1) % DATA.snapshots.length;
        buildButtons();
      }}, 1800);
    }}
  }};
  bar.appendChild(playBtn);
}}

function stopAuto() {{
  autoPlaying = false;
  if (autoTimer) {{ clearInterval(autoTimer); autoTimer = null; }}
}}

function drawStation(st, isTransfer, ovRatio) {{
  const [sx, sy] = mapXY(st.x, st.y);
  if (ovRatio > 1.0) {{
    ctx.beginPath();
    ctx.arc(sx, sy, 17 + Math.min(ovRatio - 1.0, 1.4) * 9, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(230, 57, 70, 0.22)';
    ctx.fill();
  }}
  if (isTransfer) {{
    ctx.beginPath();
    ctx.arc(sx, sy, 12, 0, Math.PI * 2);
    ctx.fillStyle = '#F7F5F0';
    ctx.fill();
    ctx.lineWidth = 2.2;
    ctx.strokeStyle = '#222';
    ctx.stroke();
  }}
  ctx.lineWidth = 2.6;
  ctx.strokeStyle = '#1D1D1F';
  ctx.fillStyle = st.stype === 'star' ? '#FFF8E1' : '#FFFFFF';
  ctx.beginPath();
  if (st.stype === 'circle') {{
    ctx.arc(sx, sy, 7.2, 0, Math.PI * 2);
  }} else if (st.stype === 'square') {{
    ctx.rect(sx - 6.8, sy - 6.8, 13.6, 13.6);
  }} else if (st.stype === 'triangle') {{
    ctx.moveTo(sx, sy - 8.8);
    ctx.lineTo(sx - 7.8, sy + 6.2);
    ctx.lineTo(sx + 7.8, sy + 6.2);
    ctx.closePath();
  }} else {{
    for (let k = 0; k < 10; k++) {{
      const ang = -Math.PI / 2 + k * Math.PI / 5;
      const r = k % 2 === 0 ? 10 : 4.6;
      const px = sx + r * Math.cos(ang), py = sy + r * Math.sin(ang);
      if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }}
    ctx.closePath();
  }}
  ctx.fill();
  ctx.stroke();

  ctx.font = '600 11.5px -apple-system, "PingFang SC", sans-serif';
  ctx.textAlign = 'center';
  ctx.lineWidth = 3.5;
  ctx.strokeStyle = '#F7F5F0';
  ctx.strokeText(st.name, sx, sy + 21);
  ctx.fillStyle = '#2B2D42';
  ctx.fillText(st.name, sx, sy + 21);
}}

function draw() {{
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const snap = DATA.snapshots[curIdx];
  const m = snap.metrics;
  document.getElementById('kpiBar').textContent =
    `[${{snap.label}}]  平均通勤: ${{m.commute}} min  |  覆盖率: ${{m.served}}%  |  造价: ${{m.cost}}/${{DATA.budgetMax}}  |  过江隧道: ${{m.tunnels}}/${{DATA.maxTunnels}}  |  环线数: ${{m.loops}}  |  爆仓换乘站: ${{m.overloaded}}`;

  // River
  const rpts = DATA.river.map(p => mapXY(p[0], p[1]));
  ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  [ [32, '#B7E1F4'], [18, '#D7EFFA'] ].forEach(([w, c]) => {{
    ctx.beginPath();
    ctx.moveTo(rpts[0][0], rpts[0][1]);
    for (let i = 1; i < rpts.length; i++) ctx.lineTo(rpts[i][0], rpts[i][1]);
    ctx.lineWidth = w; ctx.strokeStyle = c; ctx.stroke();
  }});

  if (DATA.geography) {{
    const lake = DATA.geography.lake;
    ctx.beginPath();
    for (const polygon of lake.polygons) {{
      for (const ring of polygon) {{
        ctx.moveTo(...mapXY(...ring[0]));
        for (const point of ring.slice(1)) ctx.lineTo(...mapXY(...point));
        ctx.closePath();
      }}
    }}
    ctx.fillStyle = "#B4C9CE";
    ctx.fill("evenodd");
    ctx.strokeStyle = "#7898A3";
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = "#284C58";
    ctx.font = '600 14px "Microsoft YaHei UI", sans-serif';
    ctx.textAlign = "center";
    ctx.fillText(lake.name, ...mapXY(...lake.label));
  }}

  // Shared edge counts for parallel offset
  const edgeOwners = {{}};
  snap.lines.forEach(ln => {{
    const st = ln.stations;
    const n = st.length;
    for (let i = 0; i < (ln.isLoop ? n : n - 1); i++) {{
      const u = st[i], v = st[(i + 1) % n];
      const key = u < v ? `${{u}}-${{v}}` : `${{v}}-${{u}}`;
      if (!edgeOwners[key]) edgeOwners[key] = [];
      edgeOwners[key].push(ln.id);
    }}
  }});

  // Draw lines + animated trains!
  snap.lines.forEach(ln => {{
    const color = DATA.colors[ln.id % DATA.colors.length];
    const st = ln.stations;
    const n = st.length;
    if (n < 2) return;
    const segs = [];
    for (let i = 0; i < (ln.isLoop ? n : n - 1); i++) {{
      const u = st[i], v = st[(i + 1) % n];
      const key = u < v ? `${{u}}-${{v}}` : `${{v}}-${{u}}`;
      const owners = edgeOwners[key];
      const off = (owners.indexOf(ln.id) - (owners.length - 1) * 0.5) * 5.8;
      const [x1, y1] = mapXY(DATA.stations[u].x, DATA.stations[u].y);
      const [x2, y2] = mapXY(DATA.stations[v].x, DATA.stations[v].y);
      const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1;
      const nx = -dy / L, ny = dx / L;
      const ax = x1 + nx * off, ay = y1 + ny * off, bx = x2 + nx * off, by = y2 + ny * off;
      segs.push([ax, ay, bx, by, L]);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by);
      ctx.lineWidth = 6.2; ctx.strokeStyle = color; ctx.stroke();
    }}

    // Animate 2 trains per line
    const totalLen = segs.reduce((s, g) => s + g[4], 0) || 1;
    for (let tr = 0; tr < 2; tr++) {{
      let p = ((trainPhase * 0.9 + tr * 0.5 + ln.id * 0.17) % 1.0);
      if (!ln.isLoop) p = p < 0.5 ? p * 2 : (1 - p) * 2;
      let dist = p * totalLen;
      for (const [ax, ay, bx, by, L] of segs) {{
        if (dist <= L) {{
          const t = dist / L;
          const tx = ax + (bx - ax) * t, ty = ay + (by - ay) * t;
          const ang = Math.atan2(by - ay, bx - ax);
          ctx.save();
          ctx.translate(tx, ty); ctx.rotate(ang);
          ctx.fillStyle = color; ctx.strokeStyle = '#FFFFFF'; ctx.lineWidth = 2;
          ctx.beginPath(); ctx.roundRect(-9, -5.5, 18, 11, 3); ctx.fill(); ctx.stroke();
          ctx.restore();
          break;
        }}
        dist -= L;
      }}
    }}
  }});

  // Draw stations
  DATA.stations.forEach(st => {{
    const isT = (snap.stationLines[String(st.id)] || []).length >= 2;
    const ov = (snap.transfers[String(st.id)] || 0) / 1350.0;
    drawStation(st, isT, ov);
  }});

  trainPhase += 0.0022;
  requestAnimationFrame(draw);
}}

buildButtons();
draw();
</script>
</body>
</html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)


def render_complexity_svg(
    records: List[Tuple[int, int, float, float]], out_path: str
) -> None:
    """
    Exp 1 Chart: Sparse Handwritten-Heap Dijkstra O(N*E log V) vs Floyd-Warshall O(V^3).
    records: [(N_stations, V_expanded, ms_dijkstra, ms_floyd), ...]
    """
    w, h = 880, 420
    gx0, gx1 = 85.0, 825.0
    gy0, gy1 = 68.0, 345.0
    max_ms = max(max(r[2], r[3]) for r in records) * 1.12
    xs = [r[0] for r in records]
    x_min, x_max = min(xs), max(xs)
    x_span = max(x_max - x_min, 1)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" fill="#F7F5F0" rx="12"/>',
        '<text x="440" y="34" text-anchor="middle" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        'font-size="17" font-weight="800" fill="#1D1D1F">实验 1：稀疏分层换乘图复杂度对比 — 手写堆 Dijkstra vs Floyd-Warshall</text>',
        '<text x="440" y="54" text-anchor="middle" font-family="Menlo, monospace" font-size="11.5" fill="#555">'
        'O(N · E log V) vs O(V^3) on Expanded Transfer Graph (Pure Python)</text>',
    ]

    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        yy = gy1 - frac * (gy1 - gy0)
        val = frac * max_ms
        parts.append(f'<line x1="{gx0}" y1="{yy:.1f}" x2="{gx1}" y2="{yy:.1f}" stroke="#DFD9CE" stroke-width="1"/>')
        parts.append(
            f'<text x="{gx0 - 10}" y="{yy + 4:.1f}" text-anchor="end" font-family="Menlo, monospace" font-size="10.5" fill="#555">{val:.1f} ms</text>'
        )

    pts_d, pts_f = [], []
    for n_st, v_exp, ms_d, ms_f in records:
        px = gx0 + ((n_st - x_min) / x_span) * (gx1 - gx0)
        pyd = gy1 - (ms_d / max_ms) * (gy1 - gy0)
        pyf = gy1 - (ms_f / max_ms) * (gy1 - gy0)
        pts_d.append((px, pyd, ms_d))
        pts_f.append((px, pyf, ms_f))
        parts.append(
            f'<text x="{px:.1f}" y="{gy1 + 20}" text-anchor="middle" font-family="Menlo, monospace" font-size="10.5" fill="#333">N={n_st}</text>'
        )
        parts.append(
            f'<text x="{px:.1f}" y="{gy1 + 34}" text-anchor="middle" font-family="Menlo, monospace" font-size="9.5" fill="#777">(V={v_exp})</text>'
        )

    parts.append(
        f'<polyline points="{" ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts_f)}" fill="none" stroke="#E63946" stroke-width="3.2"/>'
    )
    parts.append(
        f'<polyline points="{" ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts_d)}" fill="none" stroke="#2A9D8F" stroke-width="3.2"/>'
    )
    for px, py, ms in pts_f:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="#E63946"/>')
        parts.append(f'<text x="{px:.1f}" y="{py - 9:.1f}" text-anchor="middle" font-family="Menlo, monospace" font-size="10" fill="#B91C1C">{ms:.1f}</text>')
    for px, py, ms in pts_d:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="#2A9D8F"/>')
        parts.append(f'<text x="{px:.1f}" y="{py + 15:.1f}" text-anchor="middle" font-family="Menlo, monospace" font-size="10" fill="#1F7A6E">{ms:.1f}</text>')

    # Legend
    parts.append('<rect x="110" y="78" width="290" height="52" rx="8" fill="#FFFFFF" fill-opacity="0.9" stroke="#DDD"/>')
    parts.append('<line x1="124" y1="95" x2="154" y2="95" stroke="#E63946" stroke-width="3.2"/>')
    parts.append('<text x="162" y="99" font-family="PingFang SC, sans-serif" font-size="11.5" font-weight="600" fill="#222">Floyd-Warshall O(V^3) (Lec.7 DP)</text>')
    parts.append('<line x1="124" y1="116" x2="154" y2="116" stroke="#2A9D8F" stroke-width="3.2"/>')
    parts.append('<text x="162" y="120" font-family="PingFang SC, sans-serif" font-size="11.5" font-weight="600" fill="#222">手写最小堆 Dijkstra O(N·E log V) (Lec.5+8)</text>')

    parts.append("</svg>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def render_ablation_svg(
    curves: List[Tuple[str, str, List[Tuple[int, float, float]]]],
    div_no_imm: List[Tuple[int, float]],
    div_with_imm: List[Tuple[int, float]],
    out_path: str,
) -> None:
    """Exp 4 Chart: Left = 4-Stage Ablation Convergence; Right = Population Jaccard Diversity."""
    w, h = 1160, 430
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" fill="#EAE5DB"/>',
        '<text x="580" y="32" text-anchor="middle" font-family="PingFang SC, Helvetica Neue, sans-serif" '
        'font-size="18" font-weight="800" fill="#1D1D1F">实验 4：四阶消融收敛曲线与种群多样性</text>',
    ]

    # Left Panel: Ablation Convergence
    parts.append('<rect x="20" y="48" width="590" height="362" rx="12" fill="#F7F5F0" stroke="#DDD8CE"/>')
    parts.append('<text x="315" y="74" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="13.5" font-weight="700" fill="#222">(a) 目标函数 J(G) 四阶消融对比</text>')
    gx0, gx1, gy0, gy1 = 78.0, 585.0, 92.0, 368.0
    all_y = [pt[1] for _, _, hist in curves for pt in hist]
    y_min, y_max = min(all_y) * 0.96, max(all_y) * 1.03
    y_span = max(y_max - y_min, 1e-3)
    max_g = max(pt[0] for _, _, hist in curves for pt in hist) or 1

    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        yy = gy1 - frac * (gy1 - gy0)
        parts.append(f'<line x1="{gx0}" y1="{yy:.1f}" x2="{gx1}" y2="{yy:.1f}" stroke="#E2DDD2"/>')
        parts.append(f'<text x="{gx0 - 6}" y="{yy + 4:.1f}" text-anchor="end" font-family="Menlo, monospace" font-size="10" fill="#555">{y_min + frac * y_span:.1f}</text>')

    for idx, (label, color, hist) in enumerate(curves):
        pts = [
            f"{gx0 + (g / max_g) * (gx1 - gx0):.1f},{gy1 - ((obj - y_min) / y_span) * (gy1 - gy0):.1f}"
            for g, obj, _ in hist
        ]
        parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.8"/>')
        ly = 104 + idx * 20
        parts.append(f'<line x1="360" y1="{ly}" x2="386" y2="{ly}" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text x="394" y="{ly + 4}" font-family="PingFang SC, sans-serif" font-size="11" font-weight="600" fill="#222">{label} ({hist[-1][1]:.2f})</text>')

    # Right Panel: Jaccard Diversity
    parts.append('<rect x="630" y="48" width="510" height="362" rx="12" fill="#F7F5F0" stroke="#DDD8CE"/>')
    parts.append('<text x="885" y="74" text-anchor="middle" font-family="PingFang SC, sans-serif" font-size="13.5" font-weight="700" fill="#222">(b) 免疫浓度抑制对种群拓扑多样性的维持</text>')
    dx0, dx1, dy0, dy1 = 688.0, 1115.0, 92.0, 368.0
    max_dg = max(p[0] for p in div_with_imm) or 1
    max_d = max(max(p[1] for p in div_no_imm), max(p[1] for p in div_with_imm), 0.5) * 1.1

    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        yy = dy1 - frac * (dy1 - dy0)
        parts.append(f'<line x1="{dx0}" y1="{yy:.1f}" x2="{dx1}" y2="{yy:.1f}" stroke="#E2DDD2"/>')
        parts.append(f'<text x="{dx0 - 6}" y="{yy + 4:.1f}" text-anchor="end" font-family="Menlo, monospace" font-size="10" fill="#555">{frac * max_d:.2f}</text>')

    for label, color, dhist, ly in [
        ("无免疫抑制", "#A86F0C", div_no_imm, 108),
        ("开启免疫抑制", "#1D70B8", div_with_imm, 130),
    ]:
        pts = [
            f"{dx0 + (g / max_dg) * (dx1 - dx0):.1f},{dy1 - (d / max_d) * (dy1 - dy0):.1f}"
            for g, d in dhist
        ]
        parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.8"/>')
        parts.append(f'<line x1="875" y1="{ly}" x2="901" y2="{ly}" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text x="909" y="{ly + 4}" font-family="PingFang SC, sans-serif" font-size="11" font-weight="600" fill="#222">{label}</text>')

    parts.append("</svg>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
