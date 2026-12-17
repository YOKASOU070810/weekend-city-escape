"""Collect public attraction catalogs into a local, county-indexed JSON file."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from math import cos, pi, sin, sqrt
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
import unicodedata

ROOT = Path(__file__).resolve().parent
ATLAS = "https://www.atlasofchina.com/data/"
HEBEI = "https://whly.hebei.gov.cn/c/2026-01-30/584097.html"
HEBEI_FILE = "https://whly.hebei.gov.cn/zwf/ui/contentcore/resource/download?ID=48084"
CATEGORIES = {"nature": "自然景观", "heritage": "历史遗迹", "culture": "文化场馆或景观", "city": "城市游览点"}
TAGS = {"national": "全国重点文物保护单位", "museum": "国家一级博物馆"}
RATINGS = {"1A", "2A", "3A", "4A", "5A"}


def fetch(url):
    request = Request(url, headers={"User-Agent": "WeekendTripMaterialCollector/1.0"})
    with urlopen(request, timeout=35) as response:
        return response.read()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def gcj02(lng, lat):
    # The Atlas lists WGS84 points. AreaCity boundaries use GCJ-02.
    x, y = lng - 105, lat - 35
    common = (20 * sin(6 * x * pi) + 20 * sin(2 * x * pi)) * 2 / 3
    dy = -100 + 2 * x + 3 * y + .2 * y * y + .1 * x * y + .2 * sqrt(abs(x))
    dy += common + (20 * sin(y * pi) + 40 * sin(y * pi / 3)
                    + 160 * sin(y * pi / 12) + 320 * sin(y * pi / 30)) * 2 / 3
    dx = 300 + x + 2 * y + .1 * x * x + .1 * x * y + .1 * sqrt(abs(x))
    dx += common + (20 * sin(x * pi) + 40 * sin(x * pi / 3)
                    + 150 * sin(x * pi / 12) + 300 * sin(x * pi / 30)) * 2 / 3
    rad = lat * pi / 180
    eccentricity = .006693421622965943
    scale = 1 - eccentricity * sin(rad) ** 2
    axis = 6378245
    return (lng + dx * 180 * sqrt(scale) / (axis * cos(rad) * pi),
            lat + dy * 180 * scale ** 1.5 / (axis * (1 - eccentricity) * pi))


def in_ring(x, y, ring):
    inside = False
    ax, ay = ring[-1]
    for bx, by in ring:
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        ax, ay = bx, by
    return inside


def boundary_index(path):
    index = defaultdict(list)
    for feature in read_json(path)["features"]:
        cid = str(feature["id"])
        shape = feature["geometry"]
        polygons = shape["coordinates"]
        if shape["type"] == "Polygon":
            polygons = [polygons]
        for rings in polygons:
            xs, ys = zip(*rings[0])
            box = min(xs), min(ys), max(xs), max(ys)
            index[cid[:2]].append((cid, box, rings))
    return index


def county_by_point(point, candidates):
    x, y = point
    matches = {cid for cid, (left, bottom, right, top), rings in candidates
               if left <= x <= right and bottom <= y <= top
               and in_ring(x, y, rings[0])
               and not any(in_ring(x, y, hole) for hole in rings[1:])}
    return next(iter(matches)) if len(matches) == 1 else None


def county_by_address(address, candidates):
    if not address:
        return None
    matching = [row for row in candidates if row["name"] in address]
    for row in matching:
        city = row["full_name"].split()[-2]
        if row["name"] != city and city + row["name"] in address:
            return row["id"]
    return matching[0]["id"] if len(matching) == 1 else None


def key(name):
    return "".join(ch for ch in unicodedata.normalize("NFKC", name)
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def name_keys(name, county):
    candidates = {key(name)}
    for prefix in county["full_name"].split():
        prefix = key(prefix)
        candidates |= {value[len(prefix):] for value in candidates if value.startswith(prefix)}
    aliases = set()
    for value in candidates:
        base = re.sub(r"(旅游景区|风景名胜区|风景区|旅游区|景区)$", "", value)
        if len(base) >= 2:
            aliases.add(base)
    return aliases


def save(path, payload):
    temp = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp and temp.exists():
            temp.unlink()


def collect(root, cache, output):
    def source_bytes(filename, url):
        return (cache / filename).read_bytes() if cache else fetch(url)

    demo = read_json(root / "距离和用时所需资料" / "demo-counties.json")
    boundaries = boundary_index(root / "地图和行政区划数据" / "demo-boundaries.geojson")
    county_list = read_json(root / "地图和行政区划数据" / "locations.json")["counties"]
    counties = {row["id"]: row for row in county_list}
    province_counties = defaultdict(list)
    group_ids = defaultdict(list)
    for row in county_list:
        province_counties[row["id"][:2]].append(row)
    for group, entries in demo["groups"].items():
        for row in entries["counties"]:
            group_ids[row["id"]].append(group)
    buckets = defaultdict(list)

    def add(cid, entry):
        if cid not in group_ids:
            return
        aliases = name_keys(entry["name"], counties[cid])
        for existing in buckets[cid]:
            same_name = key(entry["name"]) == key(existing["name"])
            if same_name or aliases & name_keys(existing["name"], counties[cid]):
                existing["sources"] = list(dict.fromkeys(existing["sources"] + entry["sources"]))
                existing["designations"] = sorted(set(existing["designations"] + entry["designations"]))
                for field in ("coordinates_wgs84", "address", "era", "category", "summary", "level"):
                    if entry.get(field) and not existing.get(field):
                        existing[field] = entry[field]
                return
        buckets[cid].append(entry)

    # Curated samples precede fetched records so their wording and links take priority.
    for county in read_json(root / "县区旅游资料" / "tourism.json"):
        for item in county["attractions"]:
            add(county["county_id"], {
                "name": item["name"], "level": None, "designations": [],
                "summary": item.get("summary"), "sources": [item["source"]],
                "source_kind": "county_materials", "county_match": "manual",
                "image": item.get("image"),
                **{field: item[field] for field in ("image_caption", "gallery") if field in item},
            })

    for item in read_json(Path(__file__).with_name("attractions-supplement.json")):
        level = item["level"]
        add(item["county_id"], {
            "name": item["name"], "level": level, "designations": [level] if level else [],
            "category": item["category"], "summary": item["summary"],
            "sources": [item["source"]], "source_kind": "reviewed_source", "county_match": "manual",
        })

    from openpyxl import load_workbook
    workbook = load_workbook(BytesIO(source_bytes("hebei.xlsx", HEBEI_FILE)), read_only=True, data_only=True)
    try:
        sheet = workbook["景区名录"]
        for index, name, address, level, *_ in sheet.iter_rows(min_row=4, values_only=True):
            if not isinstance(index, int) or level not in RATINGS or not name:
                continue
            cid = county_by_address(address, province_counties["13"])
            add(cid, {
                "name": name.strip(), "level": level, "designations": [level],
                "address": address, "summary": f"河北省文旅厅名录所列{level}级旅游景区，位于{address}。",
                "sources": [HEBEI], "source_kind": "government_catalog", "county_match": "catalog_address",
            })
    finally:
        workbook.close()

    sites = json.loads(source_bytes("sites.json", ATLAS + "sites.json"))
    heritage = json.loads(source_bytes("heritage.json", ATLAS + "national-heritage-sites.json"))
    heritage_names = defaultdict(list)
    for row in heritage["rows"]:
        if row.get("name_zh"):
            heritage_names[row["region_id"][:2], key(row["name_zh"])].append(row)

    for row in sites["rows"]:
        province = row["region_id"][:2]
        if province not in boundaries or not row.get("name_zh") or row.get("lat") is None or row.get("lon") is None:
            continue
        coordinates = [row["lon"], row["lat"]]
        heritage_candidates = heritage_names[province, key(row["name_zh"])]
        named_official = heritage_candidates[0] if len(heritage_candidates) == 1 else None
        cid = county_by_address(named_official["address"], province_counties[province]) if named_official else None
        match = "catalog_address" if cid else "mapped_point"
        if not cid:
            cid = county_by_point(gcj02(*coordinates), boundaries[province])
        if cid not in group_ids:
            continue
        designations = row.get("designations", [])
        level = next((level for level in ("5A", "4A") if level in designations), None)
        category = CATEGORIES.get(row.get("category"), "游览地点")
        details = [f"{level}级旅游景区"] if level else []
        details.extend(TAGS[tag] for tag in designations if tag in TAGS)
        summary = f"{counties[cid]['name']}的{category}。"
        if details:
            summary += "名录标注为" + "、".join(details) + "。"
        entry = {
            "name": row["name_zh"], "level": level, "designations": designations,
            "category": category, "summary": summary, "coordinates_wgs84": coordinates,
            "sources": [row["url"]], "source_kind": "atlas_open_data", "county_match": match,
        }
        if named_official and match == "catalog_address":
            entry.update(address=named_official["address"], era=named_official["era"])
            entry["sources"].append(named_official["source"])
        add(cid, entry)

    for row in heritage["rows"]:
        province = row["region_id"][:2]
        if province not in boundaries or not row.get("name_zh"):
            continue
        cid = county_by_address(row["address"], province_counties[province])
        if cid not in group_ids:
            continue
        summary = f"全国重点文物保护单位，类别为{row['category']}。"
        if row["era"] and row["era"] not in {"-", "—"}:
            summary += f"名录记载年代为{row['era']}。"
        add(cid, {
            "name": row["name_zh"], "level": None, "designations": ["national"],
            "address": row["address"], "era": row["era"], "category": row["category"],
            "summary": summary, "sources": [row["source"], ATLAS],
            "source_kind": "national_heritage_catalog", "county_match": "catalog_address",
        })

    rows = {}
    for cid in sorted(group_ids):
        attractions = sorted(buckets[cid], key=lambda item: (
            item["source_kind"] not in {"county_materials", "reviewed_source"}, -(int(item["level"][0]) if item["level"] else 0),
            item["source_kind"] == "national_heritage_catalog", item["name"]))
        rows[cid] = {
            "county_name": counties[cid]["name"], "full_name": counties[cid]["full_name"],
            "origins": group_ids[cid], "attractions": attractions,
        }
    missing = [cid for cid, row in rows.items() if not row["attractions"]]
    stats = {
        "target_counties": len(rows), "covered_counties": len(rows) - len(missing),
        "attractions": sum(len(row["attractions"]) for row in rows.values()),
    }
    save(output, {
        "collected_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "scope": "天津和南昌周边300公里目标县区",
        "stats": stats, "uncovered_county_ids": missing,
        "sources": [
            {"name": "Atlas of China", "url": ATLAS, "license": "https://creativecommons.org/licenses/by/4.0/",
             "changes": "选取字段、合并资料、按县区归类，使用中文简述"},
            {"name": "河北省文化和旅游厅", "url": HEBEI, "published": "2026-01-30"},
        ],
        "notes": "按名录地址或景点坐标归属县区。文保单位、博物馆等可作景点参考，开放情况请查当地公告。空列表表示已用来源暂无匹配记录。",
        "counties": rows,
    })
    print(json.dumps(stats, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT, help="Path to the project materials directory")
    parser.add_argument("--cache", type=Path, help="Read sites.json, heritage.json and hebei.xlsx from this directory")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or args.materials / "县区旅游资料" / "attractions.json"
    collect(args.materials, args.cache, output)


if __name__ == "__main__":
    main()


