"""Makes the small offline city and state lists that are built into the app (GeoNames, CC BY 4.0).

    python -m kutub_data.cities cities5000.zip admin1CodesASCII.txt cities.tsv.gz states.tsv.gz

Cities: name, country, latitude, longitude, population, other names separated by "|".
States: name, country, latitude and longitude of the biggest city, then south, west, north, east.
"""
import gzip
import sys
import zipfile

ALTERNATES_FROM_POPULATION = 100_000
LEFT_OUT = {"PPLX", "PPLH", "PPLQ", "PPLW"}  # Parts of a city, and places that no longer exist.


def convert(lines):
    rows = []
    for line in lines:
        f = line.rstrip("\n").split("\t")
        name, ascii_name, alternates, code, country, population = f[1], f[2], f[3], f[7], f[8], int(f[14] or 0)
        if code in LEFT_OUT or not country:
            continue
        others = [ascii_name] if ascii_name and ascii_name != name else []
        if population >= ALTERNATES_FROM_POPULATION:
            others += [a for a in alternates.split(",") if a and len(a) > 1]
        others = [o for o in dict.fromkeys(others) if o != name and "|" not in o]
        rows.append((population, "\t".join([name, country, f"{float(f[4]):.4f}", f"{float(f[5]):.4f}",
                                             str(population), "|".join(others)])))
    rows.sort(key=lambda r: (-r[0], r[1]))  # Biggest first, so the app can stop at the first matches.
    return "".join(row + "\n" for _, row in rows)


STATE_MARGIN = 0.1  # About 11 km around the outermost cities.


def states(lines, admin_lines):
    """GeoNames has no state borders, so a state is the box around its cities."""
    names = {f[0]: f[1] for f in (line.rstrip("\n").split("\t") for line in admin_lines)}
    cities = {}
    for line in lines:
        f = line.rstrip("\n").split("\t")
        cities.setdefault(f"{f[8]}.{f[10]}", []).append((int(f[14] or 0), float(f[4]), float(f[5])))
    rows = []
    for code, found in cities.items():
        if code not in names:
            continue
        _, lat, lon = max(found)
        lats, lons = [c[1] for c in found], [c[2] for c in found]
        if max(lons) - min(lons) > 180:  # The state crosses the 180 degree line in the Pacific.
            lons = [x + 360 if x < 0 else x for x in lons]
        west, east = min(lons) - STATE_MARGIN, max(lons) + STATE_MARGIN
        box = [max(min(lats) - STATE_MARGIN, -90), (west + 180) % 360 - 180,
               min(max(lats) + STATE_MARGIN, 90), (east + 180) % 360 - 180]
        rows.append((-sum(c[0] for c in found), "\t".join(
            [names[code], code[:2], f"{lat:.4f}", f"{lon:.4f}", *(f"{x:.4f}" for x in box)])))
    return "".join(row + "\n" for _, row in sorted(rows))


if __name__ == "__main__":
    with zipfile.ZipFile(sys.argv[1]) as archive:
        member = next(n for n in archive.namelist() if n.endswith(".txt"))
        city_lines = archive.read(member).decode().splitlines()
    with open(sys.argv[2], encoding="utf-8") as admin:
        results = {sys.argv[3]: convert(city_lines), sys.argv[4]: states(city_lines, admin)}
    for path, result in results.items():
        with open(path, "wb") as out:
            out.write(gzip.compress(result.encode(), 9, mtime=0))
