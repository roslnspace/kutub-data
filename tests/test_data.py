import datetime
import gzip
import io
import json
import urllib.error

import pytest

from kutub_data import build, cities, collect, report
from kutub_data.tags import CHECK, classify, rejection

TODAY = datetime.date(2026, 12, 22)
ZONE = lambda lng, lat: "Asia/Kuala_Lumpur"


def node(number, lat=3.1, lon=101.7, kind="node", **tags):
    tags = {k.replace("__", ":"): v for k, v in tags.items()}
    where = {"lat": lat, "lon": lon} if kind == "node" else {"center": {"lat": lat, "lon": lon}}
    return {"type": kind, "id": number, **where, "timestamp": "2024-05-01T00:00:00Z", "user": "someone", "tags": tags}


def built(*elements):
    return build.build_country({"elements": list(elements)}, ZONE, TODAY)


@pytest.mark.parametrize("tags,expected", [
    ({"amenity": "library"}, ("library", set())),
    ({"amenity": "library", "library": "public"}, ("library", {"public"})),
    ({"amenity": "library", "name": "Perpustakaan Awam Pendang"}, ("library", {"public"})),
    ({"amenity": "library", "name": "X", "name:en": "Fraser's Hill Community Library"}, ("library", {"community"})),
    ({"amenity": "library", "name": "National Library", "library": "public"}, ("library", {"public"})),
    ({"amenity": "library", "name": "Village Hidden Stall"}, ("library", set())),
    ({"amenity": "public_bookcase"}, ("library", {"book_sharing_box"})),
    ({"amenity": "mobile_library"}, ("library", {"mobile"})),
    ({"shop": "books"}, ("bookstore", set())),
    ({"shop": "books;stationery", "second_hand": "yes"}, ("bookstore", {"second_hand", "new"})),
    ({"shop": "books", "second_hand": "only", "books": "antiquarian"}, ("bookstore", {"second_hand", "rare"})),
    ({"shop": "comics"}, ("bookstore", {"comics"})),
    ({"shop": "books", "street_vendor": "yes"}, ("bookstore", {"stall"})),
    ({"shop": "bookmaker"}, None),
    ({"shop": "second_hand"}, None),
])
def test_classify(tags, expected):
    assert classify(tags) == expected


def test_closed_and_private_places_are_left_out():
    assert rejection({"access": "private"}) and rejection({"disused": "yes"}) and rejection({"opening_hours": "off"})
    assert rejection({"access": "customers"}) is None
    assert rejection({"amenity": "library", "name": "Pusat Sumber (Untuk Kakitangan Sahaja)"})
    assert rejection({"amenity": "library", "name": "Perpustakaan Kakitangan"}) is None


def test_missing_details_are_left_out_and_mapper_names_are_never_kept():
    (place,), _, _ = built(node(1, amenity="library"))
    assert place == {"id": "osm/n1", "source": "OpenStreetMap", "type": "library", "lat": 3.1, "lon": 101.7,
                     "timezone": "Asia/Kuala_Lumpur", "updated": "2024-05-01"}


def test_details():
    (place,), _, _ = built(node(
        1, kind="way", shop="books", name=" Kedai  Buku ", name__en="Bookshop", addr__housenumber="5",
        addr__street="Jalan A", addr__postcode="50000", addr__city="Kuala Lumpur", contact__phone="+60 3",
        website="example.com", internet_access="wlan", check_date="2026-01-02", survey__date="2099-01-01"))
    assert place["id"] == "osm/w1" and place["name"] == "Kedai Buku" and place["names"] == {"en": "Bookshop"}
    assert place["address"] == "5 Jalan A, 50000 Kuala Lumpur"
    assert place["website"] == "https://example.com" and place["wifi"] == "yes" and place["confirmed"] == "2026-01-02"


def test_operator_is_kept_for_libraries_only():
    (shop, library), _, _ = built(node(1, shop="books", operator="A Person"), node(2, amenity="library", operator="City"))
    assert "operator" not in shop and library["operator"] == "City"


def test_partial_check_date_is_not_a_confirmation():
    assert build.confirmed({"check_date": "2025"}, TODAY) is None


