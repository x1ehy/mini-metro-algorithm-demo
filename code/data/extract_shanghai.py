"""Rebuild the Shanghai WGS84 anchors from a pinned Geofabrik extract (optional osmium)."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

SOURCE = "https://download.geofabrik.de/asia/china/shanghai-260101.osm.pbf"
DIGEST = "62f155ec3551a21a89a5841c0bc839d95ca980901f0c3b9a9072da85c5195afd"
STOPS = (
    "虹桥火车站 淞虹路 上海动物园 中山公园 真如 上海火车站 静安寺 人民广场 南京东路 豫园 "
    "徐家汇 上海南站 莘庄 大连路 五角场 汶水路 打浦桥 陆家嘴 世纪大道 龙阳路 张江高科 "
    "广兰路 金桥路 巨峰路 蓝天路 东方体育中心 三林 御桥"
).split()
RIVER = 47088277


def average(points):
    return [mean(axis) for axis in zip(*points)]


def extract(path):
    import osmium

    if sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(f"Expected the dated Shanghai file from {SOURCE}")
    features = {name: {} for name in STOPS}
    river = []
    processor = osmium.FileProcessor(path).with_locations().with_filter(
        osmium.filter.TagFilter(("railway", "station"), ("waterway", "river"))
    )
    for obj in processor:
        name = obj.tags.get("name")
        if obj.is_way() and obj.id == RIVER and name == "黄浦江":
            # Continuous reach from just south of the study area to just north.
            river = [[p.lon, p.lat] for p in obj.nodes if 31.08 <= p.lat <= 31.345]
        if name not in features or obj.tags.get("station") != "subway":
            continue
        if obj.tags.get("construction") or obj.tags.get("proposed") or obj.tags.get("network") != "上海地铁":
            continue
        if obj.is_node():
            center = [obj.location.lon, obj.location.lat]
        elif obj.is_way() and obj.is_closed():
            center = average([(p.lon, p.lat) for p in obj.nodes][:-1])
        else:
            continue
        features[name][f"{obj.type_str()}{obj.id}"] = center

    if not river or not all(features.values()):
        raise ValueError("Missing station or Huangpu centerline")
    stations = []
    for name, group in features.items():
        lon, lat = average(group.values())
        if any(abs(x-lon) > .006 or abs(y-lat) > .006 for x, y in group.values()):
            raise ValueError(f"Check distant features sharing the name {name}")
        stations.append(dict(name=name, lon=round(lon, 7), lat=round(lat, 7), osm=list(group)))
    return {
        "crs": "WGS84", "source": SOURCE, "sha256": DIGEST,
        "timestamp": processor.header.get("osmosis_replication_timestamp"),
        "attribution": "© OpenStreetMap contributors", "license": "ODbL 1.0",
        "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
        "river_source": f"https://www.openstreetmap.org/way/{RIVER}",
        "stations": stations, "river": river,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path)
    args = parser.parse_args()
    data = extract(args.pbf)
    target = Path(__file__).with_name("shanghai.json")
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(target, len(data["stations"]), len(data["river"]))
