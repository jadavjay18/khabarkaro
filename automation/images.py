"""Free stock photos for posts.

Provider order: Unsplash (UNSPLASH_ACCESS_KEY), then Pexels (PEXELS_API_KEY).
Both are free for commercial use. We show a credit on every photo, and for
Unsplash we follow their API guidelines: hotlink the image URL they return,
credit the photographer + Unsplash with UTM links, and ping the download
endpoint when a photo is used.

Posts about a named person also try Wikimedia Commons first (only CC BY,
CC BY-SA, CC0 or public-domain photos, credited with photographer and licence).
"""
import html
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

_RELAXED = False  # generic category fallback: one specific word is enough
RATE_LIMITED = False  # set when Unsplash says the hourly limit is used up


def _india_query(query):
    return bool(re.search(r"\bindian?\b", query or "", re.I))


def _shows_subject(query, description, tags=""):
    """True when the photo shows the main subject of the query.

    The photo's own description (alt text / caption) is what counts. Stock-site
    tags are loose ("red leather case" tagged "power bank"), so they are used
    only when the photo has no description at all. A query with two or more
    specific words needs two of them to match (a "power bank" photo must say
    both, not just "power"). For an India query, a photo described as being in
    another country is rejected. The generic category fallback (_RELAXED)
    needs just one specific word."""
    text = description if (description or "").strip() else tags
    desc = set(_words(text))
    if _india_query(query) and desc & _ELSEWHERE:
        return False
    keys = []
    for k in _words(query):
        if k not in _WEAK and k not in keys:
            keys.append(k)
    if not keys:
        return _RELAXED
    hits = sum(1 for k in keys if desc & (_SYN.get(k, set()) | {k}))
    need = 1 if _RELAXED else min(2, len(keys))
    return hits >= need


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
            if r.status_code in (403, 429) and "rate limit" in r.text.lower():
                global RATE_LIMITED
                RATE_LIMITED = True
            return None
        results = r.json().get("results", [])
    except Exception as e:
        log(f"  image: Unsplash error {e}")
        return None
    for p in results:
        url = (p.get("urls") or {}).get("regular")
        if not url:
            continue
        about = " ".join(filter(None, [p.get("alt_description"), p.get("description")]))
        tags = " ".join(t.get("title", "") for t in (p.get("tags") or []))
        if not _shows_subject(query, about, tags):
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


# --- Wikimedia Commons: real photos of named people, only freely licensed ---
_NAME_SKIP = {"aaj", "kal", "ka", "ki", "ke", "ko", "ne", "par", "mein", "se", "aur", "ya", "hai", "hain", "kya",
              "kaise", "kyun", "big", "new", "top", "best", "how", "why", "what", "the", "and", "for", "india",
              "indian", "news", "live", "update", "updates", "sales", "price", "prices", "guide", "explained",
              "nov", "dec", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "bada",
              "badi", "pehli", "pehla", "naya", "nayi", "bharat", "desh", "sarkar", "khabar", "video", "photo"}
_LICENSE_OK = re.compile(r"^(cc[ -]by(?![ -]n[cd])|cc0|public domain|pd\b)", re.I)


def person_names(title):
    """Likely names of people/organisations in a headline: 2-3 capitalised words in a row."""
    out = []
    for m in re.finditer(r"\b([A-Z][a-z]{3,}(?:\s+[A-Z][a-z]{3,}){1,2})\b", title or ""):
        words = m.group(1).split()
        if any(w.lower() in _NAME_SKIP for w in words):
            continue
        out.append(m.group(1))
    return out[:2]


def _commons(name, log):
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "generator": "search", "gsrsearch": f'"{name}"', "gsrnamespace": 6,
            "gsrlimit": 15, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1200,
            "format": "json"}, headers={"User-Agent": "KhabarKaro/1.0 (support@superdealsind.com)"}, timeout=20)
        pages = list((r.json().get("query") or {}).get("pages", {}).values())
    except Exception as e:
        log(f"  image: Commons error {e}")
        return None
    tokens = [t.lower() for t in name.split()]
    for pg in sorted(pages, key=lambda x: x.get("index", 99)):
        info = (pg.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        title = pg.get("title", "").lower()
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        if info.get("mime") != "image/jpeg" or not all(t in title for t in tokens):
            continue
        if not _LICENSE_OK.search(lic) or (info.get("width") or 0) < 800 or not info.get("thumburl"):
            continue
        year = re.search(r"(20\d\d|19\d\d)", (meta.get("DateTimeOriginal") or {}).get("value", ""))
        if year and int(year.group(1)) < 2012:
            continue
        artist = re.sub(r"<[^>]+>", "", html.unescape((meta.get("Artist") or {}).get("value", ""))).strip()[:60] or "Wikimedia Commons"
        log(f"  image: Wikimedia Commons photo of '{name}' ({lic}) by {artist}")
        return {
            "image": info["thumburl"],
            "image_alt": name,
            "image_credit": {"name": artist, "url": info.get("descriptionurl") or "https://commons.wikimedia.org",
                             "site": f"Wikimedia Commons, {lic}", "site_url": "https://commons.wikimedia.org"},
        }
    return None


CATEGORY_QUERY = {"india": "india city street", "world": "world globe map", "tech": "technology gadgets",
                  "business": "business finance office", "sports": "sports stadium", "entertainment": "cinema theater",
                  "auto": "car road", "viral": "smartphone social media", "guides": "online shopping"}


def category_photo(category, log):
    """Last resort so no safe post is left without a picture: a generic photo for its section."""
    global _RELAXED
    q = CATEGORY_QUERY.get(category)
    if not q:
        return None
    _RELAXED = True
    try:
        return find_photo(q, log)
    finally:
        _RELAXED = False


def find_photo(query, log, title=None, sensitive=False):
    if title and not sensitive:
        for name in person_names(title):
            photo = _commons(name, log)
            if photo:
                return photo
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
