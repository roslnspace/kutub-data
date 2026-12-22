"""Which OpenStreetMap tags count as a place, and what they tell us about it.

Rule: a subtype is set only when a tag says so, or when a library's own name states it in exact words
(see LIBRARY_NAMES). "Hidden", "small" and "stall" are never taken from a name.
"""
import re

# Overpass filters. A shop can sell several things, e.g. shop=books;stationery.
COLLECT = [
    '["amenity"~"^(library|public_bookcase|mobile_library)$"]',
    '["shop"~"(^|;) *(books|comics) *(;|$)"]',
    '["shop"="second_hand"]["second_hand"~"(^|;) *books *(;|$)"]',
]

# Counted only, to see whether COLLECT misses anything worth adding.
CHECK = {
    "amenity=library": '["amenity"="library"]',
    "amenity=public_bookcase": '["amenity"="public_bookcase"]',
    "amenity=mobile_library": '["amenity"="mobile_library"]',
    "shop=books": '["shop"="books"]',
    "shop=books with other goods": '["shop"~"(^books *;|; *books)"]',
    "shop=comics": '["shop"="comics"]',
    "shop=second_hand + second_hand=books": '["shop"="second_hand"]["second_hand"~"books"]',
    "shop=books + second_hand=yes/only": '["shop"="books"]["second_hand"~"^(yes|only)$"]',
    "shop=books + books=*": '["shop"="books"]["books"]',
    "shop=books + street_vendor=yes": '["shop"="books"]["street_vendor"="yes"]',
    "library=*": '["library"]',
    "NOT COLLECTED shop=stationery, name has book/buku": '["shop"="stationery"]["name"~"book|buku",i]',
    "NOT COLLECTED shop=newsagent": '["shop"="newsagent"]',
    "NOT COLLECTED amenity=marketplace, name has book/buku": '["amenity"="marketplace"]["name"~"book|buku",i]',
    "NOT COLLECTED any other shop, name has bookstore/kedai buku":
        '["shop"]["shop"!~"books|stationery|comics"]["name"~"book ?(shop|store)|kedai buku",i]',
}

LIBRARY_SUBTYPES = {
    "public": "public", "municipal": "public", "university": "university", "academic": "university",
    "college": "university", "national": "national", "community": "community", "village": "village",
    "independent": "independent", "private": "private",
}

# Used only when no tag gives the subtype.
LIBRARY_NAMES = [(re.compile(rf"\b({words})\b", re.I), subtype) for words, subtype in [
    ("perpustakaan awam|public library", "public"),
    ("perpustakaan negara|national library", "national"),
    ("perpustakaan universiti|university library", "university"),
    ("perpustakaan komuniti|community library", "community"),
    ("perpustakaan desa|village library", "village"),
]]


def _values(tags, key):
    return {v.strip().lower() for v in tags.get(key, "").split(";") if v.strip()}


def classify(tags):
    """Returns (type, set of subtypes), or None if this is not one of our places."""
    amenity, shop = tags.get("amenity"), _values(tags, "shop")
    if amenity == "public_bookcase":
        return "library", {"book_sharing_box"}
    if amenity == "mobile_library":
        return "library", {"mobile"}
    if amenity == "library":
        found = _values(tags, "library") | _values(tags, "library:type")
        subtypes = {LIBRARY_SUBTYPES[v] for v in found if v in LIBRARY_SUBTYPES}
        names = [tags[k] for k in ("name", "name:en", "name:ms") if k in tags]
        return "library", subtypes or {s for words, s in LIBRARY_NAMES if any(words.search(n) for n in names)}

    second_hand, books = _values(tags, "second_hand"), _values(tags, "books")
    if not (shop & {"books", "comics"} or ("second_hand" in shop and "books" in second_hand)):
        return None
    subtypes = set()
    if "second_hand" in shop or second_hand & {"yes", "only"}:
        subtypes.add("second_hand")
    if second_hand & {"no", "yes"}:  # "yes" means new and second-hand books are both sold.
        subtypes.add("new")
    if books & {"antiquarian", "rare"}:
        subtypes.add("rare")
    if "comics" in shop or books & {"comic", "comics", "manga"}:
        subtypes.add("comics")
    if tags.get("street_vendor") == "yes" or tags.get("building") == "kiosk":
        subtypes.add("stall")
    return "bookstore", subtypes


STAFF_ONLY = re.compile(r"\b(kakitangan sahaja|staff only)\b", re.I)


def rejection(tags):
    """Why a place must not be listed, or None if it is fine."""
    if tags.get("access") in {"private", "no"}:
        return "not open to visitors"
    if any(STAFF_ONLY.search(v) for k, v in tags.items() if k == "name" or k.startswith("name:")):
        return "not open to visitors"
    if any(tags.get(k) == "yes" for k in ("disused", "abandoned", "demolished", "closed")):
        return "closed"
    if tags.get("opening_hours", "").strip().lower() in {"off", "closed"}:
        return "closed"
    return None
