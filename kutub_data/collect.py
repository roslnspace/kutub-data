"""Downloads places from OpenStreetMap (Overpass), one country at a time, slowly.

    python -m kutub_data.collect MY SG

Finished countries are kept in work/, so running it again carries on where it stopped.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .tags import CHECK, COLLECT

ENDPOINT = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
USER_AGENT = os.environ.get("COLLECTOR_USER_AGENT", "kutub-data/1.0 (+https://github.com/roslnspace/kutub-data)")
PAUSE_SECONDS = 15
RETRY_CODES = {406, 429, 500, 502, 503, 504}
MAX_TRIES = 6


def area(country):
    return f'area["ISO3166-1"="{country}"]["boundary"="administrative"]->.a;'


def places_query(country):
    parts = "".join(f"nwr{f}(area.a);" for f in COLLECT)
    return f"[out:json][timeout:300];{area(country)}({parts});out center meta;"


def check_query(country):
    parts = "".join(f"nwr{f}(area.a);out count;" for f in CHECK.values())
    return f"[out:json][timeout:300];{area(country)}{parts}"


def fetch(query, opener=urllib.request.urlopen, sleep=time.sleep):
    """Asks once, then waits longer and longer before each retry."""
    request = urllib.request.Request(
        ENDPOINT, urllib.parse.urlencode({"data": query}).encode(), {"User-Agent": USER_AGENT})
    for attempt in range(1, MAX_TRIES + 1):
        wait = min(30 * 2 ** (attempt - 1), 600)
        try:
            with opener(request, timeout=330) as response:
                data = json.load(response)
            # Overpass can answer "200 OK" with only part of the data and an error in "remark".
            if "error" not in data.get("remark", "").lower():
                return data
            problem = data["remark"]
        except urllib.error.HTTPError as error:
            if error.code not in RETRY_CODES:
                raise
            problem = f"HTTP {error.code}"
            retry_after = error.headers.get("Retry-After", "") if error.headers else ""
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
        except (OSError, json.JSONDecodeError) as error:
            problem = repr(error)
        print(f"  try {attempt}/{MAX_TRIES}: {problem}", file=sys.stderr, flush=True)
        if attempt < MAX_TRIES:
            sleep(wait)
    raise RuntimeError("OpenStreetMap server did not answer properly. Run again later to continue.")


def save(path, data):
    """Writes to a temporary name first, so a stopped run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(data, ensure_ascii=False))
    temporary.replace(path)


def collect(countries, work, max_age_days, fetcher=fetch, sleep=time.sleep):
    jobs = []
    for country in countries:
        jobs += [(work / f"{country}.json", places_query(country)), (work / f"{country}.check.json", check_query(country))]
    asked = False
    for path, query in jobs:
        if path.exists() and time.time() - path.stat().st_mtime < max_age_days * 86400:
            print(f"{path.name}: already done")
            continue
        if asked:
            sleep(PAUSE_SECONDS)
        asked = True
        data = fetcher(query)
        save(path, data)
        print(f"{path.name}: {len(data['elements'])} entries", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("countries", nargs="+", type=str.upper, metavar="COUNTRY")
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--max-age-days", type=float, default=20)
    options = parser.parse_args()
    collect(options.countries, options.work, options.max_age_days)
