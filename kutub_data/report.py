"""Writes a readable summary: what was found and how complete it is."""
from collections import Counter

from .tags import CHECK

FIELDS = ["name", "address", "hours", "phone", "website", "wheelchair", "wifi", "operator", "floor",
          "updated", "confirmed", "timezone"]


def percent(part, whole):
    return f"{part} ({100 * part / whole:.0f}%)" if whole else "0"


def write_report(folder, country, raw, check, places, removed, rejected):
    libraries = [p for p in places if p["type"] == "library"]
    bookstores = [p for p in places if p["type"] == "bookstore"]
    out = [f"# {country}: {len(places)} places", "",
           f"OpenStreetMap data of {raw['osm3s']['timestamp_osm_base']}. © OpenStreetMap contributors, ODbL.", "",
           "| Step | Count |", "|---|---|",
           f"| Downloaded | {len(raw['elements'])} |",
           *[f"| Left out: {reason} | {n} |" for reason, n in rejected.items()],
           f"| Duplicates removed | {len(removed)} |",
           f"| **Libraries** | {len(libraries)} |", f"| **Bookstores** | {len(bookstores)} |", "",
           "## Details available", "", "| Field | Libraries | Bookstores |", "|---|---|---|"]
    for field in FIELDS:
        out.append(f"| {field} | {percent(sum(field in p for p in libraries), len(libraries))} "
                   f"| {percent(sum(field in p for p in bookstores), len(bookstores))} |")
    out += ["", "## Subtypes (only where a tag says so)", "", "| Type | Subtype | Count |", "|---|---|---|"]
    subtypes = Counter((p["type"], s) for p in places for s in p.get("subtypes", ["not stated"]))
    out += [f"| {t} | {s} | {n} |" for (t, s), n in sorted(subtypes.items())]
    out += ["", "## Tag check (before cleaning)", "", "| Tag | Count |", "|---|---|"]
    counts = [e["tags"]["total"] for e in check["elements"] if e["type"] == "count"]
    out += [f"| {label} | {n} |" for label, n in zip(CHECK, counts, strict=True)]
    out += ["", "## Duplicates removed", ""]
    out += [f"- {a.get('name', 'unnamed')} ({a['id']}) = {b.get('name', 'unnamed')} ({b['id']})" for a, b in removed]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{country}.md").write_text("\n".join(out) + "\n")
