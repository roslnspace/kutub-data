"""Reads libraries and bookstores from OpenStreetMap's official file of the whole world.

    python -m kutub_data.planet            # writes work/<file name>/places.json
    python -m kutub_data.planet --borders  # also renews kutub_data/borders.json.gz (needed very rarely)

OpenStreetMap publishes the file on Amazon's Open Data service, which is made for large downloads, so this does not
use the volunteer servers. The file (over 90 GB) is read in small pieces and never saved as a whole. It is sorted:
points, then outlines ("ways"), then groups ("relations"). Reading the parts from last to first tells us which
outlines and points are needed before we get to them. Finished pieces are kept in work/, so running it again
carries on where it stopped.
"""
import argparse
import datetime
import json
import pickle
import re
import struct
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import osmium

from .tags import classify

BUCKET = "https://osm-planet-eu-central-1.s3.dualstack.eu-central-1.amazonaws.com/"
USER_AGENT = "kutub-data/1.0 (+https://github.com/roslnspace/kutub-data)"
POINT = [("id", "i8"), ("lon", "f8"), ("lat", "f8")]
PIECE = 64_000_000
MARK = b"\x0a\x07OSMData"  # Every block of the file starts with four bytes and then this.
WORKERS = 6
KINDS = {"n": osmium.osm.NODE, "w": osmium.osm.WAY, "r": osmium.osm.RELATION}


def read(url, start=None, end=None, tries=6):
    headers = {"User-Agent": USER_AGENT}
    if start is not None:
        headers["Range"] = f"bytes={start}-{end - 1}"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as answer:
                data = answer.read()
            if start is None or len(data) == end - start:
                return data
        except OSError as error:
            if attempt == tries - 1:
                raise
            print(f"  {error!r}, trying again", flush=True)
        time.sleep(5 * 2 ** attempt)
    raise OSError("The download keeps stopping early")


def newest():
    """Address and size of the newest world file."""
    for year in (datetime.date.today().year, datetime.date.today().year - 1):
        listing = read(f"{BUCKET}?list-type=2&prefix=planet/pbf/{year}/planet-").decode()
        found = re.findall(r"<Key>([^<]+\.osm\.pbf)</Key>.*?<Size>(\d+)</Size>", listing)
        if found:
            name, size = max(found)
            return BUCKET + name, int(size)
    raise RuntimeError("No world file was found")


def _number(data, i):
    value = shift = 0
    while True:
        byte = data[i]
        value |= (byte & 127) << shift
        i, shift = i + 1, shift + 7
        if byte < 128:
            return value, i


def block_end(data, start):
    """Where the block that starts here ends. Its header says how long the block is."""
    length, = struct.unpack(">I", data[start:start + 4])
    i, stop, size = start + 4, start + 4 + length, None
    while i < stop:
        key, i = _number(data, i)
        value, i = _number(data, i)
        if key & 7 == 2:
            i += value
        elif key >> 3 == 3:
            size = value
    return stop + size


def blocks(url, start, end, size):
    """All whole blocks that start between [start] and [end], and where the last one begins inside them."""
    extra = 100_000  # Enough for the header of a block that starts just before the end.
    data = read(url, start, min(end + extra, size))
    first = data.find(MARK) - 4
    if first < 0 or start + first >= end:
        return b"", 0
    here = last = first
    while here < end - start and here < size - start:
        last, here = here, block_end(data, here)
        if here + extra > len(data) and start + len(data) < size:
            data += read(url, start + len(data), min(start + here + extra, size))
    return data[first:here], last - first


def objects(header, data, kind=None, *filters):
    entities = KINDS[kind] if kind else osmium.osm.ALL
    found = osmium.FileProcessor(osmium.io.FileBuffer(header + data, "osm.pbf"), entities)
    for one in filters:
        found = found.with_filter(one)
    return found


def find_part(kind, header, url, start, size):
    """A place in the file shortly before the first object of this kind, and one shortly after."""
    low, high = start, size
    while high - low > 8_000_000:
        middle = (low + high) // 2
        data = read(url, middle, min(middle + 4_000_000, size))
        first = data.index(MARK) - 4
        stop = block_end(data, first)
        if stop > len(data):
            data += read(url, middle + len(data), middle + stop)
        seen = next(iter(objects(header, data[first:stop]))).type_str()
        low, high = (low, middle) if "nwr".index(seen) >= "nwr".index(kind) else (middle, high)
    return low, high


def element(item):
    return {"type": {"n": "node", "w": "way", "r": "relation"}[item.type_str()], "id": item.id,
            "timestamp": item.timestamp.isoformat()[:19] + "Z", "tags": dict(item.tags)}


def is_place(item):
    tags = item.tags
    shop = tags.get("shop", "")
    return (tags.get("amenity") in ("library", "public_bookcase", "mobile_library")
            or "book" in shop or "comic" in shop or shop == "second_hand") and classify(dict(tags)) is not None


def is_country(item):
    # Not only boundary=administrative: Palestine is "disputed" and Svalbard is "statistical".
    return "boundary" in item.tags and ("ISO3166-1" in item.tags or "ISO3166-1:alpha2" in item.tags)


