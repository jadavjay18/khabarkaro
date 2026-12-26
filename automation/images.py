"""Free stock photos for posts.

Provider order: Unsplash (UNSPLASH_ACCESS_KEY), Pexels (PEXELS_API_KEY), then
Openverse (free CC-licensed photos; no key needed, optional OPENVERSE_CLIENT_ID/
OPENVERSE_CLIENT_SECRET for a higher limit). A photo already used on any post
is never picked again.
Both are free for commercial use. We show a credit on every photo, and for
Unsplash we follow their API guidelines: hotlink the image URL they return,
credit the photographer + Unsplash with UTM links, and ping the download
endpoint when a photo is used.

Posts about a named person also try Wikimedia Commons first (only CC BY,
CC BY-SA, CC0 or public-domain photos, credited with photographer and licence).
"""
import html
import base64
import json
import os
from pathlib import Path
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


POSTS_DIR = Path(__file__).resolve().parent.parent / "content" / "posts"
_USED = None


def _photo_key(url):
    """Same photo = same file, whatever size/format params are on the URL."""
    return (url or "").split("?")[0].rstrip("/")


def used_photos():
    """Every photo already shown on the site (hero + section images), so no
    two posts get the same picture."""
    global _USED
    if _USED is None:
        _USED = set()
        for f in POSTS_DIR.glob("*.json"):
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for u in [p.get("image")] + [sec.get("image") for sec in p.get("sections", [])]:
                if u:
                    _USED.add(_photo_key(u))
    return _USED


def _fresh(url):
    return bool(url) and _photo_key(url) not in used_photos()


def _take(photo):
    if photo:
        used_photos().add(_photo_key(photo["image"]))
    return photo


