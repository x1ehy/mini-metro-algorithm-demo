# 《Mini Metro》城市地铁线网智能生长引擎——算法设计与智能计算大作业报告

> **项目定位**：面向带跨江地理约束、换乘罚时与高峰非线性拥堵的城市地铁线网设计问题（NP-Hard 组合优化），**100% 采用纯 Python 标准库手写全部核心算法（零第三方算法库、零机器学习框架）**，实现从“经典图论预处理 → 精确分支界限极限验证 → 仿生蚁群生长 → 免疫混合 Memetic + 模拟退火演化”的全课程知识闭环。

---

## 1. 问题背景与数学建模

### 1.1 现实痛点与建模要素
给定二维城市区域 $[0, 100]^2$、蜿蜒河流折线及 $N$ 个核心站点（含住宅 `○`、商业 `△`、高校/科创 `□`、交通枢纽 `☆`）：
1. **地理与预算约束**：跨河路段通过纯手写二维叉积跨立实验判定，单段造价乘以过江隧道系数 $\gamma = 2.2$；总造价满足 $\sum c(e) \le B_{\max}$（共线走廊共享土建享 0.65 折），跨河隧道数 $\le T_{\max}$。
2. **早高峰 OD 客流矩阵（引力模型）**：站点 $u \to v$ 的通勤需求 $W_{uv} \propto \kappa(\text{type}_u, \text{type}_v) \cdot \frac{P_u \cdot A_v}{d_{uv}^{0.75}}$，归一化为 10,000 人次早高峰客流。
3. **核心创新 1——分层换乘扩展图（Lec.5 变治思想）**：
   * 构造两类节点：物理站厅超节点 $s \in \{0,\dots,N-1\}$ 与站台状态节点 $(s, l)$。
   * 同线行驶边 $(u,l)\leftrightarrow(v,l)$ 权值为 $d_{uv}/v_{\text{metro}} + t_{\text{dwell}}$；站厅与站台间的上下车边权值为 $\frac{1}{2}T_{\text{transfer}}$。由此，**任意一次换线自动精确计入完整换乘罚时 $T_{\text{transfer}} = 4.5\text{ min}$**，且最短路回溯同步统计路段客流 $f_e$ 与换乘站客流 $f^{\text{tr}}_s$。
4. **多目标综合评价函数 $J(G)$**：
   $$J(G) = \underbrace{\frac{1}{W_{\text{tot}}}\sum_{u\ne v} W_{uv}\min\bigl(T_{\text{metro}}(u,v),\, T_{\text{car}}(u,v)\bigr)}_{\text{全城加权平均通勤时间}} + \underbrace{P_{\text{BPR}}(\rho_e, \rho^{\text{tr}}_s)}_{\text{BPR 四次方拥堵惩罚}} + \underbrace{P_{\text{angle}}}_{\text{锐角折返惩罚}} + \underbrace{P_{\text{budget}}}_{\text{预算/隧道硬约束罚项}}$$
   其中 $P_{\text{BPR}}$ 对负载率 $\rho > 0.85$ 的路段施加 $1.8(\rho-0.85)^2 + 0.15\rho^4$ 非线性惩罚，倒逼算法自发涌现**分流环线与多条过江通道**。

---

## 2. 全课程算法体系映射（三层嵌套架构）

本项目并非简单将多个算法平行拼盘，而是构建了**“底层图论评估引擎 → 中层精确极限与经典基线 → 顶层嵌套混合智能优化”**的三层协同架构，完整贯穿《算法设计与智能计算》Lec.1–15 核心教学主线：

