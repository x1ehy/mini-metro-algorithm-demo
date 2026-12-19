# 杭州地理数据

[hangzhou.json](hangzhou.json) 保存 28 个 WGS84 站点锚点、钱塘江中心线和简化的西湖水面。模型节点名称与参考地铁站的对应关系在 `stations` 中，例如「西溪」锚定西溪湿地北站，「钱江新城」锚定市民中心站。

城市模型将这些经纬度投影到同一个局部平面。求解器和演示页面使用同一组坐标。西湖作为地理参照绘制。出行需求、造价参数和求解出的线路用于模拟实验。

站点数据来自 [Zouzou 的 OpenStreetMap 交通站点摘录](https://zouzou.app/en/data)。水体依据 [钱塘江中心线](https://www.openstreetmap.org/relation/2899020) 和 [西湖水面](https://www.openstreetmap.org/relation/2308774)。

地理数据 © [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)，按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。

早期抽象杭州坐标来自版本 ec98aae，保存在 create_abstract_city。回放按案例种子重新计算，不参与正式比较。

## 上海扩展模型（仅源数据与单元测试，不参与交付实验）

[shanghai.json](shanghai.json) 保存 28 个站点的 WGS84 坐标、原始对象编号和 77 个黄浦江中心线坐标。编号以 n 开头表示节点，以 w 开头表示路径，例如 [人民广场的一个站体](https://www.openstreetmap.org/way/513764717)。地图快照时间为 2026-01-01 21:21:30 UTC，下载自 [Geofabrik 上海摘录](https://download.geofabrik.de/asia/china/shanghai/)。地理数据 © [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)，衍生地理数据按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。

日常运行无需下载地图，也无需安装地理工具。仅在需要重新提取时，在项目根目录执行下列 PowerShell 命令。建议用 Python 3.13 创建独立环境。脚本会核对 PBF 文件的 SHA-256，再读取已选站点和[黄浦江河道](https://www.openstreetmap.org/way/47088277)。更换地图日期时需要重新核对站点和河段。

```powershell
New-Item -ItemType Directory -Force scratch/shanghai
Invoke-WebRequest -Uri https://download.geofabrik.de/asia/china/shanghai-260101.osm.pbf -OutFile scratch/shanghai/shanghai-260101.osm.pbf
python -m venv scratch/shanghai/venv
scratch/shanghai/venv/Scripts/python.exe -m pip install osmium==4.4.0
scratch/shanghai/venv/Scripts/python.exe -B -X utf8 code/data/extract_shanghai.py scratch/shanghai/shanghai-260101.osm.pbf
```

站点的模拟角色由城市工厂定义，地图数据不含实测客流。