def _unsplash(query, key, log):
    try:
        r = requests.get("https://api.unsplash.com/search/photos",
                         headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
                         params={"query": query, "orientation": "landscape", "per_page": 20,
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
        raw = (p.get("urls") or {}).get("raw")
        # 960px, auto WebP/AVIF, q70: ~3x lighter than the 1080px JPEG "regular" size
        url = f"{raw}&w=960&q=70&auto=format&fit=crop" if raw else (p.get("urls") or {}).get("regular")
        if not _fresh(url):
            continue
        about = " ".join(filter(None, [p.get("alt_description"), p.get("description")]))
        tags = " ".join(t.get("title", "") for t in (p.get("tags") or []))
        if not _shows_subject(query, about, tags):
            continue
        user = p.get("user") or {}
        profile = (user.get("links") or {}).get("html", "https://unsplash.com")
        ph = {
            "image": url,
            "image_alt": (p.get("alt_description") or query)[:150],
            "image_credit": {"name": user.get("name", "Unsplash"), "url": f"{profile}?{UTM}",
                             "site": "Unsplash", "site_url": f"https://unsplash.com/?{UTM}"},
        }
        if not _vision_ok(ph, log, about, f"{raw}&w=480&q=60&fm=jpg" if raw else None):
            continue
        try:  # required by Unsplash guidelines when a photo is used
            dl = (p.get("links") or {}).get("download_location")
            if dl:
                requests.get(dl, headers={"Authorization": f"Client-ID {key}"}, timeout=10)
        except Exception:
            pass
        log(f"  image: Unsplash photo for '{query}' by {user.get('name')}")
        return ph
    log(f"  image: no matching Unsplash photo for '{query}'")
    return None


def _pexels(query, key, log):
    try:
        r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                         params={"query": query, "orientation": "landscape", "per_page": 20, "size": "medium"},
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
        ph = {"image": url, "image_alt": (p.get("alt") or query)[:150]}
        if _fresh(url) and _shows_subject(query, p.get("alt") or "") and _vision_ok(ph, log, p.get("alt") or "", src.get("medium")):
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


def out_of_photos():
    """True only when every source is used up for this run (Unsplash hourly
    limit hit AND Openverse throttled) — then backfills stop and retry later."""
    return RATE_LIMITED and _OV_OFF


def has_provider():
    return True  # Openverse needs no key; Unsplash/Pexels keys add more choice


# --- Wikimedia Commons: real photos of named people, only freely licensed ---
_NAME_SKIP = {"aaj", "kal", "ka", "ki", "ke", "ko", "ne", "par", "mein", "se", "aur", "ya", "hai", "hain", "kya",
              "kaise", "kyun", "big", "new", "top", "best", "how", "why", "what", "the", "and", "for", "india",
              "indian", "news", "live", "update", "updates", "sales", "price", "prices", "guide", "explained",
              "nov", "dec", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "bada",
              "badi", "pehli", "pehla", "naya", "nayi", "bharat", "desh", "sarkar", "khabar", "video", "photo"}
_LICENSE_OK = re.compile(r"^(cc[ -]by(?![ -]n[cd])|cc0|godl|gfdl|public domain|pd\b)", re.I)


def person_names(title):
    """Likely names of people/organisations in a headline: 2-3 capitalised words in a row."""
    out = []
    for m in re.finditer(r"\b([A-Z][a-z]{3,}(?:\s+[A-Z][a-z]{3,}){1,2})\b", title or ""):
        words = m.group(1).split()
        if any(w.lower() in _NAME_SKIP for w in words):
            continue
        out.append(m.group(1))
    return out[:2]


def _commons(name, log, topic=False):
    photo = _commons_search(name, log, topic)
    if photo is None:
        log(f"  image: no free Commons photo for '{name}'")
    return photo


def _commons_search(name, log, topic=False):
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "generator": "search", "gsrsearch": f'"{name}" filetype:bitmap', "gsrnamespace": 6,
            "gsrlimit": 25, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 960,
            "iiextmetadatafilter": "LicenseShortName|Artist|DateTimeOriginal",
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
        if not _LICENSE_OK.search(lic) or (info.get("width") or 0) < 800 or not _fresh(info.get("thumburl")):
            continue
        year = re.search(r"(20\d\d|19\d\d)", (meta.get("DateTimeOriginal") or {}).get("value", ""))
        if not topic and year and int(year.group(1)) < 2012:  # old photos are fine for places, not for people
            continue
        artist = re.sub(r"<[^>]+>", "", html.unescape((meta.get("Artist") or {}).get("value", ""))).strip()[:60] or "Wikimedia Commons"
        ph = {
            "image": info["thumburl"],
            "image_alt": name,
            "image_credit": {"name": artist, "url": info.get("descriptionurl") or "https://commons.wikimedia.org",
                             "site": f"Wikimedia Commons, {lic}", "site_url": "https://commons.wikimedia.org"},
        }
        if not _vision_ok(ph, log, pg.get("title", "")):
            continue
        log(f"  image: Wikimedia Commons photo of '{name}' ({lic}) by {artist}")
        return ph
    return None


_OV_LICENSES = "by,by-sa,cc0,pdm"  # commercial use allowed, changes allowed
_OV_NAMES = {"by": "CC BY", "by-sa": "CC BY-SA", "cc0": "CC0", "pdm": "Public Domain"}
_OV_BAD = re.compile(r"caricature|cartoon|illustration|drawing|meme|parody|wallpaper|goodfon|donkeyhotey|wrong answers", re.I)
_OV_OFF = False  # set when Openverse throttles us, so one run does not keep asking


_OV_TOKEN = None


def _openverse_token(log):
    """Optional free Openverse app key (OPENVERSE_CLIENT_ID / _SECRET secrets)
    gives a much higher request limit than anonymous use."""
    global _OV_TOKEN
    if _OV_TOKEN is not None:
        return _OV_TOKEN
    _OV_TOKEN = ""
    cid, sec = os.environ.get("OPENVERSE_CLIENT_ID", "").strip(), os.environ.get("OPENVERSE_CLIENT_SECRET", "").strip()
    if cid and sec:
        try:
            r = requests.post("https://api.openverse.org/v1/auth_tokens/token/", data={
                "grant_type": "client_credentials", "client_id": cid, "client_secret": sec}, timeout=20)
            _OV_TOKEN = r.json().get("access_token", "") if r.status_code == 200 else ""
        except Exception as e:
            log(f"  image: Openverse token error {e}")
    return _OV_TOKEN


def _openverse(query, log, need_all=None):
    """Openverse (openverse.org) searches ~800M freely licensed images. Good for
    real event/place photos (auctions, stadiums, cities) that stock sites lack.
    need_all: words that must all appear in the photo title (for people)."""
    global _OV_OFF
    if _OV_OFF:
        return None
    headers = {"User-Agent": "KhabarKaro/1.0 (support@superdealsind.com)"}
    tok = _openverse_token(log)
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    try:
        r = requests.get("https://api.openverse.org/v1/images/", headers=headers, params={
            "q": query, "license": _OV_LICENSES, "page_size": 20, "mature": "false",
            "extension": "jpg", "aspect_ratio": "wide"}, timeout=20)
        if r.status_code == 429:
            log("  image: Openverse busy (429) — skipping it this run")
            _OV_OFF = True
            return None
        if r.status_code != 200:
            log(f"  image: Openverse HTTP {r.status_code}")
            return None
        results = r.json().get("results", [])
    except Exception as e:
        log(f"  image: Openverse error {e}")
        return None
    for p in results:
        url = p.get("url")
        if not _fresh(url) or (p.get("width") or 0) < 800:
            continue
        title = p.get("title") or ""
        tags = " ".join(t.get("name", "") for t in (p.get("tags") or []))
        who_where = " ".join([title, p.get("creator") or "", p.get("foreign_landing_url") or "", p.get("url") or ""])
        if _OV_BAD.search(who_where):  # cartoons, caricatures, wallpaper re-uploads: wrong look or doubtful licence
            continue
        if need_all:
            if not all(w.lower() in title.lower() for w in need_all):
                continue
        elif not _shows_subject(query, title, tags):
            continue
        lic = _OV_NAMES.get(p.get("license"), (p.get("license") or "").upper())
        if p.get("license_version") and lic.startswith("CC BY"):
            lic = f"{lic} {p['license_version']}"
        who = (p.get("creator") or p.get("source") or "Openverse")[:60]
        ph = {
            "image": url,
            "image_alt": (title or query)[:150],
            "image_credit": {"name": who, "url": p.get("foreign_landing_url") or p.get("creator_url") or "https://openverse.org",
                             "site": f"{(p.get('source') or 'Openverse').title()}, {lic}",
                             "site_url": p.get("foreign_landing_url") or "https://openverse.org"},
        }
        if not _vision_ok(ph, log, title, p.get("thumbnail")):
            continue
        log(f"  image: Openverse photo for '{query}' ({lic}) by {who}")
        return ph
    return None


CATEGORY_QUERY = {"india": "india city street", "world": "world globe map", "tech": "technology gadgets",
                  "business": "business finance office", "sports": "sports stadium", "entertainment": "cinema theater",
                  "auto": "car road", "viral": "smartphone social media", "guides": "online shopping"}


# ---------------------------------------------------------------------------
# AI photo check: before a photo is used, Gemini looks at it together with the
# headline and says whether it truly shows what the story is about. A wrong
# photo is worse than no photo, so a "no" means the next candidate is tried.
_VISION_CTX = None          # headline/section the photo must illustrate
_VISION_USED = 0            # calls this run
_VISION_LEFT_THIS_PHOTO = 0  # candidates we may still check for the current find_photo
_VISION_DOWN = set()        # models out of quota this run
_VISION_ACTIVE = False      # this find_photo relaxed the text rules because the AI check is on
_TRAGEDY = False
VISION_MAX_PER_RUN = 90
VISION_PER_PHOTO = 8


def _vision_models():
    try:
        cfg = json.loads((POSTS_DIR.parent.parent / "config.json").read_text(encoding="utf-8")).get("automation", {})
    except Exception:
        cfg = {}
    return cfg.get("vision_models") or ["gemini-flash-lite-latest", "gemini-flash-latest"]


def vision_available():
    return bool(os.environ.get("GEMINI_API_KEY", "").strip()) and _VISION_USED < VISION_MAX_PER_RUN \
        and len(_VISION_DOWN) < len(_vision_models())


def _ask_vision(image_url, context, log):
    """True / False from Gemini, or None when the check could not run."""
    global _VISION_USED
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key or _VISION_USED >= VISION_MAX_PER_RUN:
        return None
    try:
        r = requests.get(image_url, timeout=20, headers={"User-Agent": "KhabarKaro/1.0 (support@superdealsind.com)"})
        if r.status_code != 200 or len(r.content) > 6_000_000:
            return None
        mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
        if not mime.startswith("image/") or "svg" in mime:
            mime = "image/jpeg"
        data = base64.b64encode(r.content).decode()
    except Exception:
        return None
    prompt = (
        "You check photos for a news/guide website. Topic: \"" + context + "\".\n"
        "Is this photo an accurate, non-misleading picture for this topic? It must clearly show the main subject: "
        "the named person (the right person), the named place/building/organisation, or the exact kind of object "
        "(e.g. an Indian mixer grinder, not a coffee maker). Say false for: a different person or object type, an "
        "unrelated scene, a cartoon/caricature/meme, a text-only image, or anything that could mislead readers. "
        "A company/app/organisation logo, its office or its product IS fine when the story is mainly about that company/app/organisation (news sites do this). "
        "A photo of the city, country, building or institution where the story happens is fine as a last resort. "
        "A photo of the story's main place, organisation, product, vehicle or setting is fine when it clearly relates "
        "(e.g. a container port for a trade-deal story, the space station for an astronaut story, the company's "
        "scooter for an EV company story). A generic photo is fine only if it clearly shows the topic's main thing. "
        "A photo of the named person is fine even if other people are also in it. "
        "The building or institution where the event happens is fine (e.g. the US Capitol for a US Congress/House story, "
        "Parliament for a bill story), and so is a named player/team or their stadium for a sports story. "
        + (("THIS IS A SAD STORY (death, attack or disaster). Only a calm, respectful photo is OK: a normal portrait of "
            "the famous person (for an obituary) or a calm everyday photo of the place/building/city. Say false for any "
            "injured, dead or crying people, blood, fire, smoke, explosions, wreckage, weapons, damaged buildings or "
            "rescue scenes. ") if _TRAGEDY else "") +
        "The website is Indian: unless the topic names another country, institutions like the Supreme Court, "
        "Parliament, police or railways mean the INDIAN ones, so a foreign building (e.g. the US Supreme Court) is false. "
        'Reply JSON only: {"match": true or false, "shows": "what the photo shows, max 8 words"}'
    )
    body = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": mime, "data": data}}, {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    for model in _vision_models():
        if model in _VISION_DOWN:
            continue
        try:
            _VISION_USED += 1
            rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                               headers={"x-goog-api-key": key}, json=body, timeout=60)
            if rr.status_code in (429, 403, 404):
                _VISION_DOWN.add(model)
                continue
            if rr.status_code != 200:
                continue
            txt = rr.json()["candidates"][0]["content"]["parts"][0]["text"]
            ans = json.loads(txt)
            ok = bool(ans.get("match"))
            log(f"  vision: {'OK ' if ok else 'NO '} ({ans.get('shows', '')[:60]}) for '{context[:60]}'")
            return ok
        except Exception:
            continue
    return None


def _vision_ok(photo, log, about="", small_url=None):
    """Gate for every candidate. Without a context (or when the AI check is
    unavailable) the old text rules decide alone."""
    global _VISION_LEFT_THIS_PHOTO
    if not _VISION_CTX:
        return True
    if not vision_available():
        return not _VISION_ACTIVE  # check stopped mid-way: don't trust a loosely matched photo
    if _VISION_LEFT_THIS_PHOTO <= 0:
        return False
    _VISION_LEFT_THIS_PHOTO -= 1
    ans = _ask_vision(small_url or photo["image"], _VISION_CTX, log)
    if ans is None:  # the check could not run (image would not download, model timed out): never let it through
        log(f"  vision: could not check {(small_url or photo['image'])[:80]} — skipped")
        return False
    return ans


def small(url):
    """Lighter copy of a photo URL for the AI check."""
    if "images.unsplash.com" in url:
        return url.split("?")[0] + "?w=480&q=60&fm=jpg"
    if "upload.wikimedia.org" in url and "/thumb/" in url:
        return re.sub(r"/(\d+)px-", "/480px-", url)
    return url


def check_existing(image_url, context, log):
    """AI check of a photo already on a post: True/False, or None if no check ran."""
    if not vision_available():
        return None
    return _ask_vision(small(image_url), context, log)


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


def find_photo(query, log, title=None, sensitive=False, subject=None, context=None, tragedy=False):
    """Order: the story's named subject (Commons, then Openverse) -> person in the
    title -> Unsplash -> Pexels -> Openverse for the topic. Every candidate is
    checked by the AI photo check against `context` (the headline) when it is
    available. Never a photo already used on another post."""
    global _VISION_CTX, _VISION_LEFT_THIS_PHOTO, _RELAXED, _VISION_ACTIVE, _TRAGEDY
    _VISION_CTX = (context or title or "").strip() or None
    _TRAGEDY = bool(tragedy)
    if tragedy and not (_VISION_CTX and vision_available()):
        return None  # a sad story never gets a photo the AI check hasn't seen
    _VISION_LEFT_THIS_PHOTO = VISION_PER_PHOTO
    _VISION_ACTIVE = bool(_VISION_CTX and vision_available())
    if _VISION_ACTIVE:
        _RELAXED = True  # the AI check decides; text match only needs one key word
    try:
        return _find_photo(query, log, title, sensitive, subject)
    finally:
        _VISION_CTX = None
        _RELAXED = False
        _VISION_ACTIVE = False
        _TRAGEDY = False


# --- PIB: official Government of India press-release photos (free to reuse with credit) ---
PIB_RSS = "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"
_PIB_ITEMS = None
UA = "KhabarKaro/1.0 (https://khabarkaro.superdealsind.com; support@superdealsind.com)"
_PIB_ASKS = 0
_PIB_STOP = {"minister", "ministry", "prime", "india", "indian", "government", "shri", "union", "national",
             "with", "from", "that", "this", "today", "will", "over", "during", "inaugurates", "launches",
             "addresses", "says", "said", "meeting", "development", "scheme", "president", "first", "news",
             "karne", "liye", "kiya", "diya", "hain", "mein", "saath", "baat", "kaha", "bola", "naya", "nayi"}


def _pib_words(s):
    return {w.lower() for w in re.findall(r"[A-Za-z]{4,}", s or "")} - _PIB_STOP


def _pib_items(log):
    global _PIB_ITEMS
    if _PIB_ITEMS is None:
        _PIB_ITEMS = []
        try:
            r = requests.get(PIB_RSS, timeout=20, headers={"User-Agent": "Mozilla/5.0 (KhabarKaro bot)"})
            for m in re.finditer(r"<item>(.*?)</item>", r.text, re.S | re.I):
                t = re.search(r"<title>(.*?)</title>", m.group(1), re.S | re.I)
                l = re.search(r"<link>(.*?)</link>", m.group(1), re.S | re.I)
                if t and l:
                    clean = lambda x: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", x)).strip()
                    _PIB_ITEMS.append((clean(t.group(1)), clean(l.group(1))))
            log(f"  pib: {len(_PIB_ITEMS)} press releases in feed (HTTP {r.status_code}, {len(r.text)} bytes)")
        except Exception as e:
            log(f"  pib: feed error {e}")
    return _PIB_ITEMS


def _pib_match(title, subject, items, log):
    """Ask Gemini which PIB release (Hindi or English) is about the same event."""
    global _PIB_ASKS
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key or not items or _PIB_ASKS >= 8:
        return None
    _PIB_ASKS += 1
    lst = "\n".join(f"{i + 1}. {t}" for i, (t, _) in enumerate(items))
    prompt = ("News headline (Hinglish): \"" + title + "\"" + (f" (main subject: {subject})" if subject else "") +
              "\nGovernment of India press releases (may be in Hindi):\n" + lst +
              "\nWhich release is about the SAME event as the headline? Reply with only its number, or 0 if none is.")
    for model in _vision_models():
        try:
            rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                               headers={"x-goog-api-key": key}, timeout=40,
                               json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]})
            if rr.status_code != 200:
                continue
            txt = rr.json()["candidates"][0]["content"]["parts"][0]["text"]
            m = re.search(r"\d+", txt)
            n = int(m.group()) if m else 0
            if 1 <= n <= len(items):
                log(f"  pib: Gemini matched release {n}")
                return items[n - 1]
            return None
        except Exception as e:
            log(f"  pib: match error {e}")
    return None


