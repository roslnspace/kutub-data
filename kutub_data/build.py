"""Cleans the downloads, removes duplicates and writes the files the app will read.

    python -m kutub_data.build MY
"""
import argparse
import datetime
import gzip
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .tags import classify, rejection

FORMAT = 1
SAME_NAME_METRES = 150
UNNAMED_METRES = 25
LANGUAGE_NAME = re.compile(r"^name:([a-z]{2,3}(?:-[A-Za-z]+)?)$")


def text(tags, *keys):
    for key in keys:
        value = " ".join(tags.get(key, "").split())
        if value:
            return value
    return None


def website(tags):
    value = text(tags, "website", "contact:website", "url")
    if value is None:
        return None
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    return value if re.match(r"^https?://[^\s/]+\.[^\s]+$", value, re.I) else None


def address(tags):
    full = text(tags, "addr:full")
    if full:
        return full
    street = " ".join(filter(None, [text(tags, "addr:housenumber"), text(tags, "addr:street", "addr:place")]))
    city = " ".join(filter(None, [text(tags, "addr:postcode"), text(tags, "addr:city")]))
    # A city or postcode alone is still useful; a house number alone is not.
    street = street if text(tags, "addr:street", "addr:place") else ""
    parts = [street, text(tags, "addr:suburb"), city, text(tags, "addr:state")]
    return ", ".join(p for p in parts if p) or None


def confirmed(tags, today):
    """Only a real survey or check date counts. A recent edit does not mean somebody visited."""
    dates = []
    for key in ("check_date", "survey:date"):
        try:
            dates.append(datetime.date.fromisoformat(tags.get(key, "")))
        except ValueError:
            pass
    dates = [d for d in dates if d <= today]
    return max(dates).isoformat() if dates else None


def to_place(element, timezone_at, today):
    tags = element.get("tags", {})
    kind = classify(tags)
    centre = element if "lat" in element else element.get("center")
    if kind is None or centre is None:
        return None
    lat, lon = round(centre["lat"], 6), round(centre["lon"], 6)
    names = {m.group(1): text(tags, k) for k in tags if (m := LANGUAGE_NAME.match(k)) and text(tags, k)}
    place = {
        "id": f"osm/{element['type'][0]}{element['id']}",
        "source": "OpenStreetMap",
        "type": kind[0],
        "subtypes": sorted(kind[1]),
        "name": text(tags, "name", "official_name", "alt_name", "brand"),
        "names": names,
        "lat": lat,
        "lon": lon,
        "address": address(tags),
        "floor": text(tags, "level", "addr:floor"),
        "hours": text(tags, "opening_hours"),
        "phone": text(tags, "phone", "contact:phone", "contact:mobile"),
        "website": website(tags),
        "wheelchair": tags.get("wheelchair") if tags.get("wheelchair") in {"yes", "limited", "no"} else None,
        "wifi": {"wlan": "yes", "no": "no"}.get(tags.get("internet_access")),
        # A bookstore's operator is often a private person, so it is kept for libraries only.
        "operator": text(tags, "operator") if kind[0] == "library" else None,
        "timezone": timezone_at(lng=lon, lat=lat),
        "updated": element.get("timestamp", "")[:10] or None,
        "confirmed": confirmed(tags, today),
    }
    # A missing field is left out. The app then shows "Not available".
    return {k: v for k, v in place.items() if v not in (None, "", [], {})}


def metres(a, b):
    x = math.radians(b["lon"] - a["lon"]) * math.cos(math.radians((a["lat"] + b["lat"]) / 2))
    return 6371000 * math.hypot(x, math.radians(b["lat"] - a["lat"]))


def name_key(place):
    folded = unicodedata.normalize("NFKC", place.get("name", "")).casefold()
    return "".join(c for c in folded if c.isalnum() or unicodedata.category(c).startswith("M"))


def is_duplicate(place, kept):
    """The same place is often mapped twice: once as a point and once as a building."""
    if place["type"] != kept["type"] or place.get("subtypes") != kept.get("subtypes") and "name" not in place:
        return False
    # Different floors or branches side by side are separate places.
    if place.get("floor") and kept.get("floor") and place["floor"] != kept["floor"]:
        return False
    distance = metres(place, kept)
    if name_key(place) and name_key(kept):
        return name_key(place) == name_key(kept) and distance <= SAME_NAME_METRES
    different_shapes = place["id"][4] != kept["id"][4]
    return different_shapes and distance <= UNNAMED_METRES


