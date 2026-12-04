"""Free stock photos for posts.

Provider order: Unsplash (UNSPLASH_ACCESS_KEY), then Pexels (PEXELS_API_KEY).
Both are free for commercial use. We show a credit on every photo, and for
Unsplash we follow their API guidelines: hotlink the image URL they return,
credit the photographer + Unsplash with UTM links, and ping the download
endpoint when a photo is used.
"""
import os
import re

import requests

UTM = "utm_source=khabarkaro&utm_medium=referral"

# --- relevance check -------------------------------------------------------
# Stock-photo search often returns loosely related pictures (a meat market for
# "motorcycle assembly line factory"). We read each result's description and
# only use a photo that shows the main subject of the query; otherwise the post
# gets its headline card instead of a misleading photo.
_STOP = {"a", "an", "the", "of", "and", "or", "with", "in", "on", "at", "for", "to", "by", "from",
         "generic", "concept", "background", "closeup", "close", "up", "modern", "photo", "image",
         "view", "interior", "exterior", "new", "indian", "india", "stock", "scene", "photography"}
_SYN = {
    "smartphone": {"phone", "iphone", "mobile", "smartphone"}, "phone": {"phone", "iphone", "smartphone", "mobile"},
    "microchip": {"chip", "microchip", "circuit", "semiconductor", "processor"},
    "semiconductor": {"chip", "microchip", "circuit", "semiconductor", "wafer"},
    "robot": {"robot", "robotic", "android", "humanoid"}, "humanoid": {"robot", "robotic", "humanoid"},
    "motorcycle": {"motorcycle", "motorbike", "bike", "scooter"}, "scooter": {"scooter", "motorcycle", "moped"},
    "car": {"car", "vehicle", "suv", "sedan", "automobile"}, "suv": {"suv", "car", "vehicle"},
    "film": {"film", "movie", "cinema"}, "movie": {"movie", "film", "cinema", "theater", "theatre"},
    "cinema": {"cinema", "movie", "film", "theater", "theatre"},
    "football": {"football", "soccer"}, "soccer": {"soccer", "football"},
    "pharmacy": {"pharmacy", "medicine", "drug", "pill", "chemist", "tablet"},
    "medicine": {"medicine", "pill", "tablet", "drug", "pharmacy", "capsule"},
    "train": {"train", "railway", "rail", "locomotive", "coach"}, "railway": {"railway", "train", "rail", "track"},
    "reader": {"reader", "kindle", "ereader", "tablet"}, "kindle": {"kindle", "reader", "ereader"},
    "theater": {"theater", "theatre", "cinema", "projection", "movie"},
    "rocket": {"rocket", "launch", "spacecraft"}, "spacecraft": {"spacecraft", "capsule", "rocket", "satellite"},
}


def _words(text):
    out = []
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if len(w) < 3 or w in _STOP:
            continue
        if w.endswith("ies"):
            w = w[:-3] + "y"
        elif w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


# words too common to prove a photo shows the right thing
_WEAK = {"building", "screen", "shelf", "seat", "road", "street", "crowd", "audience", "people", "person",
         "man", "woman", "event", "table", "line", "room", "office", "counter", "display", "device",
         "portrait", "light", "sky", "field", "ground", "city", "place", "work", "worker", "group"}

# landmarks of other countries that stock sites return for "parliament", "temple" etc.
_ELSEWHERE = {"london", "westminster", "british", "england", "washington", "capitol", "paris", "france",
              "america", "american", "usa", "rome", "italy", "germany", "berlin", "thailand", "bangkok",
              "japan", "china", "chinese", "hungary", "budapest", "canada", "australia"}


def _india_query(query):
    return bool(re.search(r"\bindian?\b", query or "", re.I))


def _shows_subject(query, description):
    """True when the photo description mentions a specific word of the query
    (not just 'building' or 'people'), allowing simple synonyms. For an India
    query, a photo described as being in another country is rejected."""
    desc = set(_words(description))
    if _india_query(query) and desc & _ELSEWHERE:
        return False
    for key in _words(query):
        if key in _WEAK:
            continue
        if desc & (_SYN.get(key, set()) | {key}):
            return True
    return False


