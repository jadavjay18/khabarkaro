"""Collect news from RSS feeds and group the same story across sources.

A story covered by more sources is treated as more "trending" — and having
several sources also lets the writer cross-check facts.
"""
import calendar
import html
import re
import time
from datetime import datetime, timezone

import feedparser
import requests

UA = "Mozilla/5.0 (compatible; KhabarKaroBot/1.0; +https://jadavjay18.github.io/khabarkaro/about/)"
STOP = set("""a an the and or of to in on for at by with from as is are was were be been it its this that
these those after before over under into about amid new says said will can may could would should has have had
not no vs v up out more most than india indian""".split())


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def tokens(title):
    words = re.findall(r"[a-z0-9]+", title.lower())
    return {w for w in words if w not in STOP and len(w) > 2}


def fetch_feed(feed, max_age_hours, log):
    try:
        r = requests.get(feed["url"], headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
    except Exception as e:
        log(f"feed FAIL {feed['source']} ({feed['category']}): {e}")
        return []
    parsed = feedparser.parse(r.content)
    now = time.time()
    items = []
    for e in parsed.entries[:40]:
        t = e.get("published_parsed") or e.get("updated_parsed")
        ts = calendar.timegm(t) if t else now  # feedparser gives UTC struct_time
        if now - ts > max_age_hours * 3600:
            continue
        title = clean(e.get("title"))
        link = e.get("link", "")
        source = feed["source"]
        if feed.get("aggregator"):  # Google News: each item names its real publisher
            pub = clean((e.get("source") or {}).get("title", ""))
            if pub:
                source = pub
                if title.endswith(" - " + pub):
                    title = title[: -len(pub) - 3].strip()
        if not title or not link.startswith("http"):
            continue
        items.append({
            "source": source,
            "cat_hint": feed["category"],
            "title": title,
            "link": link,
            "summary": clean(e.get("summary") or e.get("description"))[:1200],
            "ts": ts,
            "tok": tokens(title),
        })
    log(f"feed ok   {feed['source']} ({feed['category']}): {len(items)} recent items")
    return items


AUCTION = re.compile(r"\b(auction|auctions|auctioned|e-auction|nilami|neelami|bid|bids|bidding|bidder|bidders|sold for|base price|rtm)\b", re.I)


def is_auction(cluster):
    """Jay wants auction / nilami news (IPL auction, bank & govt e-auctions, art, cars, spectrum...)."""
    return any(AUCTION.search(i["title"]) for i in cluster["items"])


def similar(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / min(len(a), len(b)) if min(len(a), len(b)) >= 3 else 0.0


def cluster(items, threshold=0.5):
    clusters = []
    for it in sorted(items, key=lambda x: -x["ts"]):
        best, best_score = None, 0.0
        for c in clusters:
            s = similar(it["tok"], c["tok"])
            if s > best_score:
                best, best_score = c, s
        if best and best_score >= threshold:
            best["items"].append(it)
            best["tok"] |= it["tok"]
        else:
            clusters.append({"items": [it], "tok": set(it["tok"])})
    for c in clusters:
        c["sources"] = sorted({i["source"] for i in c["items"]})
        c["newest"] = max(i["ts"] for i in c["items"])
        hints = [i["cat_hint"] for i in c["items"]]
        c["cat_hint"] = max(set(hints), key=hints.count)
        c["key"] = " ".join(sorted(c["items"][0]["tok"]))
    # more sources first, then newest
    clusters.sort(key=lambda c: (len(c["sources"]), c["newest"]), reverse=True)
    return clusters


def collect(feeds, max_age_hours, log):
    items = []
    for f in feeds:
        items += fetch_feed(f, max_age_hours, log)
    log(f"collected {len(items)} items from {len(feeds)} feeds")
    return cluster(items)


EMBEDS = {}  # article url -> social posts that article embedded
_X_POST = re.compile(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d{8,20})")
_IG_POST = re.compile(r"https?://(?:www\.)?instagram\.com/(?:[A-Za-z0-9_.]+/)?(p|reel)/([A-Za-z0-9_-]{5,20})")


def find_embeds(page_html):
    """Instagram / X posts that a news article embedded (usually the player's,
    team's or star's own post). We show them as official embeds: the picture
    stays on Instagram/X with its owner's name, so no copyright is copied."""
    out, seen = [], set()
    for m in _X_POST.finditer(page_html or ""):
        user, pid = m.group(1), m.group(2)
        if user.lower() in ("intent", "share", "i", "home") or pid in seen:
            continue
        seen.add(pid)
        out.append({"type": "x", "url": f"https://twitter.com/{user}/status/{pid}", "user": user})
    for m in _IG_POST.finditer(page_html or ""):
        kind, code = m.group(1), m.group(2)
        if code in seen:
            continue
        seen.add(code)
        out.append({"type": "instagram", "url": f"https://www.instagram.com/{kind}/{code}/"})
    return out[:4]


def fetch_article_text(url, log, max_chars=6000):
    """Best-effort full-text fetch. Returns '' when blocked or unreadable."""
    try:
        import trafilatura
        r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
        if r.status_code != 200:
            return ""
        EMBEDS[url] = find_embeds(r.text)
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False) or ""
        return text[:max_chars]
    except Exception as e:
        log(f"article fetch failed {url}: {e}")
        return ""


def now_iso():
    return datetime.now(timezone.utc).isoformat()
