"""Download sourced photos for the Tianjin and Nanchang demo counties."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from hashlib import sha256
from html import unescape
from io import BytesIO
from pathlib import Path
import json
import re
from threading import Lock
from time import monotonic, sleep, time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from PIL import Image
from shapely.geometry import Point, shape
from collect_attractions import gcj02
from collect_photos import write_atomic

ROOT = Path(__file__).resolve().parent
IMAGE_DIR = "景点和小吃图片"
DATA_DIR = "县区旅游资料"
WIKI = "https://zh.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "WeekendTripMaterialCollector/1.0 (student travel materials)"
NON_PHOTO = re.compile(
    r"map|locator|location.of|blank|flag|coat.of.arms|distribution|logo|icon|qrcode|"
    r"railway.route|seal.of|地[图圖]|区划|區劃|位置[图圖]|旗[帜幟]|区徽|區徽|国徽|國徽|"
    r"铁路线路|路線[图圖]|条形码|二维码|五角星|gansu[_ ]road|blank_|"
    r"satellite|view.of.earth|\biss\d|administrative.division|portrait|市的位[置址]", re.I,
)
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
WIKI_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
ATLAS_HOST = "www.atlasofchina.com"
LOCK = Lock()
NEXT_REQUEST = {}
PAUSED_UNTIL = {}
PAUSE_FILE = None
REQUEST_GAP = {"commons.wikimedia.org": 1.4, "zh.wikipedia.org": 1.5, "wikimedia-media": 1.05}


@dataclass(frozen=True)
class Candidate:
    title: str
    evidence: str
    caption: str
    attraction: str | None = None


def read(path, default=None):
    if default is not None and not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def put_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def request(url, attempts=2, max_bytes=10_000_000):
    host = urlsplit(url).hostname
    rate_host = "wikimedia-media" if host in WIKI_HOSTS else host
    for attempt in range(attempts):
        with LOCK:
            now = monotonic()
            if PAUSED_UNTIL.get(rate_host, 0) > time():
                raise OSError(f"{host} requested a retry pause")
            start = max(now, NEXT_REQUEST.get(rate_host, 0))
            NEXT_REQUEST[rate_host] = start + REQUEST_GAP.get(rate_host, .45)
        sleep(max(0, start - monotonic()))
        with LOCK:
            if PAUSED_UNTIL.get(rate_host, 0) > time():
                raise OSError(f"{host} requested a retry pause")
        try:
            with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=18) as reply:
                data = reply.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("Response exceeded the configured size limit")
            return data
        except HTTPError as err:
            retry = err.headers.get("Retry-After", "")
            if err.code == 429:
                delay = int(retry) if retry.isdecimal() else 20
                with LOCK:
                    PAUSED_UNTIL[rate_host] = max(PAUSED_UNTIL.get(rate_host, 0), time() + delay)
                    if PAUSE_FILE:
                        pauses = {**read(PAUSE_FILE, {}), **PAUSED_UNTIL}
                        put_json(PAUSE_FILE, pauses)
                print(f"{host} rate limit. Retry after {delay} seconds.", flush=True)
                raise
            if err.code not in {500, 502, 503, 504} or attempt == attempts - 1:
                raise
            sleep(3 * (attempt + 1))
        except (URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            sleep(2 * (attempt + 1))
    raise RuntimeError(url)


def api(endpoint, params, cache):
    query = endpoint + "?" + urlencode({"format": "json", "formatversion": 2, **params})
    path = cache / (sha256(query.encode()).hexdigest() + ".json")
    if path.is_file():
        return read(path)
    host = urlsplit(endpoint).hostname
    for attempt in range(2):
        try:
            result = json.loads(request(query))
            break
        except (OSError, ValueError) as err:
            pause = PAUSED_UNTIL.get(host, 0) - time()
            if attempt == 0 and 0 < pause <= 60:
                sleep(pause + .1)
                continue
            print(f"Source unavailable: {host} ({err})", flush=True)
            return {}
    if "error" in result:
        print(f"API error: {result['error']}", flush=True)
        return {}
    put_json(path, result)
    return result


def batches(seq, n):
    for offset in range(0, len(seq), n):
        yield seq[offset:offset + n]


def title_key(value):
    return value.removeprefix("File:").replace("_", " ").strip().casefold()


def photo_title(value):
    return bool(value and Path(value).suffix.lower() in PHOTO_SUFFIXES and not NON_PHOTO.search(value))


def objects_by_title(query):
    pages = {title_key(page["title"]): page for page in query.get("pages", []) if not page.get("missing")}
    aliases = {title_key(x["from"]): title_key(x["to"])
               for group in ("normalized", "converted", "redirects") for x in query.get(group, [])}
    for first, final in aliases.items():
        seen = {first}
        while final in aliases and final not in seen:
            seen.add(final)
            final = aliases[final]
        if final in pages:
            pages[first] = pages[final]
    return pages


def wikipedia(names, cache):
    pages = {}
    for group in batches(list(dict.fromkeys(names)), 24):
        query = api(WIKI, {
            "action": "query", "titles": "|".join(group), "redirects": 1, "converttitles": 1,
            "prop": "pageimages|coordinates|pageprops|images", "pilicense": "free",
            "piprop": "name", "imlimit": 500,
        }, cache).get("query", {})
        pages.update(objects_by_title(query))
    return pages


def wiki_location_ok(page, county, polygon, duplicates, qualified):
    if "disambiguation" in page.get("pageprops", {}):
        return False
    coords = page.get("coordinates", [])
    if coords:
        return any(polygon.distance(Point(gcj02(x["lon"], x["lat"]))) <= .015 for x in coords)
    return qualified or not duplicates[county["name"]] > 1


def county_candidates(counties, pages, polygons, duplicates):
    result = defaultdict(list)
    for cid, county in counties.items():
        city = county["full_name"].split()[-2]
        name = county["name"]
        qualified = [f"{name} ({city})", f"{name}（{city}）", f"{city}{name}"]
        for article in [*qualified, name]:
            page = pages.get(title_key(article))
            if not page or not wiki_location_ok(page, county, polygons[cid], duplicates, article in qualified):
                continue
            evidence = "https://zh.wikipedia.org/wiki/" + quote(page["title"].replace(" ", "_"))
            if photo_title(page.get("pageimage")):
                result[cid].append(Candidate(page["pageimage"], evidence, f"{name}实拍"))
            stem = re.sub(r"(区|县|市)$", "", name)
            for info in page.get("images", []):
                title = info["title"]
                if photo_title(title) and len(stem) >= 2 and stem in title:
                    result[cid].append(Candidate(title, evidence, f"{name}实拍"))
    return result


def attraction_candidates(counties, tourism, pages, polygons):
    result = defaultdict(list)
    for cid in counties:
        for row in tourism[cid]["attractions"][:5]:
            name = row["name"]
            variant = re.sub(r"(景区|风景区|风景名胜区)$", "", name)
            for candidate in (name, variant):
                page = pages.get(title_key(candidate))
                if not page or "disambiguation" in page.get("pageprops", {}) or not photo_title(page.get("pageimage")):
                    continue
                if not any(polygons[cid].distance(Point(gcj02(x["lon"], x["lat"]))) <= .015
                           for x in page.get("coordinates", [])):
                    continue
                evidence = "https://zh.wikipedia.org/wiki/" + quote(page["title"].replace(" ", "_"))
                result[cid].append(Candidate(page["pageimage"], evidence, name, name))
    return result


def commons_metadata(titles, cache):
    out = {}
    for group in batches(list(dict.fromkeys("File:" + t.removeprefix("File:").replace("_", " ") for t in titles)), 20):
        query = api(COMMONS, {
            "action": "query", "titles": "|".join(group), "redirects": 1,
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 500,
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|ImageDescription|GPSLatitude|GPSLongitude",
        }, cache).get("query", {})
        for title, page in objects_by_title(query).items():
            if page.get("imageinfo"):
                out[title] = (page["title"], page["imageinfo"][0])
    return out


def geotagged_candidates(counties, polygons, cache):
    result = {}
    for index, (cid, county) in enumerate(counties.items(), start=1):
        polygon = polygons[cid]
        lng, lat = county["center"]
        query = api(COMMONS, {
            "action": "query", "generator": "geosearch", "ggscoord": f"{lat:.5f}|{lng:.5f}",
            "ggsradius": 10000,
            "ggsnamespace": 6, "ggslimit": 45, "prop": "coordinates",
        }, cache).get("query", {})
        options = []
        stem = re.sub(r"(区|县|市)$", "", county["name"])
        for page in query.get("pages", []):
            title = page["title"]
            if not photo_title(title):
                continue
            if not any(polygon.covers(Point(gcj02(x["lon"], x["lat"]))) for x in page.get("coordinates", [])):
                continue
            url = "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_"), safe=":")
            score = 2 * bool(stem and stem in title) + int("panoramio" in title.lower())
            options.append((score, Candidate(title, url, f"{county['name']}实拍")))
        result[cid] = [candidate for _, candidate in sorted(options, key=lambda x: -x[0])[:5]]
        if index % 25 == 0 or index == len(counties):
            print(f"Checked geotagged photos for {index}/{len(counties)} counties", flush=True)
    return result


def plain(value):
    return " ".join(unescape(re.sub(r"<[^>]+>", "", value)).split())


def verified_credit(title, info):
    meta = info.get("extmetadata", {})
    value = lambda k: meta.get(k, {}).get("value", "")
    license_name = value("LicenseShortName")
    license_url = value("LicenseUrl").replace("http://", "https://").strip()
    if license_url.startswith("//"):
        license_url = "https:" + license_url
    author = plain(value("Artist"))
    if license_name == "CC0" and not license_url:
        license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    if not author or not re.fullmatch(r"CC(?:0| (?:BY|BY-SA) [1234]\.0| (?:BY|BY-SA) 2\.5)", license_name):
        return None
    if urlsplit(license_url).hostname != "creativecommons.org":
        return None
    if info.get("mime") not in {"image/jpeg", "image/png", "image/webp"} or info.get("width", 0) < 360:
        return None
    return {
        "original": title.removeprefix("File:"), "author": author, "license": license_name,
        "license_url": license_url, "source": info["descriptionurl"],
    }


def photo_pixels(image):
    preview = image.convert("RGB").resize((100, 80), Image.Resampling.NEAREST)
    pixels = preview.tobytes()
    colors = Counter(zip(pixels[0::3], pixels[1::3], pixels[2::3]))
    flat_colors = sum(count for _, count in colors.most_common(6))
    return flat_colors < 4800


def download_one(cid, choices, metadata, stage, used):
    for candidate in choices:
        item = metadata.get(title_key(candidate.title))
        if not item:
            continue
        title, info = item
        credit = verified_credit(title, info)
        if not credit:
            continue
        with LOCK:
            signature = title_key(title)
            if signature in used:
                continue
            used.add(signature)
        try:
            for url in dict.fromkeys([info.get("thumburl"), info.get("url")]):
                parsed = urlsplit(url or "")
                if parsed.scheme != "https" or parsed.hostname not in WIKI_HOSTS:
                    continue
                try:
                    contents = request(url)
                    with Image.open(BytesIO(contents)) as image:
                        fmt = image.format
                        width, height = image.size
                        if fmt not in {"JPEG", "PNG", "WEBP"} or min(width, height) < 220 or width < 360:
                            continue
                        if not .38 <= width / height <= 4:
                            continue
                        if not photo_pixels(image):
                            continue
                    suffix = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[fmt]
                    filename = "county-" + cid + suffix
                    write_atomic(stage / filename, contents)
                    credit.update({
                        "file": filename, "modified": (width, height) != (info["width"], info["height"]),
                        "photo_evidence": candidate.evidence,
                    })
                    if credit["modified"]:
                        credit["changes"] = "使用维基共享资源提供的缩小版本"
                    record = {
                        "image": f"{IMAGE_DIR}/{filename}", "image_caption": candidate.caption,
                        "source": credit["source"], "evidence": candidate.evidence,
                        **({"attraction": candidate.attraction} if candidate.attraction else {}),
                    }
                    put_json(stage.parent / "records" / f"{cid}.json", {"photo": record, "credit": credit})
                    return cid, record, credit
                except (OSError, ValueError):
                    continue
        finally:
            if not any((stage / ("county-" + cid + ext)).is_file() for ext in PHOTO_SUFFIXES):
                with LOCK:
                    used.discard(signature)
    return None


def choose_images(candidates, targets, stage, cache, cover, credits):
    for offset, part in enumerate(batches(sorted(set(targets) - cover.keys()), 45), start=1):
        options = {cid: list(dict.fromkeys(candidates.get(cid, [])))[:5] for cid in part}
        if not any(options.values()):
            continue
        meta = commons_metadata([v.title for values in options.values() for v in values], cache)
        used = {title_key(row["original"]) for row in credits.values() if row.get("original")}
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(download_one, cid, values, meta, stage, used) for cid, values in options.items()]
            for job in jobs:
                result = job.result()
                if result:
                    cid, info, credit = result
                    cover[cid] = info
                    credits[credit["file"]] = credit
        put_json(stage.parent / "covers.json", cover)
        put_json(stage.parent / "credits.json", list(credits.values()))
        print(f"Photo coverage after batch {offset}: {len(cover)}/{len(targets)}", flush=True)


def atlas_photo(cid, match, stage):
    from lxml import html
    from urllib.parse import urljoin

    name, url = match
    try:
        html_page = html.fromstring(request(url))
        figures = html_page.xpath('//figure[@class="hero"]')
        if len(figures) != 1:
            return None
        figure = figures[0]
        images = figure.xpath("./img")
        captions = figure.xpath("./figcaption")
        if len(images) != 1 or len(captions) != 1:
            return None
        img, caption = images[0], captions[0]
        alt = img.get("alt", "")
        heading = " ".join(html_page.xpath("//h1/text()"))
        if name[:min(3, len(name))] not in alt + heading:
            return None
        links = caption.xpath('./a[contains(@href,"commons.wikimedia.org/wiki/File:")]')
        if len(links) != 1:
            return None
        license_name = " ".join(links[0].text_content().split())
        if license_name == "CC0":
            license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
        else:
            match_license = re.fullmatch(r"CC (BY|BY-SA) ([1234]\.0|2\.5)", license_name)
            if not match_license:
                return None
            license_url = f"https://creativecommons.org/licenses/{match_license[1].lower()}/{match_license[2]}/"
        source = urljoin(url, links[0].get("href"))
        author = " ".join(caption.text_content().split()).removeprefix("Photo: ").removesuffix(license_name).strip(", ")
        image_url = urljoin(url, img.get("src", ""))
        if urlsplit(image_url).hostname != ATLAS_HOST or not author:
            return None
        content = request(image_url, max_bytes=4_000_000)
        with Image.open(BytesIO(content)) as image:
            fmt = image.format
            if fmt not in {"JPEG", "PNG", "WEBP"} or image.width < 360 or image.height < 220:
                return None
            if not photo_pixels(image):
                return None
        filename = f"county-{cid}" + {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[fmt]
        write_atomic(stage / filename, content)
        record = {
            "image": f"{IMAGE_DIR}/{filename}", "image_caption": name, "source": source,
            "evidence": url, "attraction": name,
        }
        credit = {
            "file": filename, "original": alt, "author": author, "license": license_name,
            "license_url": license_url, "source": source, "photo_evidence": url,
            "source_image": image_url, "modified": True, "changes": "使用 Atlas of China 展示的网页尺寸版本",
        }
        put_json(stage.parent / "records" / f"{cid}.json", {"photo": record, "credit": credit})
        return cid, record, credit
    except (OSError, ValueError):
        return None


def collect_atlas(tourism, targets, stage, cover, credits):
    jobs = {}
    for cid in targets.keys() - cover.keys():
        entries = [(row["name"], source) for row in tourism[cid]["attractions"]
                   for source in row["sources"] if source.startswith(f"https://{ATLAS_HOST}/places/")]
        if entries:
            jobs[cid] = entries[:3]

    def locate(entry):
        cid, options = entry
        for option in options:
            result = atlas_photo(cid, option, stage)
            if result:
                return result
        return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        for offset, result in enumerate(pool.map(locate, sorted(jobs.items())), start=1):
            if result:
                cid, photo, credit = result
                cover[cid] = photo
                credits[credit["file"]] = credit
            if offset % 25 == 0 or offset == len(jobs):
                print(f"Checked Atlas photos for {offset}/{len(jobs)} candidate counties", flush=True)


def setup(root, work):
    tourism = read(root / DATA_DIR / "nationwide-tourism.json")["counties"]
    locations = read(root / "地图和行政区划数据" / "locations.json")["counties"]
    groups = read(root / "距离和用时所需资料" / "demo-counties.json")["groups"]
    counties = {x["id"]: x for group in groups.values() for x in group["counties"]}
    polygons = {row["id"]: shape(row["geometry"])
                for row in read(root / "地图和行政区划数据" / "demo-boundaries.geojson")["features"]}
    credits = {row["file"]: row for row in read(root / IMAGE_DIR / "image-credits.json")}
    credits.update({row["file"]: row for row in read(work / "credits.json", [])})
    index = read(root / IMAGE_DIR / "county-photo-index.json", {"counties": {}})
    cover = {**index["counties"], **read(work / "covers.json", {})}
    for path in (work / "records").glob("*.json"):
        record = read(path)
        cover[path.stem] = record["photo"]
        credits[record["credit"]["file"]] = record["credit"]
    cover = {
        cid: photo for cid, photo in cover.items() if cid in counties and (
            (root / photo["image"]).is_file()
            or (work / "images" / Path(photo["image"]).name).is_file()
        )
    }
    for cid in counties.keys() - cover.keys():
        row = tourism[cid]
        for item in row["attractions"] + row["food"]:
            relative = item.get("image")
            if not relative or not (root / relative).is_file():
                continue
            credit = credits[Path(relative).name]
            cover[cid] = {"image": relative, "image_caption": item.get("image_caption") or item["name"],
                          "source": credit["source"], "evidence": credit["source"]}
            break
    return tourism, counties, polygons, Counter(row["name"] for row in locations), cover, credits


def publish(root, work, stage, target, cover, credits):
    folder = root / IMAGE_DIR
    data_path = root / DATA_DIR / "nationwide-tourism.json"
    dataset = read(data_path)
    for cid, photo in cover.items():
        relative = photo["image"]
        filename = Path(relative).name
        path = root / relative
        if not path.is_file():
            write_atomic(path, (stage / filename).read_bytes())
        row = dataset["counties"][cid]
        row["cover_image"] = relative
        row["cover_caption"] = photo["image_caption"]
        if photo.get("attraction"):
            item = next(a for a in row["attractions"] if a["name"] == photo["attraction"])
            if not item.get("image"):
                item.update(image=relative, image_caption=photo["image_caption"])
    missing = sorted(target.keys() - cover.keys())
    index = {"target_count": len(target), "covered_count": len(cover), "counties": cover,
             "missing_counties": {cid: target[cid]["full_name"] for cid in missing}}
    put_json(folder / "image-credits.json", list(credits.values()))
    put_json(folder / "county-photo-index.json", index)
    put_json(data_path, dataset)
    print(f"Saved photos for {len(cover)}/{len(target)} counties; remaining: {len(missing)}.", flush=True)


def main():
    global PAUSE_FILE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT)
    parser.add_argument("--work", type=Path, default=ROOT / ".county-photo-cache")
    parser.add_argument("--wiki-snapshot", type=Path)
    parser.add_argument("--candidates", type=Path, help="Use a reviewed filename list instead of Wikipedia discovery")
    parser.add_argument("--discover-only", type=Path, help="Save discovered candidate names without downloading")
    parser.add_argument("--exclude-candidates", type=Path, action="append", default=[],
                        help="Skip counties that already have names in the given file during discovery")
    parser.add_argument("--mode", choices=("county", "attractions", "geotagged", "atlas", "install"), default="county")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.discover_only and args.mode in {"atlas", "install"}:
        parser.error("--discover-only applies to Wikipedia and Commons discovery modes")
    work = args.work
    cache = work / "api"
    stage = work / "images"
    stage.mkdir(parents=True, exist_ok=True)
    PAUSE_FILE = work / "retry-pauses.json"
    PAUSED_UNTIL.update(read(PAUSE_FILE, {}))
    tourism, target, polygons, duplicates, cover, credits = setup(args.materials, work)
    missing = {cid: row for cid, row in target.items() if cid not in cover}
    for path in args.exclude_candidates:
        for candidate in read(path):
            missing.pop(candidate["county_id"], None)
    candidates = defaultdict(list)
    if args.mode == "install":
        if not args.publish:
            parser.error("--mode install requires --publish")
        publish(args.materials, work, stage, target, cover, credits)
        return
    if args.mode == "atlas":
        collect_atlas(tourism, target, stage, cover, credits)
    elif args.candidates:
        for record in read(args.candidates):
            candidates[record["county_id"]].append(Candidate(
                record["title"], record["evidence"], record["caption"], record.get("attraction")))
    elif args.mode == "county":
        names = []
        pages = {}
        if args.wiki_snapshot:
            for query in read(args.wiki_snapshot):
                pages.update(objects_by_title(query))
            known = county_candidates(missing, pages, polygons, duplicates)
            if args.discover_only:
                candidates.update(known)
                missing = {cid: row for cid, row in missing.items() if not known.get(cid)}
            else:
                choose_images(known, target, stage, cache, cover, credits)
                missing = {cid: row for cid, row in missing.items() if cid not in cover}
        for row in missing.values():
            name = row["name"]
            city = row["full_name"].split()[-2]
            if duplicates[name] > 1:
                names.extend([f"{name} ({city})", f"{city}{name}"])
            names.append(name)
        pages.update(wikipedia(names, cache))
        candidates.update(county_candidates(missing, pages, polygons, duplicates))
    elif args.mode == "geotagged":
        candidates.update(geotagged_candidates(missing, polygons, cache))
    else:
        names = []
        for cid in missing:
            for row in tourism[cid]["attractions"][:5]:
                name = row["name"]
                names.extend([name, re.sub(r"(景区|风景区|风景名胜区)$", "", name)])
        candidates.update(attraction_candidates(missing, tourism, wikipedia(names, cache), polygons))

    if args.discover_only:
        put_json(args.discover_only, [
            {"county_id": cid, **asdict(candidate)}
            for cid, options in candidates.items() for candidate in options
        ])
        return
    choose_images(candidates, target, stage, cache, cover, credits)
    missing = {cid: target[cid]["full_name"] for cid in target.keys() - cover.keys()}
    put_json(work / "missing.json", missing)
    if args.publish:
        publish(args.materials, work, stage, target, cover, credits)
    else:
        print(f"Staged coverage: {len(cover)}/{len(target)} counties.", flush=True)


if __name__ == "__main__":
    main()