def pib_photo(title, subject, log):
    """Photo from the matching PIB press release (same event), AI-checked."""
    items = _pib_items(log)
    hit = _pib_match(title, subject, items, log)
    if not hit:
        return None
    best = (0, hit[0], hit[1])
    _, rel_title, link = best
    try:
        r = requests.get(link, timeout=25, headers={"User-Agent": "Mozilla/5.0 (KhabarKaro bot)"})
        page = r.text
    except Exception as e:
        log(f"  pib: release error {e}")
        return None
    urls = re.findall(r"https?://static\.pib\.gov\.in/WriteReadData/userfiles/image/[^\"'\s>]+?\.(?:jpe?g|png)", page, re.I)
    urls += ["https://static.pib.gov.in" + u for u in
             re.findall(r"src=[\"'](/WriteReadData/userfiles/image/[^\"']+?\.(?:jpe?g|png))", page, re.I)]
    log(f"  pib: release '{rel_title[:70]}' has {len(urls)} photo(s)")
    for u in list(dict.fromkeys(urls))[:4]:
        if not _fresh(u):
            continue
        ph = {"image": u, "image_alt": rel_title[:150],
              "image_credit": {"name": "PIB, Government of India", "url": link,
                               "site": "pib.gov.in", "site_url": "https://pib.gov.in"}}
        if _vision_ok(ph, log, rel_title):
            log(f"  image: official PIB photo for '{rel_title[:70]}'")
            return ph
    return None


