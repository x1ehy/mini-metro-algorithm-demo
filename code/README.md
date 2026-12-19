# Mini Metro 源码入口

在项目根目录运行。正式页面与实验流程见 [项目说明](../README.md)。

| 文件 | 用途 |
| --- | --- |
| `lab.py` | 生成正式样例、打包离线页、启动本机运行服务 |
| `demo.py` | 快速重跑单城的五方法对照，临时 HTML 与 SVG 写入 `scratch/demo/` |
| `core/city_model.py` | 站点、城市、跨江、造价、OD 客流 |
| `core/evaluator.py` | 分层换乘图、手写最小堆、最短路、客流及可行性评价 |
| `core/baselines.py` | Kruskal MST 与需求贪心基线 |
| `core/study.py` | 案例种子、五种方法、分步控制及固定站中断复测 |
| `solvers/` | 分支限界、ACO、Memetic 搜索器 |
| `experiments/run_benchmarks.py` | 从已计算的固定案例刷新双城图、四阶段曲线、Markdown 表格和网页 |
| `experiments/check_release.py` | 核对线网指标、实验表格和离线页 |
| `web/` | 同一页面支持离线回放和本机自定义实验 |

快速运行 `python -B -X utf8 code/demo.py hangzhou` 或 `python -B -X utf8 code/demo.py twin`。正式答辩打开 [pre/index.html](../pre/index.html)，以 55 代正式样例为准。