def test_point_and_building_are_merged_but_branches_are_not():
    kept, removed, _ = built(
        node(1, amenity="library", name="Perpustakaan A"),
        node(2, lat=3.1004, kind="way", amenity="library", name="perpustakaan a", phone="1"),
        node(3, lat=3.2, amenity="library", name="Perpustakaan A"),
        node(4, amenity="library", name="Perpustakaan B"),
        node(5, shop="books", name="Perpustakaan A"),
        node(6, kind="way", amenity="library"),
    )
    assert [p["id"] for p in kept] == ["osm/n3", "osm/n4", "osm/n5", "osm/w2"]
    assert len(removed) == 2


def test_two_unnamed_boxes_side_by_side_both_stay():
    kept, _, _ = built(node(1, amenity="public_bookcase"), node(2, amenity="public_bookcase"))
    assert len(kept) == 2


def test_empty_download_never_replaces_a_good_file():
    with pytest.raises(ValueError):
        built()


def test_files_manifest_and_report(tmp_path):
    raw = {"osm3s": {"timestamp_osm_base": "2026-12-22T00:00:00Z"}, "elements": [
        node(1, amenity="library", name="图书馆"), node(2, shop="books")]}
    kept, removed, rejected = build.build_country(raw, ZONE, TODAY)
    for code in ("MY", "SG"):
        build.update_manifest(tmp_path, {code: build.write_region(tmp_path, code, kept, "x")}, TODAY)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert list(manifest["regions"]) == ["MY", "SG"] and manifest["regions"]["MY"]["libraries"] == 1
    assert "图书馆" in gzip.decompress((tmp_path / manifest["regions"]["MY"]["file"]).read_bytes()).decode()
    check = {"elements": [{"type": "count", "tags": {"total": "1"}} for _ in CHECK]}
    report.write_report(tmp_path, "MY", raw, check, kept, removed, rejected)
    assert "| **Libraries** | 1 |" in (tmp_path / "MY.md").read_text()


def test_only_the_previous_version_is_kept(tmp_path):
    files = []
    for number in (1, 2, 3):
        kept, _, _ = built(node(number, amenity="library"))
        region = build.write_region(tmp_path, "MY", kept, "x")
        build.update_manifest(tmp_path, {"MY": region}, TODAY)
        files.append(region["file"])
    assert {f.name for f in tmp_path.glob("*.gz")} == set(files[1:])


def test_states_are_boxes_around_their_cities():
    def city(lat, lon, country, admin, people):
        return "\t".join(["1", "N", "N", "", str(lat), str(lon), "P", "PPL", country, "", admin, "", "", "", str(people)])

    lines = [city(6.44, 100.2, "MY", "08", 60000), city(6.64, 100.26, "MY", "08", 13000),
             city(-17, 179.5, "FJ", "01", 9), city(-17, -179.5, "FJ", "01", 5)]
    perlis, fiji = cities.states(lines, ["MY.08\tPerlis\tPerlis\t1", "FJ.01\tNorthern\tNorthern\t2"]).splitlines()
    assert perlis.split("\t") == ["Perlis", "MY", "6.4400", "100.2000", "6.3400", "100.1000", "6.7400", "100.3600"]
    assert fiji.split("\t")[5::2] == ["179.4000", "-179.4000"]


def test_fetch_retries_busy_server_and_partial_answers():
    answers = [urllib.error.HTTPError("", 429, "", {"Retry-After": "99"}, None), TimeoutError(),
               {"elements": [], "remark": "runtime error: timed out"}, {"elements": [1]}]
    waits = []

    def opener(request, timeout):
        assert request.get_header("User-agent")
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())

    assert collect.fetch("q", opener, waits.append) == {"elements": [1]}
    assert waits == [99, 60, 120]


def test_finished_countries_are_skipped_on_the_next_run(tmp_path):
    asked = []

    def fetcher(query):
        asked.append(query)
        if len(asked) == 3:
            raise RuntimeError("stopped")
        return {"elements": []}

    with pytest.raises(RuntimeError):
        collect.collect(["MY", "SG"], tmp_path, 20, fetcher, lambda s: None)
    collect.collect(["MY", "SG"], tmp_path, 20, fetcher, lambda s: None)
    assert len(asked) == 5
