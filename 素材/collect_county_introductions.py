"""Collect county facts and build short introductions for the two demo areas."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from shapely.geometry import Point, shape
from collect_attractions import gcj02, read_json, save

ROOT = Path(__file__).resolve().parent
DATA_DIR = "县区旅游资料"
MAP_DIR = "地图和行政区划数据"
WIKI = "https://zh.wikipedia.org/w/api.php"
WIKI_PAGE = "https://zh.wikipedia.org/wiki/"
USER_AGENT = "WeekendTripMaterialCollector/1.0 (course materials)"
TRADITIONAL = str.maketrans(
    "於縣區臺灣東東蘇陝貴遼寧黑內張漢陽長廬楊塢慶樂萬齊撫潁鷹饒鉛豐餘餘廣連臨汨縉岱韶澧資華鬱潯縣鄉",
    "于县区台湾东东苏陕贵辽宁黑内张汉阳长庐杨坞庆乐万齐抚颍鹰饶铅丰余余广连临汨缙岱韶澧资华郁浔县乡",
)
DIRECTION = r"(?:正东|正南|正西|正北|东北|东南|西北|西南|中部偏[东西南北]|中|东|南|西|北)(?:部|端|侧|缘)?"
DISTINCT_PHYSICAL = re.compile(r"(?:地处|坐落于|坐落在)([\u3400-\u9fff]{2,15}?(?:平原|高原|盆地|丘陵|河谷|沿海|山区)(?:腹地|边缘)?)")
WEAK_NAMES = re.compile(r"历史地名|行政区划|文物保护单位列表|旅游景点大全|保护区管理处")
BAD_SITE_COUNTY = {
    ("130528", "安济桥"),
    ("130528", "永通桥"),
}
LOCAL_OVERVIEWS = {
    "130183": (
        "位于河北省石家庄市东部",
        "https://www.sjz.gov.cn/attachments/1/202506/25/%E7%9F%B3%E6%94%BF%E5%8F%91%E3%80%942025%E3%80%958%E5%8F%B720250625173243200.pdf",
    ),
    "130302": (
        "地处河北省秦皇岛市主城区",
        "https://www.hebzx.gov.cn/system/2025/08/19/030355047.shtml",
    ),
    "130927": (
        "位于河北省沧州市东南部",
        "https://www.nanpitushuguan.com/sys-nd/144.html",
    ),
    "340826": (
        "位于安徽省西南部，南临长江",
        "https://tzcjj.anqing.gov.cn/zspt/14290912.html",
    ),
    "420281": (
        "位于湖北省东南部，地处幕阜山脉北侧",
        "https://www.hbdaye.gov.cn/zjdy/zrdl/201107/t20110729_438106.html",
    ),
    "420984": (
        "地处江汉平原腹地",
        "https://www.whkfq.gov.cn/xwzx/yw/kfqyw/qnxw/202512/t20251223_2700344.html",
    ),
}


def title_key(name):
    return name.replace("_", " ").strip().translate(TRADITIONAL)


def parse_pages(query):
    pages = {title_key(x["title"]): x for x in query.get("pages", []) if not x.get("missing")}
    redirects = {
        title_key(row["from"]): title_key(row["to"])
        for group in ("normalized", "converted", "redirects") for row in query.get(group, [])
    }
    for source, target in redirects.items():
        tried = {source}
        while target in redirects and target not in tried:
            tried.add(target)
            target = redirects[target]
        if target in pages:
            pages[source] = pages[target]
    return pages


def collect_wiki(titles, cache):
    last = -100.0
    paused_until = -100.0
    pages = {}
    unique = list(dict.fromkeys(titles))
    groups = [unique[i:i + 20] for i in range(0, len(unique), 20)]
    cache.mkdir(parents=True, exist_ok=True)
    for index, names in enumerate(groups, start=1):
        params = {
            "action": "query", "titles": "|".join(names),
            "prop": "extracts|coordinates|pageprops", "exintro": 1,
            "explaintext": 1, "exlimit": 20, "redirects": 1, "converttitles": 1,
            "format": "json", "formatversion": 2,
        }
        url = WIKI + "?" + urlencode(params)
        cached = cache / (sha256(url.encode()).hexdigest() + ".json")
        if cached.is_file():
            payload = read_json(cached)
        else:
            payload = {}
            for attempt in range(2):
                ready = max(last + 7, paused_until)
                sleep(max(0, ready - monotonic()))
                last = monotonic()
                try:
                    req = Request(url, headers={"User-Agent": USER_AGENT})
                    with urlopen(req, timeout=20) as response:
                        payload = json.load(response)
                    if "query" in payload:
                        save(cached, payload)
                    break
                except HTTPError as err:
                    if err.code not in {429, 502, 503, 504}:
                        print(f"Skipped Wikipedia batch {index}: HTTP {err.code}", flush=True)
                        break
                    wait = err.headers.get("Retry-After", "")
                    delay = int(wait) if wait.isdecimal() else 8
                    if delay > 60:
                        # Preserve the work so far and use the local source data for the remaining counties.
                        return pages
                    paused_until = monotonic() + delay
                except (URLError, TimeoutError, ValueError):
                    continue
        pages.update(parse_pages(payload.get("query", {})))
        if index % 5 == 0 or index == len(groups):
            print(f"Checked {index}/{len(groups)} encyclopedia batches", flush=True)
    return pages


def short_place(value):
    return re.sub(r"(省|市|地区|自治区|自治州|盟)$", "", value)


def page_for(county, titles, pages, shape_by_id):
    province, city, name = county["full_name"].split()[-3:]
    city_stem = short_place(city)
    prov_stem = short_place(province)
    for title in titles:
        page = pages.get(title_key(title))
        if not page or "disambiguation" in page.get("pageprops", {}):
            continue
        extract = page.get("extract", "").strip().translate(TRADITIONAL)
        if not extract or len(extract) < 12:
            continue
        lead = extract[:240]
        coordinates = page.get("coordinates", [])
        if coordinates:
            close = any(
                shape_by_id[county["id"]].distance(Point(gcj02(pos["lon"], pos["lat"]))) <= .025
                for pos in coordinates
            )
            if not close and not (prov_stem in lead and city_stem in lead and name in lead):
                continue
        elif city_stem not in lead or (name not in lead and title_key(name) not in title_key(page["title"])):
            continue
        return page, extract
    return None, ""


def geographic_hint(extract, province, city):
    # Only reuse short location facts tied to this county's own parent jurisdiction.
    for place in dict.fromkeys([city, province]):
        match = re.search(rf"{re.escape(place)}(?:中心城区|城区|市区)?(?:的)?({DIRECTION})", extract[:280])
        if match:
            phrase = match[1]
            if phrase.endswith(("部", "端", "侧", "缘")) or phrase.startswith("中部偏"):
                return f"位于{place}{phrase}"
    match = DISTINCT_PHYSICAL.search(extract[:170])
    if match:
        feature = match[1]
        if not any(x in feature for x in ("旅游景区", "所辖", "区政府", "经纬度", "共和国")):
            return f"地处{feature}"
    return None


def administrative_sentence(province, city, name, hint):
    if name.endswith(("自治县", "自治旗", "林区", "特区")):
        kind = ""
    elif name.endswith("区"):
        kind = "市辖区"
    elif name.endswith("市"):
        kind = "县级市"
    else:
        kind = ""
    parents = province if city in {province, name} else province + city
    if hint:
        if province in hint or city in hint:
            if city != province and province in hint and city not in hint and city != name:
                return f"{name}隶属{province}{city}，{hint}。"
            if province not in hint and city in hint and city != province and city != name:
                given = hint.replace(city, province + city, 1)
                return f"{name}{given}。"
            return f"{name}{hint}。"
        return f"{name}隶属{parents}，{hint}。"
    return f"{name}是{parents}下辖的{kind}。" if kind else f"{name}隶属{parents}。"


def choose_sites(cid, rows):
    def rank(row):
        level = row.get("level")
        rate = int(level[0]) if level and level[0].isdigit() else 0
        checked = row.get("county_match") in {"official_address", "manual", "catalog_address"}
        backed = row.get("source_kind") in {"government_catalog", "official_correction", "county_materials"}
        return (backed, rate, bool(row.get("image")), checked)

    picks = []
    for row in sorted(rows, key=rank, reverse=True):
        name = row["name"]
        if WEAK_NAMES.search(name) or any(
            cid == code and term in name for code, term in BAD_SITE_COUNTY
        ):
            continue
        simple = re.sub(r"(旅游景区|风景名胜区|风景区|景区)$", "", name)
        if any(simple in item["name"] or item["name"] in name for item in picks):
            continue
        picks.append(row)
        if len(picks) == 2:
            break
    if not picks:
        raise ValueError(f"No usable attraction candidates for {cid}")
    return picks


def tourism_sentence(picks):
    names = [f"「{row['name']}」" for row in picks]
    cues = []
    for row in picks:
        category = row.get("category", "")
        name = row["name"]
        if re.search(r"博物馆|纪念馆|纪念地|旧址|文庙|故居|历史|文化街区|遗迹|古城", name + category):
            cues.append("历史文化")
        elif re.search(r"山|湖|谷|湿地|森林|自然|岩|泉|瀑布|梯田", name + category):
            cues.append("山水风光")
    if len(names) == 1:
        if cues:
            return f"当地有{names[0]}，可以了解这一带的{cues[0]}。"
        return f"当地游览点有{names[0]}。"
    joined = "和".join(names)
    distinct = list(dict.fromkeys(cues))
    if cues and len(cues) == len(picks):
        return f"可以从{joined}了解当地的{'和'.join(distinct)}。"
    return f"当地游览点包括{joined}。"


def collect(root, cache, output, publish, offline):
    tourism_path = root / DATA_DIR / "nationwide-tourism.json"
    tourism = read_json(tourism_path)
    demo = read_json(root / "距离和用时所需资料" / "demo-counties.json")
    counties = {row["id"]: row for group in demo["groups"].values() for row in group["counties"]}
    variants = {}
    duplicates = Counter(x["name"] for x in read_json(root / MAP_DIR / "locations.json")["counties"])
    for cid, row in counties.items():
        _, city, name = row["full_name"].split()[-3:]
        variants[cid] = [f"{name} ({city})", name] if duplicates[name] > 1 else [name]
    samples = {row["county_id"]: row for row in read_json(root / DATA_DIR / "tourism.json") if row.get("description")}
    shapes = {x["id"]: shape(x["geometry"])
              for x in read_json(root / MAP_DIR / "demo-boundaries.geojson")["features"]}
    pages_cache = cache / "verified-pages.json"
    if offline:
        pages = read_json(pages_cache)
    else:
        pages = collect_wiki([
            title for cid, choices in variants.items()
            if cid not in samples and cid not in LOCAL_OVERVIEWS for title in choices
        ], cache)
        save(pages_cache, pages)

    rows = {}
    for cid, county in sorted(counties.items()):
        info = tourism["counties"][cid]
        if cid in samples:
            sample = samples[cid]
            sources = [sample["official_url"], *(x["source"] for x in sample["attractions"] if x.get("source"))]
            rows[cid] = {"name": county["name"], "description": sample["description"],
                         "sources": list(dict.fromkeys(sources)), "source_kind": "existing_sample"}
            continue
        page, extract = page_for(county, variants[cid], pages, shapes)
        province, city, name = county["full_name"].split()[-3:]
        hint = geographic_hint(extract, province, city) if extract else None
        picks = choose_sites(cid, info["attractions"])
        source = [read_source for item in picks for read_source in item["sources"][:1]]
        kind = "verified_encyclopedia" if page else "project_data"
        if cid in LOCAL_OVERVIEWS:
            hint, reference = LOCAL_OVERVIEWS[cid]
            source.insert(0, reference)
            kind = "local_overview"
        elif page:
            source.insert(0, WIKI_PAGE + quote(page["title"].replace(" ", "_")))
        source.append(demo["source"])
        description = administrative_sentence(province, city, name, hint) + tourism_sentence(picks)
        rows[cid] = {
            "name": name, "description": description, "sources": list(dict.fromkeys(source)),
            "source_kind": kind,
        }

    output.parent.mkdir(parents=True, exist_ok=True)
    stats = Counter(row["source_kind"] for row in rows.values())
    save(output, {
        "coverage": len(rows), "stats": dict(stats),
        "updated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "counties": rows,
    })
    if publish:
        for cid, row in rows.items():
            info = tourism["counties"][cid]
            info.update(description=row["description"], description_sources=row["sources"])
        save(tourism_path, tourism)
    print(json.dumps({"coverage": len(rows), **stats}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true", help="Reuse previously downloaded Wikipedia extracts")
    parser.add_argument("--publish", action="store_true", help="Also update the nationwide tourism JSON")
    args = parser.parse_args()
    output = args.output or args.materials / DATA_DIR / "county-introductions.json"
    cache = args.cache or args.materials / ".county-intro-cache"
    collect(args.materials, cache, output, args.publish, args.offline)


if __name__ == "__main__":
    main()
