"""Collect countrywide attraction and snack data for the static website."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlencode

from openpyxl import load_workbook
from shapely import Point, STRtree
from shapely.geometry import shape

from collect_attractions import (
    ATLAS, CATEGORIES, HEBEI, HEBEI_FILE, RATINGS, TAGS,
    fetch, gcj02, key, name_keys, read_json, save,
)
from collect_snacks import ICH

ROOT = Path(__file__).resolve().parent
DATA_DIR = "县区旅游资料"
MAP_DIR = "地图和行政区划数据"
ICH_CATALOG = ICH + "/project/representative.html"
ICH_JSON = ICH + "/getProject.html?" + urlencode({
    "type": 8, "category_id": 16, "limit": 1000, "p": 1,
})
FOOD_SUFFIXES = (
    "包子", "烧饼", "火烧", "麻花", "饺子", "汤包", "馒头", "馄饨", "烧麦", "月饼",
    "糍粑", "年糕", "米糕", "甜糕", "糕点", "酥糖", "麻糖", "芝麻糖", "姜糖",
    "烙饼", "煎饼", "酥饼", "麻饼", "锅盔", "火腿饼", "油糕", "炸糕",
    "凉粉", "凉皮", "米粉", "米线", "汤圆", "元宵", "粽子", "饸饹",
    "臭豆腐", "豆腐干", "豆皮", "羊肉泡馍", "锅巴菜", "肉夹馍", "胡辣汤",
    "刀削面", "牛肉面", "热干面", "油面", "抿尖面", "拉面",
    "扒鸡", "烧鸡", "熏肉", "驴肉火烧", "酱牛肉", "卤味", "盐水鸭", "烤鸭", "小吃",
)
GENERIC_FOOD_NAMES = {
    "特色小吃", "传统小吃", "小吃", "传统面食", "面食", "糕点",
    "包子", "馒头", "饺子", "煎饼", "月饼", "油面", "烧饼", "火烧",
    "麻花", "年糕", "米粉", "米线", "糍粑", "豆皮", "汤圆", "元宵", "粽子",
}
FOOD_COUNTY_FIXES = {"14649": "370306", "23591": "350405"}
FOOD_NAME_ALIASES = {"天津狗不理包子": "狗不理包子"}
ATTRACTION_FIXES = {
    "赵州陀罗尼经幢": {
        "county_id": "130133", "level": None, "category": "历史遗迹",
        "summary": "位于赵县城内南大街与石塔路交叉处的北宋石经幢。",
        "sources": ["https://www.zhaoxian.gov.cn/columns/7558c04f-250e-4c72-a91c-425e1b5a8a17/202306/26/48f843f1-c5fb-42bb-86e9-6566f97347ce.html"],
    },

    "武汉植物园": {
        "county_id": "420111", "level": "4A", "category": "植物园",
        "summary": "中国科学院武汉植物园磨山园区位于洪山区鲁磨路特1号。",
        "sources": ["https://wbg.cas.cn/lxfs/"],
    },
    "滕王阁": {
        "county_id": "360102", "level": "5A", "category": "历史文化景区",
        "summary": "南昌市东湖区的临江楼阁，属滕王阁历史地段。",
        "sources": [
            "https://www.nc.gov.cn/ncszf/zcwjc/202512/81a037da139c4f69a6b6e343d19f1cf8.shtml",
            "https://zwfw.mct.gov.cn/wycx/5ajlyjq/",
        ],
    },
}


def download_sources(cache):
    files = {
        "sites.json": ATLAS + "sites.json",
        "heritage.json": ATLAS + "national-heritage-sites.json",
        "hebei.xlsx": HEBEI_FILE,
        "ich.json": ICH_JSON,
    }

    def get(pair):
        filename, url = pair
        if cache:
            path = cache / filename
            if path.is_file():
                return filename, path.read_bytes()
        return filename, fetch(url)

    with ThreadPoolExecutor(max_workers=3) as executor:
        return dict(executor.map(get, files.items()))


def by_address(address, candidates):
    if not address:
        return None
    normalized = re.sub(r"\s+", "", address)
    stated = [row for row in candidates if row["name"] in normalized]
    matches = []
    for row in stated:
        city = row["full_name"].split()[-2]
        if city != row["name"] and city + row["name"] in normalized:
            matches.append(row["id"])
    if len(matches) == 1:
        return matches[0]
    if not matches and len(stated) == 1:
        return stated[0]["id"]
    return None


def food_names(title):
    # Keep distinctive product names and skip broad craft descriptions.
    title = re.sub(r"[“”\"「」『』]", "", title.strip())
    chunks = re.findall(r"[（(]([^（）()]+)[）)]", title) or [title]
    for chunk in chunks:
        for part in re.split(r"[、，,；;和及]", chunk):
            name = re.sub(r"(?:传统)?(?:手工)?(?:制作|加工|蒸制|炸制|烤制|工艺|技艺)+$", "", part.strip())
            if (name not in GENERIC_FOOD_NAMES and name.endswith(FOOD_SUFFIXES)
                    and len(name) > 2 and not re.search(r"系列|传统面点|传统糕点", name)):
                yield FOOD_NAME_ALIASES.get(name, name)


def province_index(root, counties):
    directory = root / MAP_DIR / "county-boundaries"
    index = read_json(directory / "index.json")
    result = {}
    seen = set()
    for province, entry in index["provinces"].items():
        features = read_json(directory / entry["file"])["features"]
        ids = [feature["id"] for feature in features]
        if any(cid in seen or cid not in counties for cid in ids) or len(ids) != len(set(ids)):
            raise ValueError(f"County-boundary index conflicts with location IDs: {province}")
        seen.update(ids)
        result[province[:2]] = (ids, STRtree([shape(feature["geometry"]) for feature in features]))
    if seen != counties.keys():
        raise ValueError("County-boundary index does not cover all location IDs")
    return result


def collect(root, cache, output, supplements):
    sources = download_sources(cache)
    geo = read_json(root / MAP_DIR / "locations.json")
    counties = {row["id"]: row for row in geo["counties"]}
    boundaries = province_index(root, counties)
    candidates = defaultdict(list)
    adcodes = defaultdict(list)
    for row in counties.values():
        candidates[row["id"][:2]].append(row)
        adcodes[row["adcode"]].append(row["id"])
    output_rows = {cid: {
        "county_name": row["name"], "full_name": row["full_name"],
        "attractions": [], "food": [],
    } for cid, row in sorted(counties.items())}
    entries = defaultdict(dict)

    def add(cid, section, record):
        if cid not in output_rows:
            return
        record = dict(record)
        name = record["name"]
        lookup = entries[cid, section]
        aliases = {key(name)}
        if section == "attractions":
            aliases |= name_keys(name, counties[cid])
        existing = next((lookup[alias] for alias in sorted(aliases) if alias in lookup), None)
        if existing is None:
            existing = record
            output_rows[cid][section].append(existing)
        else:
            existing["sources"] = list(dict.fromkeys(existing["sources"] + record["sources"]))
            for field in ("level", "category", "summary", "address", "coordinates_wgs84",
                          "image", "image_caption", "gallery", "national_heritage_project_id"):
                if record.get(field) and not existing.get(field):
                    existing[field] = record[field]
            if section == "attractions":
                existing["designations"] = sorted(set(existing["designations"] + record["designations"]))
        for alias in aliases:
            lookup.setdefault(alias, existing)

    for name, fix in ATTRACTION_FIXES.items():
        level = fix["level"]
        add(fix["county_id"], "attractions", {
            **{field: fix[field] for field in ("level", "category", "summary", "sources")},
            "name": name, "designations": [level] if level else [], "county_match": "official_address",
            "source_kind": "official_correction",
        })

    for filename, section in (("attractions.json", "attractions"), ("snacks.json", "food")):
        demo = read_json(root / DATA_DIR / filename)
        for cid, county in demo["counties"].items():
            for record in county[section]:
                fixed = next((fix for name, fix in ATTRACTION_FIXES.items()
                              if section == "attractions" and name in record["name"]
                              and fix["county_id"][:2] == cid[:2]), None)
                if fixed and cid != fixed["county_id"]:
                    continue
                add(cid, section, record)

    wb = load_workbook(BytesIO(sources["hebei.xlsx"]), read_only=True, data_only=True)
    try:
        for number, name, address, level, *_ in wb["景区名录"].iter_rows(min_row=4, values_only=True):
            if not isinstance(number, int) or not name or level not in RATINGS:
                continue
            cid = by_address(address, candidates["13"])
            add(cid, "attractions", {
                "name": name.strip(), "level": level, "designations": [level],
                "address": address, "summary": f"名录中的{level}级旅游景区，位于{address}。",
                "source_kind": "government_catalog", "county_match": "catalog_address", "sources": [HEBEI],
            })
    finally:
        wb.close()

    places = json.loads(sources["sites.json"])["rows"]
    heritage = json.loads(sources["heritage.json"])["rows"]
    heritage_by_name = defaultdict(list)
    for row in heritage:
        province = row["region_id"][:2]
        if province in boundaries and row.get("name_zh"):
            heritage_by_name[province, key(row["name_zh"])].append(row)

    for row in places:
        province = row["region_id"][:2]
        name = row.get("name_zh")
        if province not in boundaries or not name or row.get("lon") is None or row.get("lat") is None:
            continue
        point = [row["lon"], row["lat"]]
        matching = heritage_by_name[province, key(name)]
        listed = matching[0] if len(matching) == 1 else None
        cid = by_address(listed["address"], candidates[province]) if listed else None
        county_match = "catalog_address" if cid else "mapped_point"
        fixed = next((fix for label, fix in ATTRACTION_FIXES.items()
                      if label in name and fix["county_id"][:2] == province), None)
        if fixed:
            cid = fixed["county_id"]
            county_match = "official_address"
        if not cid:
            ids, tree = boundaries[province]
            matches = tree.query(Point(gcj02(*point)), predicate="within")
            if len(matches) == 1:
                cid = ids[int(matches[0])]
        if not cid:
            continue
        designations = row.get("designations", [])
        level = next((value for value in ("5A", "4A") if value in designations), None)
        category = CATEGORIES.get(row.get("category"), "游览地点")
        facts = [f"{level}级旅游景区"] if level else []
        facts.extend(TAGS[tag] for tag in designations if tag in TAGS)
        summary = f"{counties[cid]['name']}的{category}。"
        if facts:
            summary += "名录标注为" + "、".join(facts) + "。"
        refs = [row["url"]]
        if county_match == "catalog_address" and listed:
            refs.append(listed["source"])
        add(cid, "attractions", {
            "name": name, "level": level, "designations": designations, "category": category,
            "summary": summary, "coordinates_wgs84": point, "county_match": county_match,
            "source_kind": "atlas_open_data", "sources": refs,
        })

    for (province, _), records in heritage_by_name.items():
        for row in records:
            cid = by_address(row["address"], candidates[province])
            fix = ATTRACTION_FIXES.get(row["name_zh"])
            if not cid or (fix and province == fix["county_id"][:2] and cid != fix["county_id"]):
                continue
            add(cid, "attractions", {
                "name": row["name_zh"], "level": None, "designations": ["national"],
                "category": row["category"], "address": row["address"],
                "summary": f"全国重点文物保护单位，类别为{row['category']}。",
                "county_match": "catalog_address", "source_kind": "national_heritage_catalog",
                "sources": [row["source"], ATLAS],
            })

    catalog = json.loads(sources["ich.json"])
    projects = catalog["list"]
    if len(projects) != int(catalog["count"]):
        raise ValueError("The national heritage source returned an incomplete page")
    for row in projects:
        province = str(row.get("address") or "")[:2]
        stated_county = by_address(row.get("province"), candidates[province])
        district = [cid for cid in adcodes.get(str(row.get("area")), []) if cid[:2] == province]
        coded_county = district[0] if len(district) == 1 else None
        if stated_county and coded_county and stated_county != coded_county:
            continue
        cid = FOOD_COUNTY_FIXES.get(row["id"]) or stated_county or coded_county
        if cid not in counties:
            continue
        for name in food_names(row["title"]):
            add(cid, "food", {
                "name": name, "category": "地方小吃或熟食",
                "summary": f"列入国家级非遗名录的地方饮食技艺，名录项目为{row['title'].strip()}。",
                "sources": [f"{ICH}/project_details/{row['id']}.html"],
                "national_heritage_project_id": row["id"],
            })

    for path in supplements:
        for row in read_json(path):
            cid, section = row["county_id"], row["section"]
            if cid not in output_rows or section not in {"attractions", "food"}:
                raise ValueError(f"Invalid supplemental county or section in {path}: {cid}, {section}")
            if not row["name"].strip() or not row["summary"].strip() or not row["sources"]:
                raise ValueError(f"Incomplete supplemental record in {path}: {row}")
            entry = {field: value for field, value in row.items() if field not in {"county_id", "section"}}
            entry.setdefault("source_kind", "reviewed_source")
            if section == "attractions":
                entry.setdefault("designations", [])
                entry.setdefault("county_match", "manual")
            add(cid, section, entry)

    photo_index = root / "景点和小吃图片" / "county-photo-index.json"
    if photo_index.is_file():
        for cid, photo in read_json(photo_index)["counties"].items():
            if cid not in output_rows or not (root / photo["image"]).is_file():
                continue
            county = output_rows[cid]
            county.update(cover_image=photo["image"], cover_caption=photo["image_caption"])
            if photo.get("attraction"):
                for attraction in county["attractions"]:
                    if attraction["name"] == photo["attraction"] and not attraction.get("image"):
                        attraction.update(image=photo["image"], image_caption=photo["image_caption"])

    intro_index = root / DATA_DIR / "county-introductions.json"
    if intro_index.is_file():
        for cid, intro in read_json(intro_index)["counties"].items():
            if cid in output_rows:
                output_rows[cid].update(description=intro["description"], description_sources=intro["sources"])

    without_attractions = [cid for cid, row in output_rows.items() if not row["attractions"]]
    without_food = [cid for cid, row in output_rows.items() if not row["food"]]
    stats = {
        "target_counties": len(counties),
        "with_attractions": len(counties) - len(without_attractions),
        "with_food": len(counties) - len(without_food),
        "attractions": sum(len(row["attractions"]) for row in output_rows.values()),
        "foods": sum(len(row["food"]) for row in output_rows.values()),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    save(output, {
        "collected_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "stats": stats, "without_attractions": without_attractions, "without_food": without_food,
        "notes": "空数组代表当前来源未核实到条目。按坐标自动归属的景点标为 mapped_point。文保单位的开放情况需查官方。",
        "sources": [
            {"name": "Atlas of China", "url": ATLAS, "license": "https://creativecommons.org/licenses/by/4.0/",
             "changes": "选择字段、按县区归属、合并来源并生成中文简述"},
            {"name": "河北省文化和旅游厅", "url": HEBEI},
            {"name": "中国非物质文化遗产网", "url": ICH_CATALOG},
            {"name": "项目内已经整理的天津和南昌周边资料", "files": ["attractions.json", "snacks.json"]},
        ],
        "counties": output_rows,
    })
    print(json.dumps(stats))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT)
    parser.add_argument("--cache", type=Path, help="Directory of optional cached source downloads")
    parser.add_argument("--supplement", type=Path, action="append", default=[],
                        help="Add a JSON list of reviewed county-level records, repeatable")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    destination = args.output or args.materials / DATA_DIR / "nationwide-tourism.json"
    default_supplement = args.materials / "nationwide-attractions-supplement.json"
    supplements = [default_supplement] if default_supplement.is_file() else []
    supplements.extend(path for path in args.supplement if path.resolve() != default_supplement.resolve())
    collect(args.materials, args.cache, destination, supplements)


if __name__ == "__main__":
    main()