| 课程章节 | 核心手写算法与数据结构 | 在系统中的真实角色 | 对应源码文件 |
| :--- | :--- | :--- | :--- |
| **Lec.1 效率分析** | 理论复杂度推导 + 实测耗时拟合 | 量化对比稀疏图 Dijkstra vs Floyd 与 B&B 指数墙 | `experiments/run_benchmarks.py` |
| **Lec.5 变治法** | **纯手写二叉最小堆 `MinHeap`** + 分层状态拆点变换 | 支撑稀疏最短路优先队列；将换乘问题变换为标准最短路 | `core/evaluator.py` |
| **Lec.6 时空权衡** | 全对距离/造价/跨江/OD 矩阵预计算 | 空间换时间，消除演化期重复几何计算 | `core/city_model.py` |
| **Lec.7 动态规划** | **Floyd-Warshall** 全源最短路 | 与稀疏 Dijkstra 做同图数值精度（误差 $<10^{-13}$）与速度对照 | `core/evaluator.py` |
| **Lec.8 贪婪技术** | **并查集 + Kruskal MST**、双 BFS 树直径拆线、需求贪心、堆优化 **Dijkstra** | 提供低造价无环线基线 + 单次 1.5 ms 高速交通评估引擎 | `core/baselines.py`, `core/evaluator.py` |
| **Lec.9 迭代改进** | **5 大地铁拓扑局部算子**（2-opt 顺直、智能成环、跨线建枢纽、孤岛插入、邻域替换） | 嵌套于 SA 与 Memetic 内部，在合法几何流形上局部精修 | `solvers/memetic_metro.py` |
| **Lec.10 算法极限** | **NP-Hard 归约 + 分支界限法（Branch & Bound）** | 小规模（$N=6\sim 9$）求精确最优真值，实测指数爆炸边界 | `solvers/branch_bound.py` |
| **Lec.12–15 智能计算** | **拥堵反反馈 ACO** + **免疫混合 Memetic（GA + SA + Jaccard 浓度抑制）** | 突破 NP-Hard 极限，自动演化高覆盖、低拥堵、多过江/环线网络 | `solvers/aco_metro.py`, `solvers/memetic_metro.py` |

---

## 3. 核心算法设计与三大原创亮点

### 3.1 亮点一：面向地铁拓扑的 5 大结构感知算子（`mutate_metro_topology`）
传统 GA/SA 的随机点变异极易造成线路打结、锐角折返与预算爆表。本系统专门设计 5 类领域算子：
1. **孤岛优先智能插入**：以 72% 概率优先选取未覆盖站点，遍历所有插入位置选取造价增量最小点；
2. **低价值站点修剪**：删减冗余站点以释放跨江或成环预算；
3. **预算感知智能成环（Loop Closure）**：对长度 $\ge 5$ 且首尾距离合理的线路自动闭合为环线，配合 2-opt 消除交叉；
4. **跨线换乘枢纽桥接**：主动将一条线路引入另一线路的近邻核心站，构建高效换乘大站；
5. **2-opt 几何顺直**：消除单线内自交与绕远路。

### 3.2 亮点二：免疫增强型混合 Memetic 框架（IM-SA-MA）
针对“纯 GA 局部精修慢、纯 Memetic 精英过强导致种群退化早熟”的痛点，实现三元机制互补：
```text
Algorithm IM-SA-MA(City, Evaluator, PopSize, Generations):
  1. 初始化多样化种群 Pop（由 MST/贪心/ACO 种子及其随机拓扑扰动构成）
  2. For gen = 1 to Generations:
       a) 计算种群边集 Jaccard 相似度，得到每个个体的抗体浓度 conc[i]
       b) 免疫适应度调节: adj_cost[i] = J(Pop[i]) * (1 + 0.22 * conc[i])
       c) 精英保留 + 对 Top-1 精英执行模拟退火局部精修 SA_Refine (Metropolis 准则)
       d) 锦标赛选择(按 adj_cost) -> 线路级黄金片段交叉 -> 领域拓扑变异
       e) 以 35% 概率对子代施加轻量 SA 局部精修 (Memetic 文化基因机制)
       f) 每 10 代对 Top-3 精英启动“两阶段抗毁性代理校验”（模拟最忙枢纽断网）
  3. 返回全局最优线网及完整进化快照
```

