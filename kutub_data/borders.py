"""Country borders from OpenStreetMap, made a little simpler. They decide which country file a place goes into."""
import gzip
import json
from collections import Counter
from pathlib import Path

import numpy as np
import shapely

FILE = Path(__file__).with_name("borders.json.gz")
# Outlines from Natural Earth (public domain). The Golan stops 300 m before Israel, because its edge is rough.
OCCUPIED = Path(__file__).with_name("occupied.json")
SIMPLER = 0.001  # Degrees, about 100 metres.
LARGEST_GAP = 2  # Degrees.
NEAR = 0.3  # A place slightly outside every border, for example on a pier, belongs to the nearest country.


def close_gaps(parts):
    """The map is always being edited, so a border can have gaps on the day we read it. Joins the loose ends."""
    merged = shapely.line_merge(shapely.MultiLineString(parts))
    chains = {}  # Loose end: [the other end of the same line, length of that line].
    for line in shapely.get_parts(merged):
        if not line.is_empty and not line.is_ring:
            first, last = line.coords[0], line.coords[-1]
            chains[first], chains[last] = [last, line.length], [first, line.length]
    # A point where three lines meet is not a loose end.
    met = Counter(end for line in shapely.get_parts(merged) if not line.is_empty for end in (line.coords[0], line.coords[-1]))
    loose = [end for end in chains if met[end] == 1]
    pairs = sorted((shapely.Point(a).distance(shapely.Point(b)), a, b) for i, a in enumerate(loose) for b in loose[:i])
    bridges, used = [], set()
    for distance, a, b in pairs:
        if distance > LARGEST_GAP:
            break
        # A short piece must not be closed into a ring of its own; it belongs between two others.
        if a in used or b in used or chains[a][0] == b and distance > chains[a][1] / 5:
            continue
        used |= {a, b}
        bridges.append(shapely.LineString([a, b]))
        far_a, far_b, length = chains[a][0], chains[b][0], chains[a][1] + chains[b][1] + distance
        chains[far_a], chains[far_b] = [far_b, length], [far_a, length]
    return parts + bridges, [round(b.length, 3) for b in bridges]


def write_borders(relations, lines, points, file=FILE):
    shapes = []
    for relation in relations:
        found = [points.get(lines.get(number, [])) for kind, number, role in relation["members"]
                 if kind == "w" and role in ("outer", "inner", "")]
        parts = [shapely.LineString(np.column_stack([p["lon"], p["lat"]])) for p in found if len(p) > 1]
        parts, gaps = close_gaps(parts)
        # Cutting the lines where they cross makes the enclosed areas easy to find. A place inside an enclave is also
        # inside the enclave's own, smaller country.
        cut = shapely.get_parts(shapely.union_all(parts))
        shape = shapely.union_all(list(shapely.polygonize(cut).geoms)) if parts else shapely.Polygon()
        shape = shapely.make_valid(shape.simplify(SIMPLER))
        print(relation["country"], relation["tags"].get("name:en"), relation["id"], round(shape.area, 3),
              f"closed gaps: {gaps}" if gaps else "")
        if not shape.is_empty:
            shapes.append({"country": relation["country"], "relation": relation["id"],
                           "shape": shapely.to_wkt(shape, rounding_precision=4)})
    shapes.sort(key=lambda s: (s["country"], s["relation"]))
    file.write_bytes(gzip.compress(json.dumps(shapes).encode(), 9, mtime=0))


class Countries:
    def __init__(self, shapes=None, occupied=None):
        occupied = occupied or json.loads(OCCUPIED.read_text())
        self.occupied = [(o["instead_of"], o["country"], shapely.from_wkt(o["shape"])) for o in occupied]
        shapes = shapes or json.loads(gzip.decompress(FILE.read_bytes()))
        self.codes = [s["country"] for s in shapes]
        self.shapes = [shapely.from_wkt(s["shape"]) for s in shapes]
        shapely.prepare(self.shapes)
        self.areas = [s.area for s in self.shapes]
        self.tree = shapely.STRtree(self.shapes)

    def at(self, lat, lon):
        """The country of a point. East Jerusalem is Palestine and the Golan Heights is Syria, as the UN sees them."""
        code = self.on_the_map(lat, lon)
        for instead_of, country, shape in self.occupied:
            if code == instead_of and shapely.contains_xy(shape, lon, lat):
                return country
        return code

    def on_the_map(self, lat, lon):
        """The smallest country around the point, so Réunion is itself and not France. None far out at sea."""
        point = shapely.Point(lon, lat)
        inside = self.tree.query(point, predicate="intersects")
        if len(inside):
            return self.codes[min(inside, key=lambda i: self.areas[i])]
        near = self.tree.query_nearest(point, max_distance=NEAR)
        return self.codes[near[0]] if len(near) else None
