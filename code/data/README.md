# 杭州地理数据

[hangzhou.json](hangzhou.json) 保存 28 个 WGS84 站点锚点、钱塘江中心线和简化的西湖水面。模型节点名称与参考地铁站的对应关系在 `stations` 中，例如「西溪」锚定西溪湿地北站，「钱江新城」锚定市民中心站。

城市模型将这些经纬度投影到同一个局部平面。求解器和演示页面使用同一组坐标。西湖作为地理参照绘制。出行需求、造价参数和求解出的线路用于模拟实验。

站点数据来自 [Zouzou 的 OpenStreetMap 交通站点摘录](https://zouzou.app/en/data)。水体依据 [钱塘江中心线](https://www.openstreetmap.org/relation/2899020) 和 [西湖水面](https://www.openstreetmap.org/relation/2308774)。

地理数据 © [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)，按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。

[hangzhou_abstract.json](hangzhou_abstract.json) 保存早期手设坐标下的原始实验和回放快照。它对应界面中的「杭州抽象算例」。
