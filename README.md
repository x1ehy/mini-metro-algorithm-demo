# Mini Metro 地铁线网设计

**典型案例下混合算法的综合优化效果**

[实验报告（初版 PDF）](report/实验报告.pdf) · [Markdown 初版](report/实验报告.md) · [LaTeX 源码](report/latex/main.tex) · [离线实验室](pre/index.html) · [固定案例数据](code/outputs/study_results.json) · [源码入口](code/README.md)

## 运行与答辩

解压后双击 `pre/index.html`。无需网络、Python 或服务器。正式实验使用事后筛选的种子 **3040**，研究特定条件下的搜索过程。

1. 在“对照实验”查看双核跨江城和杭州钱塘江的五算法对比。完整 IM-SA-MA 相比纯 GA 的评分分别降低 **6.18%** 和 **15.03%**。
2. 在杭州选择“分步融合 · 收敛”。四步均从相同的 18 个初始个体开始，依次启用退火、成环和免疫。点击行名可回放该阶段的线网。
3. 切到“分步融合 · 多样性”。加入免疫后评分降幅为 0.72%，末代距离从 0.2707 降至 0.2498。凤起路站中断后的通勤增幅由 23.89% 降至 14.11%。解释时分别讨论评分、区段差异和关站损失。

预算切换、单独开关和早期杭州抽象地图供交互回放，均按同一种子重算。杭州标准预算下，单独切换免疫与分步实验第三、四步的配置一致。正式结论限于标准预算和固定种子。

## 实验报告（初版）

在 `report/latex/` 下用 XeLaTeX 编译两次 `main.tex` 即可生成 PDF。封面信息在 `info.tex` 中填写。重新计算实验后，需单独核对 LaTeX 正文和插图。

## 复核

在项目根目录运行。正式计算使用 Python 3.13.9 和标准库。

```powershell
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 code/experiments/check_release.py
```

如需从头重算，两条命令依次生成数据、同步 Markdown 报告表格、图表和单文件网页。耗时随计算机负载变化。

```powershell
python -B -X utf8 code/lab.py generate
python -B -X utf8 code/experiments/run_benchmarks.py
```

仅改网页源文件时运行 `python -B -X utf8 code/lab.py build`。本机自定义求解使用 `python -B -X utf8 code/lab.py serve`，按终端提示打开页面。自定义实验使用 35 代快速配置，不纳入报告。
