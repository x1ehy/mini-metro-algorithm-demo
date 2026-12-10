# Mini Metro 线网实验室

基于 Python 的地铁线网优化课程项目，支持双城算法对照和离线回放。

## 运行

下载或克隆仓库后，在浏览器中打开 [pre/index.html](pre/index.html) 即可离线演示。

自定义求解需要 Python 3.10+。在仓库根目录运行以下命令，再打开终端显示的地址。

```powershell
python -X utf8 code/lab.py serve
```

## 复现实验

```powershell
python -X utf8 code/lab.py generate
python -X utf8 code/lab.py build
python -X utf8 code/experiments/run_benchmarks.py
python -X utf8 code/experiments/check_release.py
```

[实验结果](report/实验与展示结果.md) · [源码导读](ChatGPT学习交接.md)
