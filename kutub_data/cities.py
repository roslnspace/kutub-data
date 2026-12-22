"""Makes the small offline city list that is built into the app (GeoNames, CC BY 4.0).

    python -m kutub_data.cities cities5000.zip cities.tsv.gz

Columns: name, country, latitude, longitude, population, other names separated by "|".
"""
import gzip
import io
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


if __name__ == "__main__":
    with zipfile.ZipFile(sys.argv[1]) as archive:
        member = next(n for n in archive.namelist() if n.endswith(".txt"))
        result = convert(io.TextIOWrapper(archive.open(member), "utf-8"))
    with open(sys.argv[2], "wb") as out:
        out.write(gzip.compress(result.encode(), 9, mtime=0))