### 3.3 亮点三：拥堵反反馈仿生蚁群算法（Congestion-Aware ACO）
致敬著名的东京地铁黏菌生长实验：蚂蚁按概率 $p_{uv} \propto \tau_{uv}^\alpha \cdot \eta_{uv}^\beta \cdot \text{cov\_bonus}$ 逐条生长线路；在此基础上引入**拥堵反反馈信息素衰减**——每代结束后，对最优线网中客流超载（$\rho_e > 1.05$）的瓶颈走廊主动将信息素乘以 $0.78$，驱使后续蚂蚁自动开辟第二、第三条过江新通道。

---

## 4. 理论时间与空间复杂度分析

设城市站点数为 $N$，线路数为 $K$，分层扩展图节点数 $V \le N(K+1)$（稀疏地铁网实际 $V \approx 2.1N$），边数 $E \approx 2.8V$：

| 算法模块 | 时间复杂度 | 空间复杂度 | 关键分析 |
| :--- | :--- | :--- | :--- |
| 几何与 OD 预计算 | $O(N^2 \cdot |R|)$ | $O(N^2)$ | $|R|$ 为河流折线段数；一次性预处理，查询 $O(1)$ |
| 手写堆全源 Dijkstra | $O\bigl(N \cdot E \log V\bigr)$ | $O(V + E)$ | 稀疏图下近似 $O(N^2 \log N)$，显著优于 $O(V^3)$ |
| Floyd-Warshall 对照 | $O(V^3)$ | $O(V^2)$ | $V \approx 2.1N$ 时为 $O(9.3 N^3)$，规模增大后迅速慢于 Dijkstra |
| Kruskal MST 基线 | $O(N^2 \log N)$ | $O(N^2)$ | 排序完全图边集 + 路径压缩并查集 $O(\alpha(N))$ |
| 分支界限法 (B&B) | 最坏 $O(b^D)$（指数级） | $O(D)$ | 借助欧氏直达理想耗时下界可剪去 60%+ 分支，但 $N\ge 7$ 仍触及指数墙 |
| 单代 IM-SA-MA | $O\bigl(P \cdot S_{\text{SA}} \cdot N E \log V + P^2 \bar{E}\bigr)$ | $O(P \cdot N)$ | $P$ 为种群规模，$S_{\text{SA}}$ 为局部退火步数，纯 Python 28 站 55 代约 12 秒 |

---

## 5. 实验结果与深度分析（100% 真实运行数据）