def remove_duplicates(places):
    kept, removed, grid = [], [], {}
    cell = lambda p: (int(p["lat"] // 0.005), int(p["lon"] // 0.005))
    # Entries with the most details come first, so those are the ones that stay.
    for place in sorted(places, key=lambda p: ("name" not in p, -len(p), p["id"])):
        row, column = cell(place)
        near = [k for r in (-1, 0, 1) for c in range(-3, 4) for k in grid.get((row + r, column + c), [])]
        match = next((k for k in near if is_duplicate(place, k)), None)
        if match:
            removed.append((place, match))
        else:
            kept.append(place)
            grid.setdefault((row, column), []).append(place)
    return sorted(kept, key=lambda p: p["id"]), removed


def build_country(raw, timezone_at, today):
    if not raw["elements"]:
        raise ValueError("The download is empty; keeping the old file.")
    places, rejected = [], Counter()
    for element in raw["elements"]:
        reason = rejection(element.get("tags", {}))
        place = None if reason else to_place(element, timezone_at, today)
        if place:
            places.append(place)
        else:
            rejected[reason or "no usable location"] += 1
    kept, removed = remove_duplicates(places)
    return kept, removed, rejected


def publish_file(folder, label, places):
    """Each version gets its own file name, so a phone never mixes an old list with a new file."""
    lines = "".join(json.dumps(p, ensure_ascii=False, separators=(",", ":")) + "\n" for p in places)
    data = gzip.compress(lines.encode(), 9, mtime=0)  # mtime=0: same places, same file.
    digest = hashlib.sha256(data).hexdigest()
    name = f"{label}-{digest[:12]}.jsonl.gz"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return {"file": name, "sha256": digest, "bytes": len(data)}


def read_region(folder, region):
    return [json.loads(line) for line in gzip.decompress((folder / region["file"]).read_bytes()).decode().splitlines()]


def write_region(folder, country, places, osm_date):
    return {
        **publish_file(folder, country, places),
        "libraries": sum(p["type"] == "library" for p in places),
        "bookstores": sum(p["type"] == "bookstore" for p in places),
        "bounds": [min(p["lat"] for p in places), min(p["lon"] for p in places),
                   max(p["lat"] for p in places), max(p["lon"] for p in places)],
        "osmDate": osm_date,
    }


def update_manifest(folder, regions, today, community=None):
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {"regions": {}}
    changed = dict(regions)
    if community:
        changed["community"] = community
    for label, region in changed.items():
        previous = manifest.get("community") if label == "community" else manifest["regions"].get(label)
        # The version before this one stays for phones that still have yesterday's list.
        keep = {region["file"], (previous or {}).get("file")}
        for old in folder.glob(f"{label}[-.]*jsonl.gz"):
            if old.name not in keep:
                old.unlink()
    manifest = {
        "format": FORMAT,
        "version": today.isoformat(),
        "licence": "ODbL 1.0, https://opendatacommons.org/licenses/odbl/1-0/",
        "attribution": "© OpenStreetMap contributors",
        "community": community or manifest.get("community"),
        "regions": dict(sorted({**manifest["regions"], **regions}.items())),
    }
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    from timezonefinder import TimezoneFinder

    from .report import write_report

    parser = argparse.ArgumentParser()
    parser.add_argument("countries", nargs="+", type=str.upper, metavar="COUNTRY")
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--out", type=Path, default=Path("data/v1"))
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    options = parser.parse_args()
    now, regions, timezone_at = datetime.date.today(), {}, TimezoneFinder().timezone_at
    for code in options.countries:
        raw = json.loads((options.work / f"{code}.json").read_text())
        kept, removed, rejected = build_country(raw, timezone_at, now)
        regions[code] = write_region(options.out, code, kept, raw["osm3s"]["timestamp_osm_base"])
        check = json.loads((options.work / f"{code}.check.json").read_text())
        write_report(options.reports, code, raw, check, kept, removed, rejected)
    update_manifest(options.out, regions, now)