def _wiki_lead(name, log):
    """The main photo of the subject's English Wikipedia article — only when that file lives on
    Wikimedia Commons with a free licence (non-free posters/logos on Wikipedia itself are skipped)."""
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php", timeout=20, headers={"User-Agent": UA}, params={
            "action": "query", "titles": name, "redirects": 1, "prop": "pageimages", "piprop": "name", "format": "json"})
        pages = list((r.json().get("query") or {}).get("pages", {}).values())
        fname = pages[0].get("pageimage") if pages else None
        if not fname:
            return None
        r = requests.get("https://commons.wikimedia.org/w/api.php", timeout=20, headers={"User-Agent": UA}, params={
            "action": "query", "titles": "File:" + fname, "prop": "imageinfo", "format": "json",
            "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1200,
            "iiextmetadatafilter": "LicenseShortName|Artist"})
        pg = list((r.json().get("query") or {}).get("pages", {}).values())[0]
    except Exception as e:
        log(f"  image: Wikipedia error {e}")
        return None
    info = (pg.get("imageinfo") or [{}])[0]
    if not info or int(pg.get("pageid") or 0) <= 0 and "missing" in pg:
        return None  # file is not on Commons (usually a non-free Wikipedia upload)
    meta = info.get("extmetadata") or {}
    lic = (meta.get("LicenseShortName") or {}).get("value", "")
    if info.get("mime") not in ("image/jpeg", "image/png") or not _LICENSE_OK.search(lic) \
            or (info.get("width") or 0) < 400 or not _fresh(info.get("thumburl")):
        return None
    artist = re.sub(r"<[^>]+>", "", html.unescape((meta.get("Artist") or {}).get("value", ""))).strip()[:60] or "Wikimedia Commons"
    ph = {"image": info["thumburl"], "image_alt": name,
          "image_credit": {"name": artist, "url": info.get("descriptionurl") or "https://commons.wikimedia.org",
                           "site": f"Wikimedia Commons, {lic}", "site_url": "https://commons.wikimedia.org"}}
    if not _vision_ok(ph, log, name):
        return None
    log(f"  image: Wikipedia main photo of '{name}' ({lic}) by {artist}")
    return ph


