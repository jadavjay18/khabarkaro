"""Share newly published posts to the KhabarKaro Facebook Page and Instagram.

Runs in the notify job after deploy, so /social/<slug>.jpg (made by
site_builder/social_card.py) is live. NEW_POSTS = space-separated slugs.
Needs secret KK_META_PAGE_TOKEN (never-expiring Page token of "KhabarKaro News",
from app "KhabarKaro Autopost") and config.json "social_autopost".

Facebook: every new post (photo card + caption with link).
Instagram: at most ig_max_per_day posts, ig_min_gap_hours apart, only between
ig_hours IST (Instagram punishes spam; captions say "link in bio").
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
GRAPH = "https://graph.facebook.com/v21.0"
IST = timezone(timedelta(hours=5, minutes=30))


def find_post(slug):
    for path in (ROOT / "content" / "posts").glob(f"*-{slug}.json"):
        p = json.loads(path.read_text(encoding="utf-8"))
        if p.get("slug") == slug:
            return p
    return None


def api(method, path, token, **params):
    params["access_token"] = token
    for attempt in range(3):
        try:
            r = (requests.get if method == "GET" else requests.post)(f"{GRAPH}/{path}", params=params, timeout=60)
            data = r.json()
            if "error" in data:
                msg = data["error"].get("message", "")
                # Facebook sometimes refuses a valid Page token for a while ("permission(s) must be granted"):
                # reads are safe to repeat, posting is repeated only when Facebook says the error is temporary
                flaky = method == "GET" and "must be granted" in msg
                if (data["error"].get("is_transient") or flaky) and attempt < 2:
                    time.sleep(45 if flaky else 15)
                    continue
                raise RuntimeError(msg)
            return data
        except requests.exceptions.RequestException as e:
            if attempt == 2:
                raise RuntimeError(f"network: {e}")
            time.sleep(10)


def first_line(text):
    for ln in (text or "").splitlines():
        ln = re.sub(r"^[\-\*•\s]+", "", ln).strip()
        if ln:
            return ln
    return ""


def hashtags(p, cfg):
    cat = next((c["name"] for c in cfg["categories"] if c["slug"] == p["category"]), "")
    tags = ["#" + t for t in (p.get("social") or {}).get("tags", [])]
    if not tags:
        subj = p.get("photo_subject") or ""
        subj = re.sub(r"\W", "", re.sub(r"\(.*?\)", "", subj if isinstance(subj, str) else "").title())
        tags = ["#" + subj] if 2 < len(subj) < 28 else []
    if cat:
        tags.append("#" + re.sub(r"\W", "", cat) + ("" if cat.lower() == "guides" else "News"))
    return " ".join(dict.fromkeys(tags + ["#KhabarKaro", "#HinglishNews"]))


def spaced(text):
    """Instagram-friendly caption: every sentence on its own line with a gap, never one heavy paragraph."""
    text = (text or "").replace("\\n", "\n")
    text = re.sub(r"(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bSt)(?<!\bRs)(?<!\bNo)(?<!\bvs)([.!?])([ ]+[^\w\s\"'(]+)?[ ]+(?=[A-Z0-9\"'])",
                  lambda m: m.group(1) + (m.group(2) or "") + "\n", text)
    return "\n\n".join(x.strip() for x in text.splitlines() if x.strip())


def caption(p, cfg, url, instagram):
    """Hook + context + question (written for social), then link, photo credit and a few relevant hashtags."""
    sc = p.get("social") or {}
    parts = [spaced(sc.get("caption") or p["title"] + "\n" + p.get("summary", ""))]
    parts.append("Poori khabar: link in bio 🔗" if instagram else "Poori khabar 👉 " + url)
    c = p.get("image_credit") or {}
    if p.get("image") and (c.get("name") or c.get("site")):
        parts.append("📷 " + " / ".join(x for x in (c.get("name"), c.get("site")) if x))
    parts.append(hashtags(p, cfg))
    return "\n\n".join(x for x in parts if x)[:2100]


def card_live(cfg, slug):
    """The build makes a card only when it has a real photo (or the story is a tragedy), so no card = not ready to share."""
    try:
        return requests.head(f"{cfg['base_url']}/social/{slug}.jpg", timeout=20).status_code == 200
    except requests.exceptions.RequestException:
        return False


def ig_allowed(ig_id, token, conf):
    now = datetime.now(IST)
    lo, hi = conf.get("ig_hours", [9, 22])
    if not (lo <= now.hour < hi):
        return False, f"outside {lo}-{hi} IST"
    media = api("GET", f"{ig_id}/media", token, fields="timestamp", limit=25).get("data", [])
    times = [datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(IST) for m in media]
    today = [t for t in times if t.date() == now.date()]
    if len(today) >= conf.get("ig_max_per_day", 5):
        return False, f"already {len(today)} today"
    if times and now - max(times) < timedelta(hours=conf.get("ig_min_gap_hours", 2)):
        return False, "last post too recent"
    return True, ""


def missed_on_facebook(page_id, token, cfg, skip, hours=24, limit=2):
    """Posts of the last `hours` that never reached the Facebook Page (an earlier run failed): oldest first.
    Nothing is returned unless the Page's own posts can be read, so a post is never shared twice."""
    data = api("GET", f"{page_id}/published_posts", token, fields="message", limit=60).get("data", [])
    text = "\n".join(m.get("message") or "" for m in data)
    if f"{cfg['base_url']}/post/" not in text:
        return []
    cut, out = datetime.now(IST) - timedelta(hours=hours), []
    for path in sorted((ROOT / "content" / "posts").glob("*.json"))[-40:]:
        p = json.loads(path.read_text(encoding="utf-8"))
        slug = p.get("slug", "")
        if slug in skip or not p.get("image") or p.get("redirect_to") or p.get("draft") or f"/post/{slug}/" in text:
            continue
        d = datetime.fromisoformat(p["date"])
        if d.tzinfo and cut <= d <= datetime.now(IST) - timedelta(minutes=30) and card_live(cfg, slug):
            out.append(slug)
            if len(out) == limit:
                break
    return out


