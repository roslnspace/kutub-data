"""Sorts the places of the whole world into country files, cleans them and writes the files the app reads.

    python -m kutub_data.world
"""
import argparse
import datetime
import json
import os
from collections import Counter
from pathlib import Path

from .build import build_country, update_manifest, write_region
from .settlements import COUNTRIES, Settlements

# The owner of Kutub has chosen not to list places here.
NOT_LISTED = {"IL"}

# A country that suddenly loses this share of its places is probably a mistake in the map, not real life.
LARGEST_LOSS = 0.3
SMALL = 20


def by_country(elements, country_at):
    settlements = Settlements()
    groups, nowhere, not_listed, israeli_run = {}, 0, 0, 0
    for element in elements:
        where = element if "lat" in element else element["center"]
        code = country_at(where["lat"], where["lon"])
        if code in NOT_LISTED:
            not_listed += 1
        elif code in COUNTRIES and settlements.leave_out(element, where["lat"], where["lon"]):
            israeli_run += 1
        elif code:
            groups.setdefault(code, []).append(element)
        else:
            nowhere += 1
    return groups, nowhere, not_listed, israeli_run


def suspicious(new, old):
    """[old] is the entry in the current list of files."""
    before = old["libraries"] + old["bookstores"] if old else 0
    return before >= SMALL and new < before * (1 - LARGEST_LOSS)


def share(part, whole):
    return f"{100 * part / whole:.0f}%"


def build_world(raw, country_at, timezone_at, today, out, report, accept=False):
    groups, nowhere, not_listed, israeli_run = by_country(raw["elements"], country_at)
    manifest = out / "manifest.json"
    current = json.loads(manifest.read_text())["regions"] if manifest.exists() else {}
    regions, rows, problems, rejected = {}, [], [], Counter()
    for code in sorted(groups):
        places, removed, left_out = build_country({"elements": groups[code]}, timezone_at, today)
        rejected += left_out
        rejected["duplicate"] += len(removed)
        if not places:
            continue
        if suspicious(len(places), current.get(code)) and not accept:
            problems.append(f"{code}: only {len(places)} places now. The older file was kept. Please check.")
            continue
        regions[code] = write_region(out, code, places, raw["date"])
        libraries = regions[code]["libraries"]
        rows.append((len(places), f"| {code} | {libraries} | {len(places) - libraries} "
                     + "".join(f"| {share(sum(f in p for p in places), len(places))} " for f in ("name", "address", "hours", "phone"))
                     + f"| {regions[code]['bytes'] // 1000} |"))
    problems += [f"{code}: no places now. The older file was kept. Please check." for code in current if code not in groups]
    update_manifest(out, regions, today)

    libraries, bookstores = (sum(r[key] for r in regions.values()) for key in ("libraries", "bookstores"))
    lines = [f"# The world: {libraries + bookstores} places in {len(regions)} countries and territories", "",
             f"{libraries} libraries and {bookstores} bookstores. © OpenStreetMap contributors, ODbL. "
             f"World file of {raw['date']}.", ""]
    lines += [f"- **{p}**" for p in problems]
    lines += [f"- Left out, {reason}: {n}" for reason, n in rejected.most_common()]
    lines += [f"- Left out, not in any country: {nowhere}",
              f"- Not listed by choice ({', '.join(sorted(NOT_LISTED))}): {not_listed}",
              f"- Not listed by choice (Israeli-run or in a settlement, in Palestine and the Golan Heights): {israeli_run}", "",
              "| Country | Libraries | Bookstores | Name | Address | Hours | Phone | kB |", "|---|---|---|---|---|---|---|---|"]
    lines += [row for _, row in sorted(rows, key=lambda r: -r[0])]
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n")
    return regions, problems


if __name__ == "__main__":
    from timezonefinder import TimezoneFinder

    from .borders import Countries

    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--out", type=Path, default=Path("data/v1"))
    parser.add_argument("--report", type=Path, default=Path("reports/world.md"))
    options = parser.parse_args()
    raw = json.loads(max(options.work.glob("planet-*/places.json")).read_text())
    build_world(raw, Countries().at, TimezoneFinder().timezone_at, datetime.date.today(), options.out, options.report,
                accept=os.environ.get("ACCEPT") == "true")
    print("\n".join(options.report.read_text().splitlines()[:30]))