# --- NASA Image Library: US-government photos (public domain), for space/science stories; no key needed ---
_SPACE = re.compile(r"\b(space|rocket|isro|nasa|moon|lunar|mars|satellite|astronaut|launch|galaxy|planet|comet|"
                    r"eclipse|asteroid|orbit|spacex|telescope|chandrayaan|gaganyaan|aditya|meteor|solar)\b", re.I)


def _nasa(q, log):
    if not _SPACE.search(q):
        return None
    try:
        r = requests.get("https://images-api.nasa.gov/search", params={"q": q, "media_type": "image"},
                         timeout=20, headers={"User-Agent": UA})
        items = r.json()["collection"]["items"][:8]
    except Exception as e:
        log(f"  image: NASA error {e}")
        return None
    for it in items:
        d = (it.get("data") or [{}])[0]
        href = ((it.get("links") or [{}])[0]).get("href", "")
        if not href or "logo" in (d.get("title", "") + " ".join(d.get("keywords") or [])).lower():
            continue
        url = href.replace("~thumb.", "~large.")
        if not _fresh(url):
            continue
        ph = {"image": url, "image_alt": d.get("title", q)[:150],
              "image_credit": {"name": d.get("photographer") or d.get("center") or "NASA",
                               "url": f"https://images.nasa.gov/details/{d.get('nasa_id', '')}",
                               "site": "NASA (public domain)", "site_url": "https://images.nasa.gov"}}
        if _vision_ok(ph, log, d.get("title", "")):
            log(f"  image: NASA photo for '{q}'")
            return ph
    return None