def read_piece(job):
    """Runs in its own process. Returns the places in this piece and the parts that were asked for."""
    kind, url, size, start, end, header, wanted_file, borders, result = job
    if result.exists():
        return result
    data, last = blocks(url, start, end, size)
    places, parts = [], []
    if data:
        for item in objects(header, data, kind, osmium.filter.KeyFilter("amenity", "shop", "ISO3166-1", "ISO3166-1:alpha2")):
            country = kind == "r" and borders and is_country(item)
            if not country and not is_place(item):
                continue
            place = element(item)
            if country:
                place["country"] = item.tags.get("ISO3166-1:alpha2") or item.tags.get("ISO3166-1")
            if kind == "n":
                place.update(lat=item.lat, lon=item.lon)
            elif kind == "w":
                place["nodes"] = [n.ref for n in item.nodes]
            else:
                place["members"] = [(m.type, m.ref, m.role) for m in item.members if m.type != "r"]
            places.append(place)
        if wanted_file:
            wanted = np.load(wanted_file, mmap_mode="r")
            lowest = min((o.id for o in objects(header, data[:block_end(data, 0)], kind)), default=None)
            highest = max((o.id for o in objects(header, data[last:], kind)), default=None)
            low = 0 if lowest is None else np.searchsorted(wanted, lowest)
            high = len(wanted) if highest is None else np.searchsorted(wanted, highest, "right")
            here = wanted[low:high].tolist()
            if here:
                for item in objects(header, data, kind, osmium.filter.IdFilter(here)):
                    parts.append((item.id, item.lon, item.lat) if kind == "n" else (item.id, [n.ref for n in item.nodes]))
    if kind == "n":
        parts = np.array(parts, dtype=POINT)
    temporary = result.with_suffix(".part")
    temporary.write_bytes(pickle.dumps((places, parts)))
    temporary.replace(result)
    return result


def read_part(kind, url, size, start, end, header, work, wanted, borders):
    wanted_file = None
    if wanted:
        wanted_file = work / f"wanted-{kind}.npy"
        np.save(wanted_file, np.unique(np.fromiter(wanted, "i8")))
    jobs = [(kind, url, size, at, min(at + PIECE, end), header, wanted_file, borders, work / f"{kind}-{at}.pickle")
            for at in range(start, end, PIECE)]
    places, parts, began = [], [], time.time()
    with ProcessPoolExecutor(WORKERS) as pool:
        for done, result in enumerate(pool.map(read_piece, jobs), 1):
            some, more = pickle.loads(result.read_bytes())
            places += some
            parts.append(more)
            if done % 100 == 0 or done == len(jobs):
                print(f"{kind}: {done}/{len(jobs)} pieces, {len(places)} entries, {time.time() - began:.0f} s", flush=True)
    return places, parts


class Points:
    """Finds the position of a point by its number, without using much memory."""

    def __init__(self, parts):
        self.table = np.concatenate(parts)
        self.table.sort(order="id")

    def get(self, numbers):
        numbers = np.asarray(numbers, "i8")
        at = np.minimum(np.searchsorted(self.table["id"], numbers), max(len(self.table) - 1, 0))
        found = self.table[at] if len(self.table) else self.table
        return found[found["id"] == numbers] if len(found) else found


def centre(points):
    """The middle of the box around the shape. None when no part of it could be found."""
    if not len(points):
        return None
    return {"lat": float(points["lat"].min() + points["lat"].max()) / 2,
            "lon": float(points["lon"].min() + points["lon"].max()) / 2}


def finish(nodes, ways, relations, points, lines):
    """Gives every outline and group one position, in the same form as the other OpenStreetMap tools."""
    for way in ways:
        way["center"] = centre(points.get(way.pop("nodes")))
    for relation in relations:
        members = relation.pop("members")
        numbers = [m[1] for m in members if m[0] == "n"]
        for m in members:
            if m[0] == "w":
                numbers += lines.get(m[1], [])
        relation["center"] = centre(points.get(numbers))
    return [e for e in nodes + ways + relations if "lat" in e or e["center"]]


def collect(work, borders=False):
    url, size = newest()
    work = work / Path(url).name.removesuffix(".osm.pbf")
    work.mkdir(parents=True, exist_ok=True)
    print(url, f"{size / 1e9:.1f} GB", flush=True)
    start = read(url, 0, 100_000)
    header = start[:block_end(start, 0)]
    ways_from, ways_after = find_part("w", header, url, len(header), size)
    relations_from, relations_after = find_part("r", header, url, ways_from, size)

    relations, _ = read_part("r", url, size, relations_from, size, header, work, None, borders)
    members = {m[1] for r in relations for m in r["members"] if m[0] == "w"}
    ways, parts = read_part("w", url, size, ways_from, relations_after, header, work, members, borders)
    lines = {number: nodes for part in parts for number, nodes in part}
    needed = {n for w in ways for n in w["nodes"]} | {n for nodes in lines.values() for n in nodes}
    needed |= {m[1] for r in relations for m in r["members"] if m[0] == "n"}
    nodes, parts = read_part("n", url, size, len(header), ways_after, header, work, needed, borders)
    points = Points(parts)
    if borders:
        from .borders import write_borders
        write_borders([r for r in relations if "country" in r], lines, points)
    elements = finish(nodes, ways, [r for r in relations if "country" not in r], points, lines)
    date = re.search(r"planet-(\d\d)(\d\d)(\d\d)", url)
    result = {"date": "20{}-{}-{}".format(*date.groups()), "elements": elements}
    temporary = work / "places.part"
    temporary.write_text(json.dumps(result, ensure_ascii=False))
    temporary.replace(work / "places.json")
    print(f"{len(elements)} entries", flush=True)
    return work / "places.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--borders", action="store_true")
    options = parser.parse_args()
    collect(options.work, options.borders)
