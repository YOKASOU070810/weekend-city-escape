"""Build map materials from AreaCity CSVs, or refresh the demo weather."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
MAP_DIR = ROOT / "地图和行政区划数据"
DISTANCE_DIR = ROOT / "距离和用时所需资料"
TOURISM_DIR = ROOT / "县区旅游资料"
WEATHER_DIR = ROOT / "次日天气"
ORIGINS = {"1201": "天津", "3601": "南昌"}
RADIUS_KM = 300
SPEED_KMH = 80
MAP_SOURCE = "https://github.com/xiangyuecn/AreaCity-JsSpider-StatsGov/releases/tag/2025.251231.260403"
WEATHER_SOURCE = "https://api.open-meteo.com/v1/forecast"


def write_json(path, data, pretty=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        kwargs = {"indent": 2} if pretty else {"separators": (",", ":")}
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, **kwargs)
        stream.write("\n")
    temp.replace(path)


def distance_km(first, second):
    lng1, lat1, lng2, lat2 = map(math.radians, (*first, *second))
    chord = (math.sin((lat2 - lat1) / 2) ** 2
             + math.cos(lat1) * math.cos(lat2)
             * math.sin((lng2 - lng1) / 2) ** 2)
    return 12742.0176 * math.asin(math.sqrt(min(1, chord)))


def to_ring(raw, exterior):
    points = [list(map(float, point.split())) for point in raw.split(",")]
    if points[0] != points[-1]:
        points.append(points[0])
    if len(points) < 4:
        raise ValueError("Boundary ring has fewer than three vertices")
    area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:]))
    if (area > 0) != exterior:
        points.reverse()
    return points


def feature(record, raw):
    polygons = []
    for part in raw.split(";"):
        rings = [to_ring(ring, index == 0) for index, ring in enumerate(part.split("~"))]
        polygons.append(rings)
    geometry = ({"type": "Polygon", "coordinates": polygons[0]} if len(polygons) == 1
                else {"type": "MultiPolygon", "coordinates": polygons})
    return {"type": "Feature", "id": record["id"], "properties": record, "geometry": geometry}


def build_map(level_file, geo_file, output, distance_output):
    csv.field_size_limit(32 * 1024 * 1024)
    with level_file.open(encoding="utf-8-sig", newline="") as stream:
        levels = {row["id"]: row for row in csv.DictReader(stream)}
    places = {"0": [], "1": [], "2": []}
    province_features, demo_features = [], []
    with geo_file.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            place_id = row["id"]
            if place_id[:2] in {"46", "71"} or row["geo"] in {"", "EMPTY"}:
                continue
            level = levels[place_id]
            if row["deep"] == "2" and place_id == row["pid"] + "00" and len(row["pid"]) == 4:
                # This row duplicates a prefecture-level city with no county tier.
                continue
            record = {
                "id": place_id,
                "parent_id": row["pid"],
                "adcode": level["ext_id"][:6],
                "name": row["name"],
                "full_name": row["ext_path"],
                "center": list(map(float, row["geo"].split())),
            }
            places[row["deep"]].append(record)
            if row["polygon"] in {"", "EMPTY"}:
                continue
            if row["deep"] == "0":
                province_features.append(feature(record, row["polygon"]))

    cities = {record["id"]: record for record in places["1"]}
    counties = {record["id"]: record for record in places["2"]}
    demo = {}
    for origin_id, origin_name in ORIGINS.items():
        origin = cities[origin_id]
        candidates = []
        for county in places["2"]:
            km = distance_km(origin["center"], county["center"])
            if km <= RADIUS_KM:
                candidates.append({
                    **county, "distance_km": round(km, 2),
                    "estimated_minutes": round(km / SPEED_KMH * 60),
                })
        candidates.sort(key=lambda row: row["distance_km"])
        demo[origin_name] = {"origin": origin, "counties": candidates}

    demo_ids = {row["id"] for group in demo.values() for row in group["counties"]}
    with geo_file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["id"] in demo_ids and row["polygon"] not in {"", "EMPTY"}:
                demo_features.append(feature(counties[row["id"]], row["polygon"]))

    metadata = {"source": MAP_SOURCE, "coordinate_system": "GCJ-02"}
    write_json(output / "locations.json", {
        **metadata, "origins": places["1"], "counties": places["2"],
    })
    write_json(distance_output / "demo-counties.json", {
        **metadata, "radius_km": RADIUS_KM, "estimated_speed_kmh": SPEED_KMH, "groups": demo,
    })
    for name, features in (("provinces", province_features), ("demo-boundaries", demo_features)):
        write_json(output / f"{name}.geojson", {
            "type": "FeatureCollection", **metadata, "features": features,
        })
    print(f"Map: {len(cities)} cities, {len(counties)} counties, "
          f"{len(province_features)} province features, {len(demo_features)} demo boundaries")
    for group in demo.values():
        print(f"  {group['origin']['name']}: {len(group['counties'])} candidates")


def repair_county_feature(record, raw):
    from shapely import make_valid, orient_polygons
    from shapely.geometry import mapping, shape

    result = feature(record, raw)
    geometry = shape(result["geometry"])
    if geometry.is_valid:
        return result, False
    repaired = make_valid(geometry, method="structure", keep_collapsed=False)
    if repaired.is_empty or not repaired.is_valid or repaired.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError(f"Could not repair county geometry: {record['id']}")
    result["geometry"] = mapping(orient_polygons(repaired))
    return result, True


def build_county_boundaries(geo_file, locations_file, output):
    csv.field_size_limit(32 * 1024 * 1024)
    locations = json.loads(locations_file.read_text(encoding="utf-8-sig"))
    counties = {record["id"]: record for record in locations["counties"]}
    if not counties:
        raise ValueError("No counties in the locations file")

    raw_by_province = {}
    seen = set()
    with geo_file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            county_id = row["id"]
            if county_id not in counties:
                continue
            if county_id in seen or row["deep"] != "2" or row["polygon"] in {"", "EMPTY"}:
                raise ValueError(f"Invalid county boundary row: {county_id}")
            seen.add(county_id)
            province_code = county_id[:2] + "0000"
            raw_by_province.setdefault(province_code, []).append((counties[county_id], row["polygon"]))

    missing = counties.keys() - seen
    if missing:
        raise ValueError(f"Missing boundaries for county IDs: {', '.join(sorted(missing))}")

    metadata = {"source": MAP_SOURCE, "coordinate_system": locations["coordinate_system"]}
    province_index = {}
    repair_count = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp)
        for province_code, rows in sorted(raw_by_province.items()):
            name = rows[0][0]["full_name"].split()[0]
            filename = f"{province_code}.geojson"
            features = []
            for record, polygon in rows:
                boundary, repaired = repair_county_feature(record, polygon)
                features.append(boundary)
                repair_count += int(repaired)
            write_json(staged / filename, {
                "type": "FeatureCollection", **metadata, "features": features,
            })
            province_index[province_code] = {
                "name": name, "file": filename, "county_count": len(features),
            }
        write_json(staged / "index.json", {
            **metadata, "county_count": len(counties), "repaired_count": repair_count,
            "provinces": province_index,
        }, pretty=True)

        output.mkdir(exist_ok=True)
        for province in province_index.values():
            filename = province["file"]
            (staged / filename).replace(output / filename)
        (staged / "index.json").replace(output / "index.json")
    print(f"County boundaries: {len(counties)} counties across {len(province_index)} province files")
    print(f"Repaired {repair_count} source geometries")


def weather_name(code):
    if code == 0:
        return "晴"
    if code in {1, 2}:
        return "多云"
    if code == 3:
        return "阴"
    if code in {45, 48}:
        return "雾"
    if code in {51, 53, 55, 56, 57}:
        return "毛毛雨"
    if code in {61, 63, 65, 66, 67, 80, 81, 82}:
        return "雨"
    if code in {71, 73, 75, 77, 85, 86}:
        return "雪"
    if code in {95, 96, 99}:
        return "雷雨"
    return None


def refresh_weather(locations_path, tourism_path, output):
    locations = json.loads(locations_path.read_text(encoding="utf-8-sig"))
    tourism = json.loads(tourism_path.read_text(encoding="utf-8-sig"))
    counties = {row["id"]: row for row in locations["counties"]}
    selected = [counties[row["county_id"]] for row in tourism]
    if not selected:
        raise ValueError("No selected counties in tourism.json")
    local_zone = timezone(timedelta(hours=8))
    fetched_at = datetime.now(local_zone)
    tomorrow = (fetched_at.date() + timedelta(days=1)).isoformat()
    records = []
    for offset in range(0, len(selected), 20):
        batch = selected[offset:offset + 20]
        query = urllib.parse.urlencode({
            "latitude": ",".join(str(place["center"][1]) for place in batch),
            "longitude": ",".join(str(place["center"][0]) for place in batch),
            "daily": "weather_code,temperature_2m_min,temperature_2m_max",
            "timezone": "Asia/Shanghai", "forecast_days": 2,
        })
        with urllib.request.urlopen(f"{WEATHER_SOURCE}?{query}", timeout=20) as response:
            forecast = json.load(response)
        if isinstance(forecast, dict):
            forecast = [forecast]
        if len(forecast) != len(batch):
            raise ValueError("Weather response does not match the number of requested counties")
        for place, result in zip(batch, forecast):
            daily = result["daily"]
            index = daily["time"].index(tomorrow)
            code = daily["weather_code"][index]
            records.append({
                "county_id": place["id"], "name": place["name"], "date": tomorrow,
                "weather_code": code, "weather": weather_name(code),
                "low_c": daily["temperature_2m_min"][index],
                "high_c": daily["temperature_2m_max"][index],
            })
    write_json(output, {
        "source": WEATHER_SOURCE, "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "records": records,
    }, pretty=True)
    print(f"Saved {len(records)} forecasts for {tomorrow}: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    map_parser = commands.add_parser("map", help="Convert two AreaCity CSV files")
    map_parser.add_argument("levels", type=Path)
    map_parser.add_argument("geo", type=Path)
    map_parser.add_argument("--output", type=Path, help="Write all map outputs to this directory")
    boundaries_parser = commands.add_parser("county-boundaries", help="Export county GeoJSON files by province")
    boundaries_parser.add_argument("geo", type=Path)
    boundaries_parser.add_argument("--locations", type=Path, default=MAP_DIR / "locations.json")
    boundaries_parser.add_argument("--output", type=Path, default=MAP_DIR / "county-boundaries")
    weather_parser = commands.add_parser("weather", help="Fetch tomorrow's weather for tourism.json")
    weather_parser.add_argument("--locations", type=Path, default=MAP_DIR / "locations.json")
    weather_parser.add_argument("--tourism", type=Path, default=TOURISM_DIR / "tourism.json")
    weather_parser.add_argument("--output", type=Path, default=WEATHER_DIR / "weather.json")
    args = parser.parse_args()
    if args.command == "map":
        build_map(args.levels, args.geo, args.output or MAP_DIR, args.output or DISTANCE_DIR)
    elif args.command == "county-boundaries":
        build_county_boundaries(args.geo, args.locations, args.output)
    else:
        refresh_weather(args.locations, args.tourism, args.output)


if __name__ == "__main__":
    main()