# --- Pixabay: free for commercial use, no attribution needed; images must be saved on our own server
#     (no hotlinking), so they go into content/posts/img and are served from /img/ ---
IMG_DIR = Path(__file__).resolve().parent.parent / "content" / "posts" / "img"


def _pixabay(q, key, log):
    try:
        r = requests.get("https://pixabay.com/api/", timeout=20, params={
            "key": key, "q": q[:100], "image_type": "photo", "safesearch": "true", "per_page": 10, "min_width": 1000})
        hits = r.json().get("hits", [])
    except Exception as e:
        log(f"  image: Pixabay error {e}")
        return None
    for h in hits:
        url = h.get("largeImageURL") or h.get("webformatURL")
        fname = f"pixabay-{h.get('id')}.jpg"
        if not url or not _fresh("/img/" + fname):
            continue
        ph = {"image": url, "image_alt": (h.get("tags") or q)[:150],
              "image_credit": {"name": h.get("user") or "Pixabay", "url": h.get("pageURL") or "https://pixabay.com",
                               "site": "Pixabay", "site_url": "https://pixabay.com"}}
        if not _vision_ok(ph, log, h.get("tags", "")):
            continue
        try:  # keep our own copy (Pixabay does not allow permanent hotlinking)
            from PIL import Image
            import io
            raw = requests.get(url, timeout=30).content
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            im.thumbnail((1280, 1280))
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            im.save(IMG_DIR / fname, "JPEG", quality=82)
        except Exception as e:
            log(f"  image: Pixabay save error {e}")
            continue
        ph["image"] = "/img/" + fname
        log(f"  image: Pixabay photo for '{q}' by {ph['image_credit']['name']}")
        return ph
    return None


