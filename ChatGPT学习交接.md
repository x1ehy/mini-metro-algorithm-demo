# Mini Metro 学习交接

## 第一轮

上传 [city_model.py](code/core/city_model.py) 和 [evaluator.py](code/core/evaluator.py)，粘贴下面的提示词。

```text
请按上传的 Mini Metro 源码，带我读懂一条候选线网是怎么得到 J(G) 的。

用直线上的 A、B、C 三站举例。两段距离均为 2.6，1 号线走 A–B，2 号线走 B–C。A→B、B→C 各 500 人次，A→C 1000 人次。无跨江，预算充足。

先画站厅和各线路的站台，逐段算 A→C 的最短路，比较同线与换乘。再跟着 evaluate() 看地面交通兜底、路径回溯、路段与换乘客流、加权平均通勤，以及各项罚分怎样组成 J(G)。请指出对应函数和字段。

讲完给我一道改距离和客流的变式题，等我提交计算过程后再核对。
```

## 后续阅读

1. 基线与蚁群：[baselines.py](code/core/baselines.py)、[aco_metro.py](code/solvers/aco_metro.py)
2. 演化与搜索：[memetic_metro.py](code/solvers/memetic_metro.py)、[branch_bound.py](code/solvers/branch_bound.py)
3. 实验与结果：[study.py](code/core/study.py)、[run_benchmarks.py](code/experiments/run_benchmarks.py)、[实验结果](report/实验与展示结果.md)
