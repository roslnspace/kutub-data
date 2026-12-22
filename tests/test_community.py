import datetime
import json

import pytest

from kutub_data import build, community
from kutub_data.community import Problem

TODAY = datetime.date(2026, 12, 22)
ZONE = lambda lng, lat: "Asia/Kuala_Lumpur"
STALL = {"v": 1, "type": "bookstore", "subtype": "stall", "name": "Test Stall", "lat": 3.1, "lon": 101.7,
         "hours": "Sundays only", "directions": "basement, behind the market", "proof": "https://secret.example"}


def line(**changes):
    return json.dumps({**STALL, **changes})


def add(text, places=(), nearby=(), **options):
    return community.add(list(places), text, list(nearby), ZONE, TODAY, **options)


def test_approved_place_keeps_only_public_fields():
    (place,), _ = add(line(), gem=True)
    assert place["id"].startswith("community/") and place["source"] == "Community" and place["gem"] is True
    assert place["subtypes"] == ["stall"] and place["hours"] == "Sundays only" and place["confirmed"] == "2026-12-22"
    assert "secret" not in json.dumps(place)


@pytest.mark.parametrize("text", [
    "hello", "{}", "[]", line(type="cafe"), line(subtype="public"), line(name="  "), line(lat=99), line(lat=0, lon=0),
    line(name="x" * 121), line(website="javascript:alert(1)"), line(directions="call 012-345 6789"),
])
def test_bad_submissions_are_refused(text):
    with pytest.raises(Problem):
        add(text)


def test_possible_duplicates_stop_unless_the_reviewer_insists():
    near = {"id": "osm/n1", "type": "bookstore", "name": "Other", "lat": 3.1005, "lon": 101.7}
    same_name = {"id": "osm/n2", "type": "bookstore", "name": "test stall", "lat": 3.105, "lon": 101.7}
    library = {"id": "osm/n3", "type": "library", "name": "Library", "lat": 3.1, "lon": 101.7}
    for other in (near, same_name):
        with pytest.raises(Problem, match="may already be listed"):
            add(line(), nearby=[other])
    assert len(add(line(), nearby=[near], anyway=True)[0]) == 1
    assert len(add(line(), nearby=[library])[0]) == 1
    places, _ = add(line())
    with pytest.raises(Problem, match="already approved"):
        add(line(), places=places, anyway=True)


def test_confirm_and_remove():
    places, _ = add(line())
    later = datetime.date(2027, 6, 1)
    places, _ = community.confirm(places, places[0]["id"], later)
    assert places[0]["confirmed"] == "2027-06-01"
    assert community.remove(places, places[0]["id"])[0] == []
    with pytest.raises(Problem, match="OpenStreetMap"):
        community.confirm(places, "osm/n1", later)
    with pytest.raises(Problem, match="No community place"):
        community.remove(places, "community/none")


def test_whole_review_updates_the_list_and_keeps_osm_separate(tmp_path):
    out = tmp_path / "data/v1"
    osm = [{"id": "osm/n1", "type": "library", "name": "Far", "lat": 5.0, "lon": 100.0}]
    build.update_manifest(out, {"MY": build.write_region(out, "MY", osm, "x")}, TODAY)
    community.main({"ACTION": "Add", "PLACE": line(), "GEM": "true"}, tmp_path, ZONE, TODAY)
    manifest = json.loads((out / "manifest.json").read_text())
    published = build.read_region(out, manifest["community"])
    assert [p["name"] for p in published] == ["Test Stall"]
    assert build.read_region(out, manifest["regions"]["MY"]) == osm
    # The monthly OpenStreetMap update leaves community places alone.
    build.update_manifest(out, {"MY": build.write_region(out, "MY", osm, "y")}, TODAY)
    assert json.loads((out / "manifest.json").read_text())["community"] == manifest["community"]
    community.main({"ACTION": "Closed or moved", "PLACE": published[0]["id"]}, tmp_path, ZONE, TODAY)
    manifest = json.loads((out / "manifest.json").read_text())
    assert build.read_region(out, manifest["community"]) == []
