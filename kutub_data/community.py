"""Adds, confirms or removes places sent in by people, after they were reviewed.

Used by the "Review a place" button on GitHub (.github/workflows/review.yml).

Community places live in community/places.jsonl, apart from the OpenStreetMap files.
Everything here is public. Proof photos and links stay in the private form and never come here.
"""
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from .build import metres, name_key, publish_file, read_region, update_manifest

SUBTYPES = {
    "library": {"public", "university", "community", "village", "independent", "private", "mobile", "book_sharing_box"},
    "bookstore": {"new", "second_hand", "rare", "comics", "independent", "stall", "popup"},
}
TEXT_LIMITS = {"name": 120, "hours": 200, "items": 300, "directions": 300, "website": 300}
NEARBY_METRES = 100
PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


class Problem(Exception):
    """Something the reviewer has to look at."""


def read_submission(text):
    """Checks the line copied from the form. Unknown fields are ignored."""
    try:
        data = json.loads(text)
        kind, lat, lon = data["type"], float(data["lat"]), float(data["lon"])
    except (ValueError, KeyError, TypeError) as error:
        raise Problem("The pasted line is not complete. Copy the whole 'data' line, from { to }.") from error
    if kind not in SUBTYPES:
        raise Problem(f"Unknown type: {kind}")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) == (0, 0):
        raise Problem("The map pin is not valid.")
    place = {"type": kind, "lat": round(lat, 6), "lon": round(lon, 6)}
    subtype = data.get("subtype")
    if subtype:
        if subtype not in SUBTYPES[kind]:
            raise Problem(f"'{subtype}' is not a kind of {kind}.")
        place["subtypes"] = [subtype]
    for field, limit in TEXT_LIMITS.items():
        value = " ".join(str(data.get(field) or "").split())
        if len(value) > limit:
            raise Problem(f"'{field}' is longer than {limit} letters.")
        if value:
            place[field] = value
    if "name" not in place:
        raise Problem("The name is missing.")
    if "website" in place and not re.match(r"^https?://[^\s/]+\.[^\s]+$", place["website"], re.I):
        raise Problem("The website must start with https://")
    for field in ("name", "hours", "items", "directions"):
        if PHONE.search(place.get(field, "")):
            raise Problem(f"'{field}' seems to contain a phone number. Remove it before approving.")
    return place


def similar(place, others):
    """Places of the same type very close by, or with the same name within 1 km."""
    found = []
    for other in others:
        distance = metres(place, other)
        same_name = name_key(place) == name_key(other)
        if other["type"] == place["type"] and (distance <= NEARBY_METRES or same_name and distance <= 1000):
            found.append((distance, other))
    return sorted(found, key=lambda item: item[0])


def add(places, text, nearby, timezone_at, today, gem=False, anyway=False):
    place = read_submission(text)
    matches = similar(place, nearby + places)
    if matches and not anyway:
        lines = [f"- {o.get('name', 'unnamed')}, {d:.0f} m away ({o['id']})" for d, o in matches]
        raise Problem("This may already be listed:\n" + "\n".join(lines) +
                      "\nIf it is a different place, run again and tick 'Add even if similar'.")
    key = f"{name_key(place)}|{place['lat']}|{place['lon']}"
    place = {
        "id": "community/" + hashlib.sha256(key.encode()).hexdigest()[:10],
        "source": "Community",
        **place,
        "timezone": timezone_at(lng=place["lon"], lat=place["lat"]),
        "updated": today.isoformat(),
        "confirmed": today.isoformat(),
    }
    if gem:
        place["gem"] = True
    if any(p["id"] == place["id"] for p in places):
        raise Problem("This exact place was already approved.")
    return places + [place], f"Added {place['name']} ({place['id']})"


def find(places, place_id):
    if place_id.startswith("osm/"):
        raise Problem("This place comes from OpenStreetMap. Correct it on openstreetmap.org instead.")
    for place in places:
        if place["id"] == place_id:
            return place
    raise Problem(f"No community place has the ID {place_id}")


def confirm(places, place_id, today):
    chosen = find(places, place_id)
    changed = {**chosen, "confirmed": today.isoformat(), "updated": today.isoformat()}
    return [changed if p is chosen else p for p in places], f"Confirmed {chosen['name']}"


def remove(places, place_id):
    chosen = find(places, place_id)
    return [p for p in places if p is not chosen], f"Removed {chosen['name']}"


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line] if path.exists() else []


def main(environment, root, timezone_at, today):
    action, text = environment["ACTION"], environment["PLACE"].strip()
    source, out = root / "community/places.jsonl", root / "data/v1"
    places = load(source)
    if action == "Add":
        manifest = json.loads((out / "manifest.json").read_text())
        nearby = [p for region in manifest["regions"].values() for p in read_region(out, region)]
        places, message = add(places, text, nearby, timezone_at, today,
                              environment.get("GEM") == "true", environment.get("ANYWAY") == "true")
    elif action == "Still here":
        places, message = confirm(places, text, today)
    elif action == "Closed or moved":
        places, message = remove(places, text)
    else:
        raise Problem(f"Unknown action: {action}")
    places.sort(key=lambda p: p["id"])
    source.parent.mkdir(exist_ok=True)
    source.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in places))
    update_manifest(out, {}, today, community=publish_file(out, "community", places))
    return message


if __name__ == "__main__":
    from timezonefinder import TimezoneFinder

    try:
        result = main(os.environ, Path("."), TimezoneFinder().timezone_at, datetime.date.today())
    except Problem as problem:
        result = f"Not done. {problem}"
        print(result)
        failed = True
    else:
        print(result)
        failed = False
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(result + "\n")
    sys.exit(failed)