def post_instagram(ig_id, token, image_url, text):
    cid = api("POST", f"{ig_id}/media", token, image_url=image_url, caption=text)["id"]
    for _ in range(20):
        st = api("GET", cid, token, fields="status_code").get("status_code")
        if st == "FINISHED":
            break
        if st == "ERROR":
            raise RuntimeError("Instagram could not process the image")
        time.sleep(5)
    return api("POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]


def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    conf = cfg.get("social_autopost") or {}
    token = os.environ.get("KK_META_PAGE_TOKEN", "").strip()
    slugs = os.environ.get("NEW_POSTS", "").split()
    test = "--test" in sys.argv
    if not conf.get("enabled") and not test:
        print("social autopost disabled in config — skipping")
        return 0
    if not token or not slugs:
        print("no token or no new posts — skipping")
        return 0
    page = api("GET", "me", token, fields="id,name,instagram_business_account")
    ig_id = (page.get("instagram_business_account") or {}).get("id")
    print(f"Page: {page.get('name')} | Instagram linked: {bool(ig_id)}")
    removed = conf.get("facebook_delete") or {}  # {slug: post id}: bad cards Jay asked to delete; checked against the slug first
    for slug, pid in removed.items():
        try:
            if f"/post/{slug}/" not in (api("GET", pid, token, fields="message").get("message") or ""):
                print(f"Facebook delete: {pid} is not {slug} — left alone")
                continue
            r = requests.delete(f"{GRAPH}/{pid}", params={"access_token": token}, timeout=60)
            print(f"Facebook delete {slug}: {r.status_code}")
        except Exception as e:
            print(f"Facebook delete {slug}: {e}")
    if conf.get("facebook", True) and not test:  # catch up on posts an earlier failed run did not share
        try:
            late = missed_on_facebook(page["id"], token, cfg, slugs + list(removed) + (conf.get("facebook_skip") or []))
            if late:
                print(f"catch-up (missed earlier): {', '.join(late)}")
            slugs = slugs + late  # new posts first, so Instagram gets the newest one
        except Exception as e:
            print(f"catch-up check skipped: {e}")
    ig_done = False
    for slug in slugs:
        p = find_post(slug)
        if not p:
            print(f"post {slug} not found")
            continue
        url = f"{cfg['base_url']}/post/{slug}/"
        img = f"{cfg['base_url']}/social/{slug}.jpg"
        if not p.get("image") or not card_live(cfg, slug):  # never share anything without a photo
            print(f"no photo card for {slug} yet — not shared now (catch-up shares it once it has a photo)")
            continue
        if conf.get("facebook", True):
            try:
                r = api("POST", f"{page['id']}/photos", token, url=img, message=caption(p, cfg, url, False))
                print(f"Facebook: posted {slug} ({r.get('post_id') or r.get('id')})")
            except Exception as e:
                print(f"Facebook FAILED for {slug}: {e}")
                if "limit how often" in str(e):  # Facebook asks us to slow down: stop now, catch-up shares it later
                    conf["facebook"] = False
        if conf.get("instagram", True) and ig_id and not ig_done and p.get("image"):
            try:
                ok, why = (True, "") if test else ig_allowed(ig_id, token, conf)
                if ok:
                    mid = post_instagram(ig_id, token, img, caption(p, cfg, url, True))
                    print(f"Instagram: posted {slug} ({mid})")
                    ig_done = True  # one Instagram post per run at most
                else:
                    print(f"Instagram: skipped {slug} ({why})")
            except Exception as e:
                print(f"Instagram FAILED for {slug}: {e}")
        time.sleep(3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