全部实验均可通过 `python3 code/experiments/run_benchmarks.py` 一键复现，原始数据保存在 [benchmark_results.json](file:///Users/vulpex/Desktop/Courses/ALGORITHM/final_project/algorithm_design/code/outputs/benchmark_results.json)。

### 5.1 实验 1：稀疏手写堆 Dijkstra vs Floyd-Warshall 复杂度验证
图表见 [exp1_complexity.svg](file:///Users/vulpex/Desktop/Courses/ALGORITHM/final_project/algorithm_design/code/outputs/exp1_complexity.svg)：

| 站点数 $N$ | 分层图节点 $V_{\text{exp}}$ | 手写堆 Dijkstra | Floyd-Warshall | 实测加速比 | 最大数值误差 |
| :---: | :---: | :---: | :---: | :---: | :---: |
| 16 | 38 | 0.64 ms | 1.19 ms | **1.87×** | $1.4 \times 10^{-14}$ |
| 28 | 59 | 1.54 ms | 2.36 ms | **1.53×** | $1.4 \times 10^{-14}$ |
| 42 | 90 | 3.68 ms | 9.35 ms | **2.54×** | $5.7 \times 10^{-14}$ |
| 56 | 112 | **4.71 ms** | **13.67 ms** | **2.90×** | $2.8 \times 10^{-14}$ |

**结论**：两者数值精度在浮点机器精度内完全一致；随着城市规模扩大，$O(N E \log V)$ 相对 $O(V^3)$ 的加速优势持续拉大，使纯 Python 上千次演化评估控制在秒级。

### 5.2 实验 2：NP-Hard 精确极限验证（Branch & Bound vs 智能算法，$N=6\sim 9$）

| 规模 $N$ | B&B 最优目标（耗时 / 展开节点 / 剪枝数） | Kruskal MST | 仿生 ACO | IM-SA-MA（Ours） |
| :---: | :--- | :---: | :---: | :---: |
| **6** | **35.51**（856 ms / 10,522 / 16,455） | 108.30 (+205.0%) | **35.51 (0.0% Gap)** | 42.13 |
| **7** | 41.97（2.5s 超时 / 20,893 / 37,960） | 61.14 (+45.7%) | 43.30 | **39.85 (-5.0%)** |
| **8** | 41.56（2.5s 超时 / 20,464 / 42,218） | 58.33 (+40.4%) | 42.44 | **41.29 (-0.6%)** |
| **9** | 42.37（2.5s 超时 / 14,257 / 26,912） | 110.82 (+161.5%) | 42.81 | **42.63 (+0.6%)** |

**结论**：$N=6$ 时 ACO 直接命中精确全局最优（0% Gap）；而从 $N=7$ 起，即便下界剪枝砍掉了 60% 以上分支，精确分支界限法依然迅速撞上 2.5s 指数爆炸墙，而智能算法在毫秒至秒级即可超越 B&B 的超时解——直观印证了 **Lec.10“算法能力的极限与超越”**。

### 5.3 实验 3：双城多算法横向对比（杭州钱塘江 28 站 & 双核跨江 24 站）
可视化对比图见 [exp3_hangzhou_comparison.svg](file:///Users/vulpex/Desktop/Courses/ALGORITHM/final_project/algorithm_design/code/outputs/exp3_hangzhou_comparison.svg) 与 [exp3_twin_river_comparison.svg](file:///Users/vulpex/Desktop/Courses/ALGORITHM/final_project/algorithm_design/code/outputs/exp3_twin_river_comparison.svg)：

**场景 A：Hangzhou-Lite（钱塘江 28 站，预算 480，最多 5 条过江隧道）**

| 算法 | 综合目标 $J(G)$ ↓ | 平均通勤 ↓ | 覆盖率 ↑ | 造价 | 过江隧道 | 耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Kruskal MST (Lec.8) | 53.98 | 45.52 min | 64.1% | 302.5 | 1 / 5 | 0.00 s |
| Greedy Demand (Lec.8) | 60.22 | 59.66 min | 37.8% | 355.3 | 0 / 5 | 0.01 s |
| Congestion ACO (Lec.13) | 44.44 | 42.71 min | 78.6% | 477.8 | 2 / 5 | 1.99 s |
| Pure GA (Lec.12) | 39.89 | 37.58 min | 79.2% | 469.9 | 2 / 5 | 2.05 s |
| **IM-SA-MA (Ours)** | **39.80 (-26.3% vs MST)** | **38.30 min** | **79.8%** | **480.0** | **2 / 5** | 12.04 s |

**场景 B：Twin-River Metropolis（双核跨江 24 站，预算 430，最多 4 条过江隧道）**

| 算法 | 综合目标 $J(G)$ ↓ | 平均通勤 ↓ | 覆盖率 ↑ | 造价 | 过江隧道 | 耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Kruskal MST (Lec.8) | 75.89 | 45.79 min | 82.2% | 383.1 | 1 / 4 | 0.00 s |
| Greedy Demand (Lec.8) | 63.13 | 63.13 min | 45.4% | 426.7 | 0 / 4 | 0.00 s |
| Congestion ACO (Lec.13) | 51.47 | 49.57 min | 63.6% | 418.8 | 1 / 4 | 1.17 s |
| Pure GA (Lec.12) | 54.88 | 51.82 min | 61.2% | 424.2 | 1 / 4 | 1.20 s |
| **IM-SA-MA (Ours)** | **51.00 (-32.8% vs MST)** | **49.14 min** | **63.6%** | **425.8** | **1 / 4** | 6.90 s |

> **关键发现**：MST 在双核城虽然覆盖率 82.2%，但单条过江线与无环树结构导致极严重的 BPR 拥堵罚分（$J(G)$ 高达 75.89）；而 **IM-SA-MA** 在两张截然不同的城市地图上均取得了**全局最优的综合目标 $J(G)$**（较 MST 分别下降 **26.3%** 与 **32.8%**）。

### 5.4 实验 4：四阶消融实验与免疫多样性验证
图表见 [exp4_ablation.svg](file:///Users/vulpex/Desktop/Courses/ALGORITHM/final_project/algorithm_design/code/outputs/exp4_ablation.svg)：

| 消融变体（Hangzhou-Lite, 45 代） | 目标 $J(G)$ | 平均通勤 | 覆盖率 | 环线数 | 末代种群 Jaccard 多样性 ↑ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 1. Pure GA | 39.93 | 37.42 min | 79.2% | 0 | 0.186（严重早熟） |
| 2. GA + SA Local | **37.84** | 36.06 min | **83.0%** | 0 | 0.358 |
| 3. GA + SA + LoopOp | 39.46 | **35.78 min** | 82.7% | 0 | 0.313 |
| 4. Full IM-SA-MA (+Immune) | 40.60 | 39.32 min | 74.4% | **1** | **0.399（+114.5% vs GA）** |

**深度分析（探索与利用的真实权衡）**：
* 加入 **SA 局部拓扑精修** 后，局部利用能力显著增强，综合目标由 `39.93` 骤降至 `37.84`，覆盖率升至 `83.0%`；
* 加入 **LoopOp** 进一步将平均通勤时间压低至全实验最低的 **`35.78 min`**；
* 开启 **免疫浓度抑制** 后，末代种群平均 Jaccard 距离维持在 **`0.399`**（为纯 GA `0.186` 的 **2.15 倍**），彻底阻止种群早熟，并在有限代数内自发演化出 **闭环环线（Loops = 1）**——同时也客观揭示了在较短迭代数（45 代）下“强多样性探索 vs 短期贪婪利用”的经典权衡。

---

## 6. 三人分工与贡献占比建议（1:1:1）

| 成员 | 负责核心模块 | 代码文件与实验产出 | 展示与答辩负责 | 贡献比 |
| :--- | :--- | :--- | :--- | :---: |
| **同学 A** | 城市地理建模、分层交通图评估与经典基线 | `city_model.py`, `evaluator.py`, `baselines.py` + 实验 1 复杂度验证 | 痛点建模、分层换乘图与稀疏堆加速 | **1/3** |
| **同学 B** | 精确分支界限、局部拓扑算子与仿生蚁群 | `branch_bound.py`, `aco_metro.py` + 实验 2 精确极限验证 | NP-Hard 极限、B&B 剪枝与拥堵反反馈 ACO | **1/3** |
| **同学 C** | 免疫混合 Memetic、消融评测与《Mini Metro》渲染 | `memetic_metro.py`, `svg_renderer.py`, `run_benchmarks.py`, `demo.py` | Memetic 创新、消融数据与实时列车 Demo | **1/3** |

---

## 7. 参考文献与致谢声明

1. Tero, A., et al. (2010). *Rules for biologically inspired adaptive network design* (Physarum Tokyo Rail Network). **Science**, 327(5964), 439–442.
2. Moscato, P. (1989). *On evolution, search, optimization, genetic algorithms and martial arts: Towards memetic algorithms*. Caltech Concurrent Computation Program.
3. Bureau of Public Roads (BPR). *Traffic Assignment Manual* (Nonlinear link congestion latency function).
4. **代码原创性声明**：本项目所有核心数据结构与算法（`MinHeap`、分层图 `Dijkstra`、`Floyd`、`UnionFind`、`Kruskal MST`、`Branch & Bound`、`ACO`、`GA`、`SA`、免疫浓度抑制与矢量渲染器）均由本小组基于 Python 标准库 100% 独立从零实现，未调用任何第三方算法或绘图库。
