import datetime
import io
import json

import numpy as np
import osmium
import pytest
import shapely

from kutub_data import borders, build, planet, settlements, world

TODAY = datetime.date(2026, 12, 22)
ZONE = lambda lng, lat: "UTC"


def square(size, x=0, y=0):
    return shapely.box(x - size, y - size, x + size, y + size).wkt


def point(number, lat, lon):
    return {"type": "node", "id": number, "lat": lat, "lon": lon, "timestamp": "2024-05-01", "tags": {"amenity": "library"}}


def test_the_smallest_country_wins_and_piers_belong_to_the_nearest():
    countries = borders.Countries([{"country": "ZA", "shape": square(10)}, {"country": "LS", "shape": square(1)}])
    assert [countries.at(0, 0), countries.at(5, 5), countries.at(10.1, 0), countries.at(40, 40)] == ["LS", "ZA", "ZA", None]


@pytest.mark.parametrize("whole", [True, False])
def test_borders_are_built_from_lines_even_with_a_gap(tmp_path, whole):
    corners = {1: (0, 0), 2: (0, 2), 3: (2, 2), 4: (2, 0), 5: (0.5, 0)}
    points = planet.Points([np.array([(i, x, y) for i, (x, y) in corners.items()], planet.POINT)])
    relation = {"id": 1, "country": "XX", "tags": {}, "members": [("w", 1, "outer"), ("w", 2, "outer"), ("w", 9, "outer")]}
    lines = {1: [1, 2, 3], 2: [3, 4, 5, 1]} if whole else {1: [1, 2, 3], 2: [3, 4, 5]}
    borders.write_borders([relation], lines, points, tmp_path / "b.gz")
    shapes = json.loads(borders.gzip.decompress((tmp_path / "b.gz").read_bytes()))
    assert borders.Countries(shapes).at(1, 1) == "XX"


def test_country_files_and_a_sudden_loss_keeps_the_old_file(tmp_path):
    def run(count, accept=False):
        raw = {"date": "2026-12-14", "elements": [point(i, 1 + i / 100, 1) for i in range(count)] + [point(999, 80, 80)]}
        at = lambda lat, lon: "MY" if lat < 50 else None
        return world.build_world(raw, at, ZONE, TODAY, tmp_path, tmp_path / "world.md", accept)

    assert run(30)[0]["MY"]["libraries"] == 30
    assert "Left out, not in any country: 1" in (tmp_path / "world.md").read_text()
    regions, problems = run(10)
    assert not regions and "MY" in problems[0]
    assert json.loads((tmp_path / "manifest.json").read_text())["regions"]["MY"]["libraries"] == 30
    assert run(10, accept=True)[0]["MY"]["libraries"] == 10


def test_countries_that_are_not_listed():
    elements = [point(1, 1, 1), point(2, 2, 1)]
    groups, _, not_listed, _ = world.by_country(elements, lambda lat, lon: "IL" if lat == 1 else "PS")
    assert list(groups) == ["PS"] and not_listed == 1


def test_country_across_the_180_line():
    assert build.box([{"lat": -17, "lon": 178}, {"lat": -16, "lon": -179}, {"lat": -18, "lon": 177}]) == [-18, 177, -16, -179]
    assert build.box([{"lat": 1, "lon": -80}, {"lat": 2, "lon": 100}]) == [1, -80, 2, 100]
    assert build.box([{"lat": 1, "lon": 5}]) == [1, 5, 1, 5]


@pytest.fixture
def small_world(tmp_path, monkeypatch):
    """A tiny world file, made of many blocks and read in tiny pieces, as the real one is."""
    name = tmp_path / "planet-261214.osm.pbf"
    header = osmium.io.Header()
    with osmium.SimpleWriter(str(name), header=header) as writer:
        for i in range(1, 60001):
            tags = {"amenity": "library", "name": "A"} if i == 30000 else {}
            writer.add_node(osmium.osm.mutable.Node(id=i, location=(i / 1000, 1), tags=tags, version=1))
        for i in range(1, 20001):
            tags = {"shop": "books;stationery"} if i == 15000 else {}
            writer.add_way(osmium.osm.mutable.Way(id=i, nodes=[i, i + 2], tags=tags, version=1))
        writer.add_relation(osmium.osm.mutable.Relation(
            id=1, members=[("w", 100, "outer"), ("w", 200, "outer")], tags={"amenity": "library"}, version=1))
    data = name.read_bytes()

    def fake(url, start=None, end=None):
        return data if start is None else data[start:end]

    monkeypatch.setattr(planet, "read", fake)
    monkeypatch.setattr(planet, "newest", lambda: ("http://x/planet-261214.osm.pbf", len(data)))
    monkeypatch.setattr(planet, "PIECE", 30_000)
    monkeypatch.setattr(planet, "find_part", lambda kind, header, url, start, size: (start, size))
    return tmp_path


def test_points_outlines_and_groups_are_found_in_pieces(small_world):
    result = json.loads(planet.collect(small_world / "work").read_text())
    found = {e["type"]: e for e in result["elements"]}
    assert result["date"] == "2026-12-14" and len(result["elements"]) == 3
    assert (found["node"]["lat"], found["node"]["lon"]) == (1, 30)
    assert found["way"]["center"] == pytest.approx({"lat": 1, "lon": 15.001})
    assert found["relation"]["center"] == pytest.approx({"lat": 1, "lon": 0.151})


def test_download_is_tried_again_when_it_stops_early(monkeypatch):
    answers, waits = [OSError("busy"), b"ab", b"abcd"], []

    def answer(request, timeout):
        assert request.get_header("User-agent") and request.get_header("Range") == "bytes=0-3"
        one = answers.pop(0)
        if isinstance(one, Exception):
            raise one
        return io.BytesIO(one)

    monkeypatch.setattr(planet.urllib.request, "urlopen", answer)
    monkeypatch.setattr(planet.time, "sleep", waits.append)
    assert planet.read("http://x", 0, 4) == b"abcd" and waits == [5, 10]


def test_east_jerusalem_and_golan():
    countries = borders.Countries()
    assert countries.at(31.7855, 35.2305) == "PS"  # Salah al-Din Street
    assert countries.at(33.267, 35.77) == "SY"  # Majdal Shams
    assert countries.at(31.7857, 35.2123) == "IL"  # West Jerusalem
    assert countries.at(33.2482, 35.6456) == "IL"  # Close to the Golan, but outside
    assert countries.at(33.51, 36.29) == "SY" and countries.at(31.9, 35.2) == "PS"


def test_israeli_run_places_are_left_out():
    towns = settlements.Settlements("32.0\t35.0\tsettlement\tA\n32.1\t35.0\ttown\tB")

    def left_out(lat, tags, number=1):
        return towns.leave_out({"type": "node", "id": number, "tags": tags}, lat, 35.0)
    assert left_out(32.0, {}) and left_out(32.1, {"name": "\u05e1\u05e4\u05e8"})
    assert not left_out(32.1, {}) and not left_out(32.0, {"name": "\u0645\u0643\u062a\u0628\u0629"})
    assert not left_out(32.1, {"addr:street": "\u05e6"}, 1366454077) and left_out(32.1, {}, 5842437887)
