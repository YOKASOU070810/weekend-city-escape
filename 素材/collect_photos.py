"""Install reviewed Wikimedia Commons photos and link the local website data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
IMAGE_DIR = "景点和小吃图片"
DATA_DIR = "县区旅游资料"
DATASETS = {"attractions": ("attractions.json", "attractions"), "food": ("snacks.json", "food")}
LICENSES = re.compile(r"CC(?:0| (?:BY|BY-SA) [234]\.0)")
MAX_SIZE = 22_000_000
USER_AGENT = "WeekendTripMaterialCollector/1.0 (student travel materials)"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_atomic(path, data):
    temp = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def write_json(path, data):
    original = read_json(path)
    if original == data:
        return
    write_atomic(path, (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def verify_photo(photo, data):
    if not data.startswith(b"\xff\xd8\xff") or len(data) > MAX_SIZE:
        raise ValueError(f"Invalid JPEG: {photo['file']}")
    if sha256(data).hexdigest() != photo["sha256"]:
        raise ValueError(f"The reviewed image differs from the file received: {photo['file']}")


def fetch_photo(photo):
    request = Request(photo["download_url"], headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=35) as response:
        if urlsplit(response.url).hostname not in {"upload.wikimedia.org", "thumb.wikimedia.org"}:
            raise ValueError(f"Unexpected image host: {response.url}")
        return response.read(MAX_SIZE + 1)


def install(root, offline):
    image_dir = root / IMAGE_DIR
    data_dir = root / DATA_DIR
    manifest = read_json(image_dir / "photo-sources.json")
    credit_path = image_dir / "image-credits.json"
    credits = {row["file"]: row for row in read_json(credit_path)}
    datasets = {kind: read_json(data_dir / file) for kind, (file, _) in DATASETS.items()}
    assignments = []
    seen_files = set()

    for photo in manifest:
        file = photo["file"]
        url = urlsplit(photo["download_url"])
        if not re.fullmatch(r"[a-z0-9-]+\.jpg", file) or file in seen_files:
            raise ValueError(f"Invalid or duplicate filename: {file}")
        if (url.scheme != "https" or url.hostname not in {"upload.wikimedia.org", "thumb.wikimedia.org"}
                or urlsplit(photo["source"]).hostname != "commons.wikimedia.org"
                or not LICENSES.fullmatch(photo["license"]) or not photo["author"]
                or urlsplit(photo["license_url"]).hostname != "creativecommons.org"):
            raise ValueError(f"Invalid download source or attribution: {file}")
        seen_files.add(file)
        kind = photo["kind"]
        _, section = DATASETS[kind]
        rows = datasets[kind]["counties"][photo["county_id"]][section]
        matches = [row for row in rows if row["name"] == photo["name"]]
        relative_image = f"{IMAGE_DIR}/{file}"
        if len(matches) != 1:
            raise ValueError(f"Expected one matching data item for: {photo['name']}")
        target = matches[0]
        if target.get("image") and target["image"] != relative_image:
            raise ValueError(f"Existing image differs for: {photo['name']}")
        assignments.append((photo, target, image_dir / file, relative_image))

    for photo, target, path, relative_image in assignments:
        if path.exists():
            verify_photo(photo, path.read_bytes())
        elif offline:
            raise FileNotFoundError(path)
        else:
            media = fetch_photo(photo)
            verify_photo(photo, media)
            write_atomic(path, media)
        target["image"] = relative_image
        target["image_caption"] = photo["caption"]
        credits[photo["file"]] = {field: photo[field] for field in (
            "file", "original", "author", "license", "license_url", "source", "modified",
        )}
        if photo["modified"]:
            credits[photo["file"]]["changes"] = "使用维基共享资源提供的缩小版本"

    write_json(credit_path, list(credits.values()))
    for kind, dataset in datasets.items():
        write_json(data_dir / DATASETS[kind][0], dataset)
    print(f"Verified and linked {len(assignments)} photos.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=ROOT)
    parser.add_argument("--offline", action="store_true", help="Use existing local JPEGs without network access")
    args = parser.parse_args()
    install(args.materials, args.offline)


if __name__ == "__main__":
    main()