def _find_photo(query, log, title=None, sensitive=False, subject=None):
    subjects = [x.strip() for x in (subject if isinstance(subject, list) else [subject or ""]) if x and x.strip()]
    subject = subjects[0] if subjects else ""
    if title and (subject or not sensitive):  # official government photo of the same event, when PIB has one
        photo = pib_photo(title, subject, log)
        if photo:
            return _take(photo)
    # the story's real subjects, most specific first (allowed for sensitive stories too; tragedies never call this)
    for sub in subjects[:-1] if len(subjects) > 1 else subjects:
        photo = _wiki_lead(sub, log) or _commons(sub, log, topic=True) or \
            (_openverse(sub, log, need_all=sub.split()) if len(sub.split()) > 1 else None)  # one word ('Meta') is too vague for Openverse
        if photo:
            return _take(photo)
    if title and not sensitive:  # people named in the headline (the AI check makes sure it is the right person)
        for name in person_names(title)[:2]:
            if subject and name.lower() == subject.lower():
                continue
            photo = _wiki_lead(name, log) or _commons(name, log) or _openverse(name, log, need_all=name.split())
            if photo:
                return _take(photo)
    query = (query or "").strip()
    unsplash = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    pexels = os.environ.get("PEXELS_API_KEY", "").strip()
    pixabay = os.environ.get("PIXABAY_API_KEY", "").strip()
    for q in (_queries(query) if query else []):
        photo = _nasa(q, log)
        if photo:
            return _take(photo)
        if unsplash and not RATE_LIMITED:
            photo = _unsplash(q, unsplash, log)
            if photo:
                return _take(photo)
        if pexels:
            photo = _pexels(q, pexels, log)
            if photo:
                return _take(photo)
        if pixabay:
            photo = _pixabay(q, pixabay, log)
            if photo:
                return _take(photo)
        photo = _openverse(q, log)
        if photo:
            return _take(photo)
        if len(q.split()) >= 2:  # Commons has real photos of everyday Indian things too (mixer grinder, auto rickshaw...)
            photo = _commons_search(q, log, topic=True)
            if photo:
                return _take(photo)
    if len(subjects) > 1:  # last resort, like news sites: the place/institution where it happened
        broad = subjects[-1]
        photo = _wiki_lead(broad, log) or _commons(broad, log, topic=True)
        if photo:
            return _take(photo)
    log("  image: no photo clearly matches — headline card will be used")
    return None