def shows_subject(query, description):
    return _shows_subject(query, description)


def _queries(query):
    """The full query, then a shorter one made of its main subject words."""
    yield query
    short = " ".join([w for w in _words(query) if w not in _WEAK][:2])
    if short and _india_query(query):
        short = "india " + short
    if short and short != query.lower():
        yield short


def _unsplash(query, key, log):
    try:
        r = requests.get("https://api.unsplash.com/search/photos",
                         headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
                         params={"query": query, "orientation": "landscape", "per_page": 10,
                                 "content_filter": "high"},
                         timeout=20)
        if r.status_code != 200:
            log(f"  image: Unsplash HTTP {r.status_code} {r.text[:200]}")
            return None
        results = r.json().get("results", [])
    except Exception as e:
        log(f"  image: Unsplash error {e}")
        return None
    for p in results:
        url = (p.get("urls") or {}).get("regular")
        if not url:
            continue
        about = " ".join(filter(None, [p.get("alt_description"), p.get("description"),
                                       " ".join(t.get("title", "") for t in (p.get("tags") or []))]))
        if not _shows_subject(query, about):
            continue
        user = p.get("user") or {}
        try:  # required by Unsplash guidelines when a photo is used
            dl = (p.get("links") or {}).get("download_location")
            if dl:
                requests.get(dl, headers={"Authorization": f"Client-ID {key}"}, timeout=10)
        except Exception:
            pass
        profile = (user.get("links") or {}).get("html", "https://unsplash.com")
        log(f"  image: Unsplash photo for '{query}' by {user.get('name')}")
        return {
            "image": url,
            "image_alt": (p.get("alt_description") or query)[:150],
            "image_credit": {
                "name": user.get("name", "Unsplash"),
                "url": f"{profile}?{UTM}",
                "site": "Unsplash",
                "site_url": f"https://unsplash.com/?{UTM}",
            },
        }
    log(f"  image: no matching Unsplash photo for '{query}'")
    return None


def _pexels(query, key, log):
    try:
        r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                         params={"query": query, "orientation": "landscape", "per_page": 10, "size": "medium"},
                         timeout=20)
        if r.status_code != 200:
            log(f"  image: Pexels HTTP {r.status_code} {r.text[:200]}")
            return None
        photos = r.json().get("photos", [])
    except Exception as e:
        log(f"  image: Pexels error {e}")
        return None
    for p in photos:
        src = p.get("src", {})
        url = src.get("landscape") or src.get("large")
        if url and _shows_subject(query, p.get("alt") or ""):
            log(f"  image: Pexels photo for '{query}' by {p.get('photographer')}")
            return {
                "image": url,
                "image_alt": (p.get("alt") or query)[:150],
                "image_credit": {
                    "name": p.get("photographer", "Pexels"),
                    "url": p.get("url") or "https://www.pexels.com",
                    "site": "Pexels",
                    "site_url": "https://www.pexels.com",
                },
            }
    log(f"  image: no matching Pexels photo for '{query}'")
    return None


def has_provider():
    return bool(os.environ.get("UNSPLASH_ACCESS_KEY", "").strip() or os.environ.get("PEXELS_API_KEY", "").strip())


def find_photo(query, log):
    query = (query or "").strip()
    if not query:
        return None
    unsplash = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    pexels = os.environ.get("PEXELS_API_KEY", "").strip()
    if not unsplash and not pexels:
        log("  image: no photo API key set — headline card will be used")
        return None
    for q in _queries(query):
        if unsplash:
            photo = _unsplash(q, unsplash, log)
            if photo:
                return photo
        if pexels:
            photo = _pexels(q, pexels, log)
            if photo:
                return photo
    log("  image: no photo clearly matches — headline card will be used")
    return None
