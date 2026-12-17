"""Fetch one saved forecast day for the complete project county list."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from collect_attractions import gcj02
from prepare_materials import MAP_DIR, WEATHER_DIR, WEATHER_SOURCE, weather_name, write_json

CHINA_TIME = timezone(timedelta(hours=8))
BATCH_SIZE = 50
LOCATIONS_PER_SECOND = 8.3


def forecast_coordinate(center):
    lng, lat = center
    estimate = center
    for _ in range(2):
        converted = gcj02(*estimate)
        estimate = estimate[0] + lng - converted[0], estimate[1] + lat - converted[1]
    return estimate


def get_batch(counties, target):
    coordinates = [forecast_coordinate(row["center"]) for row in counties]
    query = urlencode({
        "latitude": ",".join(f"{lat:.5f}" for _, lat in coordinates),
        "longitude": ",".join(f"{lon:.5f}" for lon, _ in coordinates),
        "daily": "weather_code,temperature_2m_min,temperature_2m_max",
        "timezone": "Asia/Shanghai",
        "start_date": target, "end_date": target,
    })
    for attempt in range(4):
        try:
            with urlopen(f"{WEATHER_SOURCE}?{query}", timeout=30) as response:
                forecasts = json.load(response)
            break
        except HTTPError as err:
            if attempt == 3 or err.code not in {429, 500, 502, 503, 504}:
                raise
            delay = err.headers.get("Retry-After", "")
            sleep(max(6 * (attempt + 1), int(delay) if delay.isdecimal() else 0))
        except (TimeoutError, URLError):
            if attempt == 3:
                raise
            sleep(5 * (attempt + 1))

    if isinstance(forecasts, dict):
        forecasts = [forecasts]
    if len(forecasts) != len(counties):
        raise ValueError(f"Forecast count mismatch for batch beginning with {counties[0]['id']}")
    records = []
    for position, (county, forecast, point) in enumerate(zip(counties, forecasts, coordinates)):
        if forecast.get("location_id", 0) != position:
            raise ValueError(f"Forecast location order changed for {county['id']}")
        longitude, latitude = point
        if max(abs(forecast["latitude"] - latitude), abs(forecast["longitude"] - longitude)) > 1:
            raise ValueError(f"Unexpected forecast grid for {county['id']}")
        daily = forecast["daily"]
        if daily["time"] != [target]:
            raise ValueError(f"Forecast date mismatch for {county['id']}")
        code = daily["weather_code"][0]
        low, high = daily["temperature_2m_min"][0], daily["temperature_2m_max"][0]
        weather = weather_name(code)
        if weather is None or low is None or high is None or low > high:
            raise ValueError(f"Incomplete forecast for {county['id']}")
        records.append({
            "county_id": county["id"], "name": county["name"], "date": target,
            "weather_code": code, "weather": weather, "low_c": low, "high_c": high,
        })
    return records


def build(locations, output):
    counties = json.loads(locations.read_text(encoding="utf-8-sig"))["counties"]
    if not counties or len(counties) != len({row["id"] for row in counties}):
        raise ValueError("County list is empty or contains duplicate IDs")
    now = datetime.now(CHINA_TIME)
    target = (now.date() + timedelta(days=1)).isoformat()
    records = {}
    futures = []
    print(f"Collecting {len(counties)} forecasts for {target}", flush=True)

    def receive(completed):
        for record in completed.result():
            records[record["county_id"]] = record
        if len(records) % 300 == 0 or len(records) == len(counties):
            print(f"{len(records)}/{len(counties)}", flush=True)

    with ThreadPoolExecutor(max_workers=4) as executor:
        interval = BATCH_SIZE / LOCATIONS_PER_SECOND
        start = monotonic()
        for offset in range(0, len(counties), BATCH_SIZE):
            sleep(max(0, start - monotonic()))
            remaining = []
            for pending in futures:
                if pending.done():
                    receive(pending)
                else:
                    remaining.append(pending)
            futures = remaining
            futures.append(executor.submit(get_batch, counties[offset:offset + BATCH_SIZE], target))
            start = monotonic() + interval
        for future in as_completed(futures):
            receive(future)

    if len(records) != len(counties):
        raise ValueError("Weather file does not cover every input county")
    write_json(output, {
        "source": WEATHER_SOURCE,
        "attribution": "Weather data by Open-Meteo.com",
        "fetched_at": now.isoformat(timespec="seconds"),
        "forecast_date": target,
        "county_count": len(records),
        "records": [records[row["id"]] for row in counties],
    })
    print(f"Saved {len(records)} forecasts for {target}: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--locations", type=Path, default=MAP_DIR / "locations.json")
    parser.add_argument("--output", type=Path, default=WEATHER_DIR / "weather.json")
    args = parser.parse_args()
    build(args.locations, args.output)


if __name__ == "__main__":
    main()
