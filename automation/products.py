"""Affiliate product box for a post.

With Amazon Creators API credentials (secrets AMAZON_CLIENT_ID and
AMAZON_CLIENT_SECRET) each product keyword becomes a real product card:
title, image and tagged link (prices are intentionally not shown). Without them (or if the API
fails) it falls back to a tagged Amazon search link.
"""
import os
import re
import time
from urllib.parse import quote_plus

import requests

SEARCH_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
MARKETPLACE = "www.amazon.in"
# India sits in the EU region (credential version 3.2); NA endpoint kept as a fallback.
TOKEN_URLS = ["https://api.amazon.co.uk/auth/o2/token", "https://api.amazon.com/auth/o2/token"]
RESOURCES = ["images.primary.large", "itemInfo.title"]  # no prices shown on the site

_token = {"value": None, "exp": 0}


def _get_token(log):
    if _token["value"] and time.time() < _token["exp"] - 60:
        return _token["value"]
    cid = os.environ.get("AMAZON_CLIENT_ID", "").strip()
    secret = os.environ.get("AMAZON_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        return None
    for url in TOKEN_URLS:
        try:
            r = requests.post(url, json={"grant_type": "client_credentials", "client_id": cid,
                                         "client_secret": secret, "scope": "creatorsapi::default"}, timeout=20)
            if r.status_code == 200 and r.json().get("access_token"):
                d = r.json()
                _token.update(value=d["access_token"], exp=time.time() + int(d.get("expires_in", 3600)))
                return _token["value"]
            log(f"  amazon: token {url} -> HTTP {r.status_code} {r.text[:150]}")
        except Exception as e:
            log(f"  amazon: token {url} error {e}")
    return None


def _num(display):
    """'₹1,499.00' -> '1,499'"""
    m = re.search(r"[\d,]+(?:\.\d+)?", display or "")
    if not m:
        return None
    s = m.group(0)
    return s[:-3] if s.endswith(".00") else s


def _search(keyword, tag, token, log):
    body = {"keywords": keyword, "searchIndex": "All", "itemCount": 3, "marketplace": MARKETPLACE,
            "partnerTag": tag, "resources": RESOURCES}
    try:
        r = requests.post(SEARCH_URL, json=body, timeout=20, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE})
    except Exception as e:
        log(f"  amazon: search error {e}")
        return None
    if r.status_code != 200:
        log(f"  amazon: search '{keyword}' -> HTTP {r.status_code} {r.text[:200]}")
        return None
    items = (r.json().get("searchResult") or {}).get("items") or []
    for it in items:
        title = (((it.get("itemInfo") or {}).get("title") or {}).get("displayValue") or "").strip()
        url = it.get("detailPageURL")
        if not title or not url:
            continue
        img = (((it.get("images") or {}).get("primary") or {}).get("large") or {}).get("url")
        return {
            "name": clean_title(title),
            "store": "Amazon",
            "url": url,
            "image": img,
            "asin": it.get("asin"),
        }
    log(f"  amazon: no items for '{keyword}'")
    return None


def clean_title(title, limit=100):
    """Short, editorial product name: drop the spec tail after ' | ' and cut on a
    word boundary instead of mid-word."""
    t = " ".join(title.split())
    for sep in (" | ", " || "):
        head = t.split(sep)[0].strip()
        if len(head) >= 25:
            t = head
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,-–(/|")
    return cut + "…"


def search_link(kw, tag):
    return {"name": kw.title(), "store": "Amazon",
            "url": f"https://www.amazon.in/s?k={quote_plus(kw)}&tag={quote_plus(tag)}"}


def amazon_products(keywords, tag, log, limit=3):
    keywords = [k.strip() for k in (keywords or []) if k and k.strip() and len(k.strip()) <= 80][:limit]
    if not keywords:
        return []
    token = _get_token(log)
    out = []
    for kw in keywords:
        card = _search(kw, tag, token, log) if token else None
        if card:
            log(f"  amazon: card for '{kw}': {card['name'][:60]}")
        out.append(card or search_link(kw, tag))
    return out


def _guide_search(keyword, tag, token, resources, log):
    body = {"keywords": keyword, "searchIndex": "All", "itemCount": 10, "marketplace": MARKETPLACE,
            "partnerTag": tag, "resources": resources}
    try:
        r = requests.post(SEARCH_URL, json=body, timeout=25, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE})
    except Exception as e:
        log(f"  amazon: guide search error {e}")
        return None
    if r.status_code != 200:
        log(f"  amazon: guide search '{keyword}' -> HTTP {r.status_code} {r.text[:200]}")
        return None
    return (r.json().get("searchResult") or {}).get("items") or []


def _reviews(it):
    cr = it.get("customerReviews") or {}
    count = cr.get("count")
    count = count.get("value") if isinstance(count, dict) else count
    star = cr.get("starRating")
    star = star.get("value") if isinstance(star, dict) else star
    try:
        return int(count or 0), float(star or 0)
    except (TypeError, ValueError):
        return 0, 0.0


def amazon_guide_items(keyword, tag, log, count=5):
    """Products with their feature bullets, for buying guides (no prices).
    Well-reviewed, known-brand products only, one per brand."""
    token = _get_token(log)
    if not token:
        log("  amazon: no credentials for guide items")
        return []
    base = ["images.primary.large", "itemInfo.title", "itemInfo.features", "itemInfo.byLineInfo"]
    items = _guide_search(keyword, tag, token, base + ["customerReviews.count", "customerReviews.starRating"], log)
    if items is None:  # reviews not offered by the API: search without them
        items = _guide_search(keyword, tag, token, base, log) or []
    has_reviews = any(_reviews(it)[0] for it in items)
    out, brands = [], set()
    ranked = sorted(items, key=lambda it: _reviews(it)[0], reverse=True) if has_reviews else items
    for it in ranked:
        info = it.get("itemInfo") or {}
        title = ((info.get("title") or {}).get("displayValue") or "").strip()
        feats = [f.strip() for f in ((info.get("features") or {}).get("displayValues") or []) if f.strip()]
        brand = (((info.get("byLineInfo") or {}).get("brand") or {}).get("displayValue") or "").strip()
        url = it.get("detailPageURL")
        if not title or not url or len(feats) < 2:
            continue  # a guide needs real feature data to write from
        if not brand or brand.lower() not in title.lower():
            continue  # unbranded / generic listings make a weak recommendation
        if brand.lower() in brands:
            continue  # one product per brand keeps the guide varied
        n, star = _reviews(it)
        if has_reviews and (n < 100 or star < 3.8):
            continue  # few or poor reviews
        brands.add(brand.lower())
        out.append({
            "name": clean_title(title), "store": "Amazon", "url": url, "asin": it.get("asin"), "brand": brand,
            "image": (((it.get("images") or {}).get("primary") or {}).get("large") or {}).get("url"),
            "features": [f[:300] for f in feats[:6]],
        })
        if len(out) >= count:
            break
    log(f"  amazon: {len(out)} guide products for '{keyword}' (reviews {'used' if has_reviews else 'not available'})")
    return out


# backward-compatible name
def amazon_search_products(keywords, tag, limit=3):
    return [search_link(k.strip(), tag) for k in (keywords or [])[:limit] if k and k.strip()]
