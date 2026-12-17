"""Collect and verify public snack records for the static website."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
ICH = "https://www.ihchina.cn"
USER_AGENT = "Mozilla/5.0 (compatible; WeekendTripMaterials/1.0)"


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, text):
        self.parts.append(text)


def compact(text):
    return re.sub(r"\s+", "", text).replace("：", ":")


def fetch_catalog(catalog):
    request = Request(catalog["url"], headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8", errors="replace")
    parser = PageText()
    parser.feed(html)
    return compact(" ".join(parser.parts))


def fetch_projects(province):
    query = urlencode({"province": province + "0000", "type": 8,
                       "category_id": 16, "limit": 100, "p": 1})
    url = f"{ICH}/getProject.html?{query}"
    request = Request(url, headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)["list"]


def check_sources(reviewed):
    catalogs = reviewed["catalogs"]
    scan_keys = [key for key, catalog in catalogs.items() if catalog.get("scan")]
    provinces = sorted({row["county_id"][:2] for row in reviewed["national"]})
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = dict(zip(scan_keys, pool.map(fetch_catalog, (catalogs[key] for key in scan_keys))))
        projects = {item["id"]: item for result in pool.map(fetch_projects, provinces) for item in result}
    missed = []
    for row in reviewed["records"]:
        key = row["source_key"]
        marker = row.get("marker", row["name"])
        if key in pages and compact(marker) not in pages[key]:
            missed.append(f"{key}: {marker}")
    missed.extend(row["project_id"] for row in reviewed["national"] if row["project_id"] not in projects)
    if missed:
        raise ValueError(f"Catalog entries need review: {', '.join(missed)}")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def collect(root, output, offline):
    reviewed = read(root / "snack-sources.json")
    catalogs = reviewed["catalogs"]
    if not offline:
        check_sources(reviewed)
    demo = read(root / "距离和用时所需资料" / "demo-counties.json")["groups"]
    rows = {}
    for origin, group in demo.items():
        for county in group["counties"]:
            row = rows.setdefault(county["id"], {
                "county_name": county["name"], "full_name": county["full_name"],
                "origins": [], "food": [],
            })
            row["origins"].append(origin)

    def add(item, source, image=None, project=None, image_caption=None):
        bucket = rows[item["county_id"]]["food"]
        entry = next((food for food in bucket if food["name"] == item["name"]), None)
        if entry is None:
            entry = {"name": item["name"], "category": item["category"],
                     "summary": item["summary"], "sources": [], "image": image}
            bucket.append(entry)
        if source not in entry["sources"]:
            entry["sources"].append(source)
        if image:
            entry["image"] = image
            if image_caption:
                entry["image_caption"] = image_caption
        if project:
            entry["national_heritage_project_id"] = project

    for item in reviewed["records"]:
        add(item, catalogs[item["source_key"]]["url"])
    for item in reviewed["national"]:
        project = item["project_id"]
        add(item, f"{ICH}/project_details/{project}.html", project=project)
    for county in read(root / "县区旅游资料" / "tourism.json"):
        if county["county_id"] not in rows:
            continue
        for item in county.get("food", []):
            entry = {"county_id": county["county_id"], "name": item["name"],
                     "category": item.get("category", "风味小吃"),
                     "summary": item.get("summary", f"{county['county_name']}的地方风味小吃。")}
            add(entry, item["source"], image=item.get("image"), image_caption=item.get("image_caption"))

    stats = {
        "target_counties": len(rows),
        "covered_counties": sum(bool(row["food"]) for row in rows.values()),
        "foods": sum(len(row["food"]) for row in rows.values()),
    }
    stats["empty_counties"] = stats["target_counties"] - stats["covered_counties"]
    save(output, {
        "prepared_date": datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
        "scope": "天津和南昌周边300公里目标县区",
        "stats": stats,
        "notes": "收录具明确地区归属的地方小吃、糕点、熟食及特色主食。空列表表示本次资料未核实到合适条目。",
        "sources": [{"label": catalog["label"], "url": catalog["url"]} for catalog in catalogs.values()],
        "counties": dict(sorted(rows.items())),
    })
    print(json.dumps(stats))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true", help="Rebuild without network access")
    args = parser.parse_args()
    output = args.output or args.materials / "县区旅游资料" / "snacks.json"
    collect(args.materials, output, args.offline)


if __name__ == "__main__":
    main()
