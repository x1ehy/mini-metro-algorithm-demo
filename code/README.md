# 《Mini Metro》城市地铁线网智能生长引擎

> 《算法设计与智能计算》课程大作业完整代码（**100% 纯 Python 标准库，零外部算法库依赖**）

## 快速运行

### 1. 一键快速演示（约 4~6 秒，推荐课堂展示）
```bash
# 杭州钱塘江模拟城 (28 站)
python3 code/demo.py

# 双核跨江城 (24 站)
python3 code/demo.py twin

# 运行并自动用浏览器打开实时列车交互动画
python3 code/demo.py hangzhou --open
```

### 2. 一键复现报告中全部 4 组基准与消融实验（约 40 秒）
```bash
python3 code/experiments/run_benchmarks.py
```
运行后将自动在 `code/outputs/` 与 `pre/` 下生成：
- `exp1_complexity.svg`：稀疏手写堆 Dijkstra vs Floyd-Warshall 复杂度实测曲线
- `exp3_hangzhou_comparison.svg` & `exp3_twin_river_comparison.svg`：《Mini Metro》矢量对比图与收敛曲线
- `exp4_ablation.svg`：四阶消融收敛曲线 + 免疫浓度抑制多样性曲线
- `pre/mini_metro_demo.html`：课堂展示用交互式 HTML5 进化回放 + 实时列车动画
- `benchmark_results.json`：完整实验原始数据

## 目录结构与三人分工

```text
code/
├── core/
│   ├── city_model.py        # [同学 A] 城市/河流地理建模、跨江判定、引力模型 OD 客流
│   ├── evaluator.py         # [同学 A] 纯手写最小堆、分层换乘图 Dijkstra、Floyd、BPR 拥堵与抗毁性
│   └── baselines.py         # [同学 A] 并查集 Kruskal MST 骨干网 + 需求驱动贪心基线
├── solvers/
│   ├── branch_bound.py      # [同学 B] 小规模精确分支界限法 (Lec.10 NP-Hard 极限验证)
│   ├── aco_metro.py         # [同学 B] 拥堵反反馈仿生蚁群算法 (Lec.13 ACO)
│   └── memetic_metro.py     # [同学 C] 可配置四阶消融引擎 (GA + SA 局部拓扑 + 成环 + 免疫浓度抑制)
├── experiments/
│   └── run_benchmarks.py    # [全员] 四组自动化基准与消融实验
├── viz/
│   └── svg_renderer.py      # [同学 C] 零依赖《Mini Metro》矢量 SVG 与 HTML5 实时列车渲染器
└── demo.py                  # [全员] 一键演示入口
```
