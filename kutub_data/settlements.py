"""Leaves out Israeli-run places and places in Israeli settlements in Palestine and the Golan Heights.

The owner of Kutub has chosen this. A place is left out if its details are in Hebrew and not in Arabic, or if it has
no Arabic and the nearest town is a settlement. KEEP and LEAVE_OUT are for places that a person has checked.
Towns are from GeoNames (CC BY 4.0).
"""
import json
import math
import re
from pathlib import Path

COUNTRIES = {"PS", "SY"}
TOWNS = Path(__file__).with_name("towns.tsv")
FAR = 3  # Kilometres. A settlement further away says nothing about a place.
HEBREW, ARABIC = re.compile("[\u0590-\u05ff]"), re.compile("[\u0600-\u06ff]")

KEEP = {
    "node/1366454077",  # Educational Bookshop, Salah al-Din Street. Only its address is in Hebrew.
    "node/2396187859",  # Educational Bookshop, Books & Coffee.
    "node/3365422434",  # Al-Najah Library, Jabal al-Mukabbir.
}
LEAVE_OUT = {
    "node/5842437887",  # Israel Antiquities Authority Library.
    "node/1366448832",  # Jerusalem Central Library, run by the Israeli city council as far as we know.
    "way/704989732",  # No name, in Bruchin. A Palestinian ruin is slightly nearer.
}


class Settlements:
    def __init__(self, text=None):
        rows = [line.split("\t") for line in (text or TOWNS.read_text()).splitlines()]
        self.towns = [(float(lat), float(lon), kind == "settlement") for lat, lon, kind, _ in rows]

    def nearest_is_settlement(self, lat, lon):
        def distance(town):
            return math.hypot(town[0] - lat, (town[1] - lon) * math.cos(math.radians(lat))) * 111.2
        nearest = min(self.towns, key=distance)
        return nearest[2] and distance(nearest) <= FAR

    def leave_out(self, element, lat, lon):
        key = f"{element['type']}/{element['id']}"
        if key in KEEP or key in LEAVE_OUT:
            return key in LEAVE_OUT
        text = json.dumps(element.get("tags", {}), ensure_ascii=False)
        if ARABIC.search(text):
            return False
        return bool(HEBREW.search(text)) or self.nearest_is_settlement(lat, lon)
