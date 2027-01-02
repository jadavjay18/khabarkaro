"""KhabarKaro news automation — one run.

collect trending stories -> safety check -> Gemini writes Hinglish post
-> add affiliate products + photo -> save content/posts/*.json

Run:  python -m automation.run
Settings live in config.json under "automation".
"""
import json
import re
import time
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import collect, images, products, safety, writer

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "content" / "posts"
SEEN = ROOT / "automation" / "state" / "seen.json"
LOG = ROOT / "automation" / "state" / "last_run.log"
IST = timezone(timedelta(hours=5, minutes=30))

_lines = []


def log(msg):
    line = f"{datetime.now(IST):%H:%M:%S} {msg}"
    print(line, flush=True)
    _lines.append(line)


def post_text(p):
    """Title + all paragraphs, for old (body) and new (sections) posts."""
    paras = list(p.get("body", [])) + [x for sec in p.get("sections", []) for x in sec.get("paragraphs", [])]
    return p.get("title", "") + " " + " ".join(paras)


def photo_context(p):
    """What the AI photo check sees: headline + category + summary, so it can tell apart people with the same name."""
    return f"{p.get('title', '')} [category: {p.get('category', '')}] — {p.get('summary', '')[:220]}"


def core_text(p):
    """What the story is ABOUT (headline, summary, key points) — the tragedy check reads this,
    not every paragraph, so 'war of words' or a passing mention of an old war doesn't count."""
    return " ".join([p.get("title", ""), p.get("summary", "")])


def load_seen():
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except Exception:
        return []


def already_seen(cluster, seen):
    links = {i["link"] for i in cluster["items"]}
    tok = cluster["tok"]
    for s in seen:
        if links & set(s.get("links", [])):
            return True
        if collect.similar(tok, set(s.get("tok", []))) >= 0.6:
            return True
    return False


def is_followup(cluster, seen, log, hours=48):
    """A new angle on a story we published in the last two days (same people,
    same event, new headline) — e.g. "X removed" then "X gets new post".
    Looser than already_seen: 3+ shared headline words and 45% overlap."""
    tok = cluster["tok"]
    now = time.time()
    for s in reversed(seen[-80:]):
        if s.get("status") != "published":
            continue
        if s.get("ts") and now - s["ts"] > hours * 3600:
            continue
        old = set(s.get("tok", []))
        shared = tok & old
        if len(shared) >= 3 and collect.similar(tok, old) >= 0.45:
            log(f"FOLLOW-UP SKIP (same story as {s.get('slug')}): {', '.join(sorted(shared))}")
            return True
    return False


_SUBJECT_ASKS = [0]
EDITOR_MODELS = ["gemini-3.6-flash", "gemini-flash-latest"]


def _gemini_text(prompt, log, json_out=True, strong=False):
    """Small cheap Gemini call (flash-lite models) for checks."""
    import requests
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, **({"responseMimeType": "application/json"} if json_out else {})}}
    models = images._vision_models()
    if strong:  # writing and fact checks: better models first, the light ones as a fallback
        exhausted = writer._load_exhausted()
        models = [m for m in EDITOR_MODELS if m not in exhausted] + models
    for model in dict.fromkeys(models):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=60)
            if r.status_code != 200:
                continue
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(txt) if json_out else txt
        except Exception as e:
            log(f"  same-story check error: {e}")
    return None


def recent_posts(hours=72):
    """News/explainer posts published in the last `hours`: (path, post)."""
    out, cut = [], datetime.now(IST) - timedelta(hours=hours)
    for path in sorted(POSTS.glob("*.json"), reverse=True)[:60]:
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if p.get("type") in ("evergreen", "guide") or p.get("redirect_to"):
            continue
        try:
            dt = datetime.fromisoformat(p["date"])
        except Exception:
            continue
        if dt >= cut:
            out.append((path, p))
    return out


def same_story_update(cluster, log):
    """Gemini decides whether this story is one we already covered in the last 3 days.
    Returns True when it was (the old post gets an 'Update' if there is real news), so no new post is made."""
    recent = recent_posts()
    if not recent:
        return False
    items = cluster["items"][:4]
    new_txt = "\n".join(f"- {i['title']}: {i['summary'][:300]}" for i in items)
    lst = "\n".join(f"{n + 1}. {p['title']} — " + " | ".join(p.get("key_points", [])[:4])[:500]
                     for n, (_, p) in enumerate(recent))
    ans = _gemini_text(
        "You are the editor of a news site. NEW STORY (from news sources):\n" + new_txt +
        "\n\nOUR POSTS FROM THE LAST 3 DAYS:\n" + lst +
        "\n\nIs the new story about the SAME event as one of our posts (same people + same event, even if it adds "
        "reactions or small developments)? A genuinely different event (e.g. a new decision, a new day's result) "
        "is NOT the same. If same, write in simple Hinglish (Roman Hindi), 1-3 sentences, ONLY the facts that are new "
        "compared to our post (empty string if nothing new). "
        'Reply JSON: {"same": <post number or 0>, "update": "..."}', log)
    if not isinstance(ans, dict):
        return False
    try:
        n = int(ans.get("same") or 0)
    except (TypeError, ValueError):
        return False
    if not 1 <= n <= len(recent):
        return False
    path, post = recent[n - 1]
    upd = (ans.get("update") or "").strip()
    log(f"SAME STORY as {post['slug']} — no new post" + (" (update added)" if upd else " (nothing new)"))
    if upd:
        now = datetime.now(IST)
        post.setdefault("updates", []).append({"time": now.strftime("%d %b, %I:%M %p IST"), "text": upd[:600],
                                               "source": items[0]["link"]})
        post["updated"] = now.isoformat(timespec="seconds")
        path.write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


PROOF_PROMPT = ("You are a Hinglish (Hindi in Roman letters) copy editor. Fix ONLY spelling mistakes and typos "
                "(e.g. 'roone' -> 'rokne', 'karenga' -> 'karega', broken English words) in these texts. Do not rewrite, "
                "shorten or change meaning, names or numbers. Reply JSON with the same keys and corrected values.\n\n")


def proofread(post, log):
    """Spell-check title, summary, key points and headings (one cheap Gemini call)."""
    src = {"title": post.get("title", ""), "summary": post.get("summary", ""),
           "key_points": post.get("key_points", []),
           "headings": [s.get("heading", "") for s in post.get("sections", [])]}
    ans = _gemini_text(PROOF_PROMPT + json.dumps(src, ensure_ascii=False), log)
    if not isinstance(ans, dict):
        return False
    changed = False
    for k in ("title", "summary"):
        v = ans.get(k)
        if isinstance(v, str) and v.strip() and v != post.get(k) and abs(len(v) - len(post.get(k, ""))) < 25:
            log(f"  proofread {k}: '{post.get(k)}' -> '{v}'")
            post[k] = v.strip()
            changed = True
    kp = ans.get("key_points")
    if isinstance(kp, list) and len(kp) == len(post.get("key_points", [])) and all(isinstance(x, str) for x in kp):
        if kp != post.get("key_points"):
            post["key_points"], changed = kp, True
    hs = ans.get("headings")
    if isinstance(hs, list) and len(hs) == len(post.get("sections") or []):
        for sec, h in zip(post.get("sections") or [], hs):  # old posts have "body", no sections
            if isinstance(h, str) and h.strip() and h != sec.get("heading"):
                sec["heading"], changed = h.strip(), True
    return changed


EDITOR_PROMPT = (
    "You are the strict final editor of a Hinglish (Roman script) news and guide website. Check the POST against the SOURCE "
    "MATERIAL (for guides without source material: against well-known facts). Look for: (1) headline, card_title or summary "
    "that is misleading or claims more than the source (e.g. one day's figure presented as an overall record, a claim or "
    "allegation written as fact); (2) wrong numbers, names, dates or wrong cause/order of events; (3) two parts of the post "
    "that contradict each other; (4) technical mistakes (e.g. air fryer wattage called 'motor'); (5) a headline that is "
    "confusing or hard to read. Do NOT change style, and do NOT report something only because the source does not mention it "
    "unless it is a number, name, date or quote. Use only facts from the source. Each fix: 'old' = text copied EXACTLY from "
    "one field of the post (a full headline or a full sentence), 'new' = corrected text in simple Roman Hinglish, similar "
    "length, same *asterisks* style for card_title. Most posts need no fix. "
    "Also list in 'repeats' every paragraph (copied EXACTLY, full) that only says again what an earlier paragraph already "
    "said, or that is filler unrelated to this news. "
    'Reply JSON: {"fixes": [{"old": "...", "new": "...", "why": "short reason"}], "repeats": ["..."]}\n\n')
_EDIT_FIELDS = ("title", "card_title", "summary", "key_points", "sections", "why_it_matters", "verdict", "faq")
_EDIT_SKIP = {"asin", "image_query"}


def drop_repeats(post, listed=(), keep_words=150):
    """Remove paragraphs the editor listed, or that reuse most words of an earlier one. Never cuts below keep_words."""
    seen, cut = [], 0
    for sec in post.get("sections") or []:
        keep = []
        for par in sec.get("paragraphs") or []:
            w = {x for x in re.findall(r"[a-z0-9]+", par.lower()) if len(x) > 3}
            same = len(w) >= 8 and any(len(w & o) / len(w) >= 0.8 for o in seen)
            left = writer.post_words(post) - len(par.split())
            if (same or par.strip() in listed) and left >= keep_words and (seen or keep):
                cut += 1
                sec["paragraphs"] = [x for x in sec["paragraphs"] if x is not par]
                continue
            seen.append(w)
            keep.append(par)
        sec["paragraphs"] = keep
    if post.get("sections"):
        post["sections"] = [x for x in post["sections"] if x.get("paragraphs")]
    faq = []
    for q in post.get("faq") or []:  # an FAQ must add something the article has not said
        w = {x for x in re.findall(r"[a-z0-9]+", str(q.get("a", "")).lower()) if len(x) > 3}
        if len(w) >= 5 and any(len(w & o) / len(w) >= 0.7 for o in seen):
            cut += 1
        else:
            faq.append(q)
    if "faq" in post:
        post["faq"] = faq
    return cut


def editor_review(post, source, log):
    """Final check before publishing: headline and facts against the source. Applies only exact, small replacements."""
    view = {k: post[k] for k in _EDIT_FIELDS if post.get(k)}
    ans = _gemini_text(EDITOR_PROMPT + "OUR RULES (learned from past mistakes, all must hold):\n" +
                       writer.lessons("headline", "body") + "\n\nSOURCE MATERIAL:\n" + (source or "(none: evergreen guide)")[:16000] +
                       "\n\nPOST:\n" + json.dumps(view, ensure_ascii=False), log, strong=True)
    fixes = ans.get("fixes") if isinstance(ans, dict) else None
    if not isinstance(fixes, list):
        log("  editor check: could not run")
        return False
    done = 0
    for fx in fixes[:8]:
        old, new = (fx.get("old"), fx.get("new")) if isinstance(fx, dict) else (None, None)
        if not (isinstance(old, str) and isinstance(new, str)):
            continue
        old, new = old.strip(), new.strip()
        if len(old) < 12 or not new or old == new or len(new) > len(old) * 1.6 + 60 or re.search(r"[\u0900-\u097f]", new):
            continue
        hits = [0]

        def swap(v):
            if isinstance(v, str) and old in v:
                hits[0] += 1
                return v.replace(old, new)
            if isinstance(v, list):
                return [swap(x) for x in v]
            if isinstance(v, dict):
                return {k: (x if k in _EDIT_SKIP else swap(x)) for k, x in v.items()}
            return v

        if old == post.get("title", "").strip() and not 30 <= len(new) <= 110:
            continue
        for k in _EDIT_FIELDS:
            if post.get(k):
                post[k] = swap(post[k])
        if hits[0]:
            done += 1
            log(f"  editor fix: '{old[:90]}' -> '{new[:90]}' ({str(fx.get('why', ''))[:80]})")
    reps = ans.get("repeats")
    cut = drop_repeats(post, [x.strip() for x in reps if isinstance(x, str)] if isinstance(reps, list) else [])
    log(f"  editor check: {done} fix(es), {cut} repeated paragraph(s) removed")
    return True


SOCIAL_PROMPT = (
    "Tum India ke bade Instagram news pages (jahan post minute mein share hoti hai) ke copywriter ho, brand KhabarKaro. Neeche "
    "di gayi khabar ke liye card ka text likho: bol-chaal ki Hinglish (sirf Roman script), jaise dost ko garma-garam baat bata "
    "rahe ho. Card dekh kar hi poori baat samajh aani chahiye, aur aage bhejne ka mann kare.\n"
    "- title: 7-13 shabd, poora vaakya: KAUN + KYA HUA, sabse chaunkane wali ya dilchasp baat pehle. Poore naam. 1 hissa (2-4 "
    "shabd, sabse damdaar) *asterisk* mein.\n"
    "- detail: 8-18 shabd, ek NAYA thos fact jo title mein nahi hai (number, wajah, bayan, twist).\n"
    "- kicker: 3-9 shabd ki punch line: halka mazaak, tana ya 'aapke liye matlab'. Kisi ki beizzati nahi. Maut, haadsa, "
    "apradh, dharm, jaati ya rajneeti ki khabar mein mazaak bilkul nahi: wahan seedha agla kadam likho ya khali chhodo.\n"
    "- caption: 2-3 chhoti lines, har ek nayi line (\\n) par, har line 15 shabd tak: pehli line hook (Instagram sirf yahi dikhata hai), phir ek line context, aakhri line logon se ek aasan sawaal jiska jawab wo "
    "comment mein dena chahein (sensitive khabar mein sawaal nahi). Hashtag ya link mat likho. 1-2 emoji chalega, sensitive "
    "khabar mein nahi.\n"
    "- tags: 3-5 hashtag shabd bina # ke, sirf isi khabar ke log/jagah/topic (jaise 'FarahKhan').\n"
    "Misaal ka andaaz (facts yahan se mat lena): title 'Traffic mein phase singer ne *scooty pakdi* aur concert pahunch gaye', "
    "detail '53,000 log intezaar kar rahe the, show sirf 10 minute late shuru hua', kicker 'Isse kehte hain dedication'.\n"
    "Sirf khabar ke facts; koi naya number, naam ya daawa nahi. Aarop ko aarop hi likho. Emoji sirf caption mein.\n")


SOCIAL_CHECK = (
    "You check social media card text against the story. For each field (title, detail, kicker, caption): is every claim "
    "supported by the story, with the right cause, order of events, dates, names and numbers? Example of an error: story says "
    "trains stopped on 26 December because a leader announced her return and violence came later, card says trains stopped "
    "after the violence. Jokes and questions are fine when they claim nothing false. Also wrong: detail that only repeats the "
    'title. Reply JSON: {"wrong": ["field names"], "fixed": {"field": "corrected text, same style and length, Roman '
    'Hinglish"}}. Empty list when all is right.\n\nCARD:\n')


def social_copy(post, log):
    """Text for the Instagram/Facebook card and caption: {title, detail, kicker, caption, tags} ({} when Gemini is not available)."""
    facts = {k: post[k] for k in ("title", "summary", "key_points", "sections", "why_it_matters", "verdict") if post.get(k)}
    body = json.dumps(facts, ensure_ascii=False)
    ans = _gemini_text(SOCIAL_PROMPT + "HAMARE NIYAM:\n" + writer.lessons("headline", "social") +
                       '\nReply JSON: {"title": "", "detail": "", "kicker": "", "caption": "", "tags": []}\n\nKHABAR:\n' +
                       body[:9000], log, strong=True)
    if not isinstance(ans, dict):
        return {}
    chk = _gemini_text(SOCIAL_CHECK + json.dumps({k: ans.get(k) for k in ("title", "detail", "kicker", "caption")},
                                                 ensure_ascii=False) + "\n\nSTORY:\n" + body[:9000], log, strong=True)
    if not isinstance(chk, dict) or not isinstance(chk.get("wrong"), list):
        return {}  # not verified: the card uses the checked headline and summary instead
    for k in chk["wrong"]:
        if k in ("title", "detail", "kicker", "caption"):
            fixed = (chk.get("fixed") or {}).get(k) if isinstance(chk.get("fixed"), dict) else ""
            log(f"  social check: {k} '{str(ans.get(k))[:80]}' -> '{str(fixed)[:80]}'")
            ans[k] = fixed if isinstance(fixed, str) else ""
    nums = set(re.findall(r"\d+", body.replace(",", "")))
    grave = safety.is_tragedy(core_text(post)) or bool(post.get("sensitive"))
    out = {}
    for k, lo, hi in (("title", 4, 15), ("detail", 4, 22), ("kicker", 2, 11), ("caption", 4, 80)):
        v = ans.get(k)
        v = v.strip() if isinstance(v, str) else ""
        n = len(v.replace("*", "").split())
        if not lo <= n <= hi or re.search(r"[\u0900-\u097f]", v) or not set(re.findall(r"\d+", v.replace(",", ""))) <= nums:
            continue  # wrong length, wrong script or a number that is not in the story
        if k == "kicker" and grave and safety.is_tragedy(core_text(post)):
            continue
        out[k] = v
    if out.get("title", "").count("*") % 2:
        out["title"] = out["title"].replace("*", "")
    tags = ans.get("tags")
    out["tags"] = [re.sub(r"\W", "", t) for t in tags if isinstance(t, str) and 2 < len(re.sub(r"\W", "", t)) < 28][:5] \
        if isinstance(tags, list) else []
    return out if out.get("title") else {}


def add_social(post, log):
    try:
        sc = social_copy(post, log)
    except Exception as e:
        log(f"  social copy error: {e}")
        sc = {}
    if sc:
        post["social"], post["card_title"] = sc, sc["title"]
        log(f"  social: {sc['title']} | {sc.get('detail', '')} | {sc.get('kicker', '')}")


def backfill_card_titles(limit=6, hours=24):
    """Recent posts without social text get it (social cards and captions use it)."""
    n = 0
    for path in sorted(POSTS.glob("*.json"), reverse=True)[:30]:
        if n >= limit:
            return
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
            if p.get("social") or p.get("redirect_to") or \
                    datetime.now(IST) - datetime.fromisoformat(p["date"]) > timedelta(hours=hours):
                continue
        except Exception:
            continue
        n += 1
        add_social(p, log)
        if p.get("social"):
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def backfill_proofread(limit=12):
    """Older posts: spell-check headline/summary once (flag proofread). URLs (slugs) never change."""
    n = 0
    for path in sorted(POSTS.glob("*.json"), reverse=True):
        if n >= limit:
            return
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if p.get("proofread") or p.get("redirect_to"):
            continue
        n += 1
        proofread(p, log)
        p["proofread"] = True
        path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def unique_slug(base):
    slug, n = base, 2
    while any(POSTS.glob(f"*-{slug}.json")):
        slug = f"{base}-{n}"
        n += 1
    return slug


def check_broken_images(limit=40):
    """Photos that stopped loading (404/410) are removed so a new one is found (newest posts first)."""
    import requests
    n = 0
    for path in sorted(POSTS.glob("*.json"), reverse=True):
        if n >= limit:
            return
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        url = p.get("image") or ""
        if not url.startswith("http") or p.get("image_product"):
            continue
        n += 1
        try:
            r = requests.head(url, timeout=12, allow_redirects=True, headers={"User-Agent": "KhabarKaro/1.0"})
            if r.status_code == 405:
                r = requests.get(url, timeout=12, stream=True, headers={"User-Agent": "KhabarKaro/1.0"})
        except Exception:
            continue
        if r.status_code in (404, 410):
            log(f"  broken photo ({r.status_code}) removed on {path.name}")
            for k in ("image", "image_alt", "image_credit", "image_verified", "image_checked", "vision_checked", "focal"):
                p.pop(k, None)
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def backfill_images():
    """Give older posts a photo once a Pexels key exists (one try per post).
    Posts with no photo yet go first, newest first, so the AI-check budget
    is spent on filling gaps before re-checking old photos."""
    def _no_photo_first(path):
        try:
            has = bool(json.loads(path.read_text(encoding="utf-8")).get("image"))
        except Exception:
            has = True
        return (has, [-ord(c) for c in path.name])
    for path in sorted(POSTS.glob("*.json"), key=_no_photo_first):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if p.get("image") and not p.get("vision_checked") and images.vision_available():
            ok = images.check_existing(p["image"], p["title"], log)
            if ok is not None:
                p["vision_checked"] = True
                if not ok:
                    log(f"  image: AI check says wrong photo on {path.name} — finding a better one")
                    for k in ("image", "image_alt", "image_credit", "image_verified", "image_checked", "fallback_checked"):
                        p.pop(k, None)
                path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if p.get("image") and not p.get("image_verified"):
            # photos chosen before the relevance check: keep only if they match
            if images.shows_subject(p.get("image_query", ""), p.get("image_alt", "")):
                p["image_verified"] = True
            else:
                log(f"  image: dropping unrelated photo on {path.name} ({p.get('image_alt', '')[:60]})")
                for k in ("image", "image_alt", "image_credit", "image_checked"):
                    p.pop(k, None)
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if p.get("image") or p.get("fallback_checked") or p.get("type") == "evergreen":
            continue
        if safety.is_tragedy(core_text(p)):
            continue
        if not p.get("photo_subjects") and _SUBJECT_ASKS[0] < 15:  # older post: ask once which people/places to show
            _SUBJECT_ASKS[0] += 1
            ans = _gemini_text("News headline: \"" + p["title"] + "\"\nSummary: " + p.get("summary", "") +
                               "\nGive 2-3 exact English Wikipedia article titles (with the disambiguation in brackets when "
                               "a name is shared, e.g. 'Imran Khan (actor)' not 'Imran Khan') whose photo would illustrate this story, most "
                               "specific first (main person or company/app/organisation), and LAST always the place or institution "
                               "where it happened (e.g. 'Parliament of India', 'Mumbai', 'United States Capitol'). "
                               'Reply JSON: {"subjects": ["...", "..."]}', log)
            subs = [x for x in (ans or {}).get("subjects", []) if isinstance(x, str) and x.strip()][:3] if isinstance(ans, dict) else []
            if subs:
                p["photo_subjects"] = subs
                p.pop("image_checked", None)
                path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if p.get("photo_subjects") and not p.get("photo_subject"):
            p["photo_subject"] = p["photo_subjects"][0]
        if p.get("sensitive") and not p.get("photo_subject"):
            continue  # sensitive story: only a photo of its named subject, never a guessed stock photo
        if p.get("image_checked"):
            continue  # no matching photo: the headline card stays (a generic photo misleads readers)
        if not p.get("image_query") and not p.get("photo_subject"):
            continue
        photo = images.find_photo("" if p.get("sensitive") else p.get("image_query", ""), log, title=p.get("title"),
                                  subject=p.get("photo_subjects") or p.get("photo_subject"), sensitive=bool(p.get("sensitive")),
                                  context=photo_context(p))
        if photo is None and (images.out_of_photos()):
            return  # no key yet / hourly limit used up; try again next run
        if photo:
            p.update(photo)
            p["image_verified"] = True
        p["image_checked"] = True
        path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fix_script(post, models, system, categories):
    """The model slipped into Devanagari: ask it to rewrite the same JSON in Roman Hinglish."""
    prompt = ("Neeche diye JSON mein jo bhi Devanagari (Hindi script) text hai use Roman Hinglish mein likho. "
              "Baaki sab bilkul same rakho, wahi JSON structure lautao.\n\n" + json.dumps(post, ensure_ascii=False))
    try:
        fixed, model = writer.call_gemini(prompt, models, log, system=system)
    except Exception as e:
        return post, None, f"script fix failed: {e}"
    return fixed, model, writer.validate(fixed, categories)


def _amazon_credit(it):
    return {"name": it.get("brand") or "Amazon.in", "url": it["url"], "site": "Amazon.in", "site_url": it["url"]}


def _product_for_heading(heading, items):
    """The product a roundup section is about (brand + model words in its heading)."""
    h = heading.lower()
    best, score = None, 0
    for it in items:
        words = [w for w in re.findall(r"[a-z0-9]+", (it.get("name") or "").lower()) if len(w) > 2][:6]
        n = sum(w in h for w in words) + (2 if (it.get("brand") or "").lower() in h else 0)
        if n > score:
            best, score = it, n
    return best if score >= 3 else None


def amazon_guide_photos(auto, max_api=6):
    """Product guides (buying guides and 'kaise chunein' guides): use the real
    product photos from the Amazon API (hotlinked from Amazon, each linked to
    its product page) for the hero and every section, once per guide."""
    tag, api_left = auto.get("amazon_tag", ""), max_api
    for path in sorted(POSTS.glob("*.json")):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if p.get("amazon_photos") or p.get("type") not in ("evergreen", "guide"):
            continue
        kws = p.get("product_keywords") or []
        items = [x for x in p.get("products", []) if x.get("image") and x.get("url")]
        if p.get("type") == "evergreen":
            if not kws:
                continue
            tl = p["title"].lower()
            if not any(w in tl for w in kws[0].lower().split() if len(w) > 3):
                continue  # keyword is a side product (e.g. a diary on a money-saving guide)
            if len(items) < 3:
                if api_left <= 0:
                    continue
                api_left -= 1
                items = [x for x in products.amazon_guide_items(kws[0], tag, log, count=6) if x.get("image")]
        if not items:
            p["amazon_photos"] = "none"
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            continue
        # hero: first product photo the AI check agrees with (when the check is available)
        hero = None
        for it in items:
            ok = images.check_existing(it["image"], p["title"], log) if images.vision_available() else None
            if ok is not False:
                hero = it
                break
        if not hero:
            p["amazon_photos"] = "rejected"
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            continue
        p.update({"image": hero["image"], "image_alt": hero["name"][:150], "image_credit": _amazon_credit(hero),
                  "image_link": hero["url"], "image_product": True, "image_verified": True,
                  "image_checked": True, "vision_checked": True})
        rest = [it for it in items if it is not hero] or [hero]
        for i, sec in enumerate(p.get("sections", [])):
            if p.get("type") == "guide":  # roundup: a product section shows ITS OWN product, other sections none
                it = _product_for_heading(sec.get("heading", ""), items)
                if not it:
                    for k in ("image", "image_alt", "image_credit", "image_link", "image_product"):
                        sec.pop(k, None)
                    sec["image_checked"] = True
                    continue
            else:
                it = rest[i % len(rest)]
            sec.update({"image": it["image"], "image_alt": it["name"][:150], "image_credit": _amazon_credit(it),
                        "image_link": it["url"], "image_product": True, "image_checked": True, "vision_checked": True})
        p["amazon_photos"] = True
        path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log(f"  guide photos: Amazon product photos on {path.name} ({len(items)} products)")


def backfill_evergreen(auto):
    """Hand-written evergreen posts (type 'evergreen'): add section photos and
    Amazon cards once, using the same keys the automation already has."""
    for path in sorted(POSTS.glob("*.json")):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if p.get("type") != "evergreen":
            continue
        changed = False
        # AI check of photos already on the guide (hero + sections), once each
        if images.vision_available():
            if p.get("image") and not p.get("vision_checked"):
                ok = images.check_existing(p["image"], p["title"], log)
                if ok is not None:
                    p["vision_checked"] = changed = True
                    if not ok:
                        for k in ("image", "image_alt", "image_credit", "image_verified", "image_checked"):
                            p.pop(k, None)
            for sec in p.get("sections", []):
                if sec.get("image") and not sec.get("vision_checked") and images.vision_available():
                    ok = images.check_existing(sec["image"], f"{sec['heading']} ({p['title']})", log)
                    if ok is not None:
                        sec["vision_checked"] = changed = True
                        if not ok:
                            for k in ("image", "image_alt", "image_credit", "image_checked"):
                                sec.pop(k, None)
        if p.get("image_query") and not p.get("image") and not p.get("image_checked"):
            photo = images.find_photo(p["image_query"], log, context=p["title"])
            if photo is None and (images.out_of_photos()):
                return
            if photo:
                p.update(photo)
                p["image_verified"] = True
            p["image_checked"] = changed = True
        for sec in p.get("sections", []):
            q = sec.get("image_query")
            if not q or sec.get("image") or sec.get("image_checked"):
                continue
            photo = images.find_photo(q, log, context=f"{sec['heading']} ({p['title']})")
            if photo is None and (images.out_of_photos()):
                if changed:  # keep the photos already found for this post
                    path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                return  # no photo key / hourly limit used up; try again next run
            if photo:
                sec["image"], sec["image_alt"], sec["image_credit"] = photo["image"], photo.get("image_alt", ""), photo.get("image_credit")
            sec["image_checked"] = changed = True
        if p.get("product_keywords") and "products" not in p:
            p["products"] = products.amazon_products(p["product_keywords"], auto.get("amazon_tag", ""), log)
            changed = True
        if changed:
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            log(f"  evergreen: updated {path.name}")


def post_is_due(auto):
    """Hourly wake-ups (GitHub may drop some): publish only inside the posting
    window and when enough time has passed since the last automated post."""
    now = datetime.now(IST)
    start, end = auto.get("posting_hours_ist", [7, 22])
    if not (start <= now.hour < end):
        print(f"not due: {now:%H:%M} IST is outside posting hours {start}:00-{end}:00")
        return False
    last = None
    for path in POSTS.glob("*.json"):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
            if p.get("generated_by"):
                d = datetime.fromisoformat(p["date"])
                last = d if last is None or d > last else last
        except Exception:
            continue
    gap = auto.get("min_hours_between_posts", 3.5)
    if last and (now - last).total_seconds() < gap * 3600:
        print(f"not due: last post {last:%d %b %H:%M}, next after {gap}h gap")
        return False
    return True


def last_post_by_category():
    """Latest automated post time per category, to rotate categories fairly."""
    last = {}
    for path in POSTS.glob("*.json"):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
            d = datetime.fromisoformat(p["date"])
            cat = p.get("category")
            if cat and (cat not in last or d > last[cat]):
                last[cat] = d
        except Exception:
            continue
    return last


def order_for_rotation(clusters, auto, log):
    """Big breaking stories (many sources) go first; after that, categories
    that have waited longest for a post get priority, so Entertainment,
    Auto and Viral are not always pushed out by national news."""
    default_min = auto.get("min_sources", 2)
    mins = auto.get("min_sources_by_category", {})
    big = auto.get("breaking_min_sources", 5)
    eligible = [c for c in clusters if len(c["sources"]) >= mins.get(c["cat_hint"], default_min)]
    last = last_post_by_category()
    epoch = datetime(2000, 1, 1, tzinfo=IST)
    breaking = [c for c in eligible if len(c["sources"]) >= big]
    auctions = [c for c in eligible if c not in breaking and collect.is_auction(c)]
    if auctions:
        log(f"auction stories first: {len(auctions)}")
    rest = [c for c in eligible if len(c["sources"]) < big and c not in auctions]
    rest.sort(key=lambda c: last.get(c["cat_hint"], epoch))  # stable: keeps best-first order inside a category
    waiting = sorted({c["cat_hint"] for c in rest}, key=lambda k: last.get(k, epoch))
    log(f"category queue (longest waiting first): {', '.join(waiting)}")
    return breaking + auctions + rest


def tragedy_posted_today():
    """True when a death/disaster/violence post already went out today (IST)."""
    today = datetime.now(IST).date()
    for path in POSTS.glob("*.json"):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
            if datetime.fromisoformat(p["date"]).astimezone(IST).date() != today:
                continue
            if safety.is_tragedy(core_text(p)):
                return True
        except Exception:
            continue
    return False


GUIDES = ROOT / "automation" / "state" / "guides.json"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def hours_since_type(kind):
    """Hours since the last automated post of this type (None if never)."""
    last = None
    for path in POSTS.glob("*.json"):
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
            if p.get("type") == kind:
                d = datetime.fromisoformat(p["date"])
                last = d if last is None or d > last else last
        except Exception:
            continue
    return None if last is None else (datetime.now(IST) - last).total_seconds() / 3600


def next_guide_topic(auto):
    topics = auto.get("guide_topics", [])
    if not topics:
        return None
    try:
        done = json.loads(GUIDES.read_text(encoding="utf-8")).get("done", [])
    except Exception:
        done = []
    todo = [t for t in topics if t["keyword"] not in done]
    if not todo:  # every topic covered once: start the cycle again (fresh month, fresh products)
        done, todo = [], topics
        GUIDES.write_text(json.dumps({"done": []}) + "\n", encoding="utf-8")
    return todo[0]


def mark_guide_done(topic):
    try:
        done = json.loads(GUIDES.read_text(encoding="utf-8")).get("done", [])
    except Exception:
        done = []
    GUIDES.write_text(json.dumps({"done": done + [topic["keyword"]]}) + "\n", encoding="utf-8")


def publish_guide(cfg, auto, models):
    """Write one buying guide from Amazon product data. Returns the slug or None."""
    topic = next_guide_topic(auto)
    if not topic:
        return None
    categories = {c["slug"] for c in cfg["categories"]}
    tag = auto.get("amazon_tag", "")
    now = datetime.now(IST)
    title_topic = f"Best {topic['name']} India mein ({MONTHS[now.month - 1]} {now.year})"
    log(f"guide: {title_topic}")
    items = products.amazon_guide_items(topic["keyword"], tag, log, count=5)
    if len(items) < 3:
        log("  guide: not enough well-reviewed products - trying again another day")
        mark_guide_done(topic)
        return None
    prompt = writer.build_guide_prompt(title_topic, items)
    post, model = writer.call_gemini(prompt, models, log, system=writer.GUIDE_SYSTEM)
    err = writer.validate(post, categories, min_words=600)
    if err.startswith("too thin"):
        post, model, err = _expand(post, prompt, 600, models, writer.GUIDE_SYSTEM, categories)
    if err:
        log(f"  guide rejected: {err}")
        mark_guide_done(topic)
        return None
    post["category"] = "guides"  # buying guides always live in Guides
    try:
        editor_review(post, prompt, log)
    except Exception as e:
        log(f"  editor check error: {e}")
    prods = [{k: v for k, v in it.items() if k not in ("features", "brand")} for it in items]
    out = _record(post, "guide", model, prods, False)
    out["slug"] = unique_slug(out["slug"])
    photo = images.find_photo(out["image_query"], log, context=out["title"])
    if photo:
        out.update(photo)
        out["image_verified"] = True
    out["image_checked"] = True
    out.pop("words", None)
    path = POSTS / f"{now:%Y-%m-%d-%H%M}-{out['slug']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mark_guide_done(topic)
    log(f"  PUBLISHED guide: {out['title']} -> {path.name} (products: {len(prods)})")
    return out["slug"]


HOWTO_TOPICS = ROOT / "automation" / "howto_topics.json"
HOWTO_DONE = ROOT / "automation" / "state" / "howto_done.json"
HOWTO_MAX_TRIES = 4
HOWTO_RETRY_HOURS = 4


def publish_howto(cfg, auto, models):
    """One evergreen 'kaise karein / kaunsa lein' guide a day from the topic list.
    Section photos and Amazon cards are added by backfill_evergreen on the next run."""
    try:
        topics = json.loads(HOWTO_TOPICS.read_text(encoding="utf-8"))["topics"]
    except Exception:
        return None
    try:
        state = json.loads(HOWTO_DONE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    done, tries = state.get("done", []), state.get("tries", {})
    if time.time() - state.get("last_try", 0) < HOWTO_RETRY_HOURS * 3600:
        return None  # a failed draft: don't burn the Gemini quota on every run
    # a topic is "done" only once its guide is published; failed ones go to the back, dropped after 4 tries
    todo = sorted((t for t in topics if t["title"] not in done and tries.get(t["title"], 0) < HOWTO_MAX_TRIES),
                  key=lambda t: tries.get(t["title"], 0))
    if not todo:
        log("howto: all topics written — add more to automation/howto_topics.json")
        return None
    topic = todo[0]
    log(f"howto: {topic['title']}")

    def save_state(**kw):
        HOWTO_DONE.write_text(json.dumps({"done": done, "tries": tries, **kw}, ensure_ascii=False, indent=1) + "\n",
                              encoding="utf-8")

    save_state(last_try=int(time.time()))
    prompt = writer.build_howto_prompt(topic)
    post, model = writer.call_gemini(prompt, models, log, system=writer.HOWTO_SYSTEM)
    post["category"] = "guides"
    categories = {c["slug"] for c in cfg["categories"]}
    err = writer.validate(post, categories, min_words=550)
    if "Devanagari" in err:
        post, model2, err = _fix_script(post, models, writer.HOWTO_SYSTEM, categories)
        post["category"], model = "guides", model2 or model
        if model2:  # check again with our own category (the rewrite may leave it out)
            err = writer.validate(post, categories, min_words=550)
    if err.startswith("too thin"):
        post, model2, err = _expand(post, prompt, 550, models, writer.HOWTO_SYSTEM, categories)
        post["category"], model = "guides", model2 or model
        if model2:  # check again with our own category (the rewrite may leave it out)
            err = writer.validate(post, categories, min_words=550)
    if not err and len(post.get("sections") or []) < 4:
        err = "too few sections"
    if err:
        log(f"  howto rejected: {err}")
        if not err.startswith("writer error"):  # Gemini being busy is not the topic's fault
            tries[topic["title"]] = tries.get(topic["title"], 0) + 1
            save_state(last_try=int(time.time()))
        return None
    try:
        editor_review(post, "", log)
    except Exception as e:
        log(f"  editor check error: {e}")
    now = datetime.now(IST)
    slug = unique_slug(writer.slugify(post.get("slug_en") or post["title"]))
    out = {
        "type": "evergreen", "slug": slug, "title": post["title"], "summary": post["summary"],
        "category": "guides", "date": now.isoformat(timespec="seconds"), "sensitive": False,
        "image_query": post.get("image_query") or topic["title"],
        "key_points": post["key_points"][:5],
        "sections": [{"heading": x["heading"], "image_query": x.get("image_query", ""), "paragraphs": x["paragraphs"]}
                     for x in post["sections"] if x.get("heading") and x.get("paragraphs")],
        "why_it_matters": post["why_it_matters"], "faq": post.get("faq", [])[:6],
        "generated_by": model,
    }
    if _verdict(post):
        out["verdict"] = _verdict(post)
    if topic.get("product_keywords"):
        out["product_keywords"] = topic["product_keywords"]
    add_social(out, log)
    photo = images.find_photo(out["image_query"], log, context=out["title"])
    if photo:
        out.update(photo)
        out["image_verified"] = True
    out["image_checked"] = True
    path = POSTS / f"{now:%Y-%m-%d-%H%M}-{slug}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    done.append(topic["title"])
    tries.pop(topic["title"], None)
    save_state()
    log(f"  PUBLISHED howto: {out['title']} -> {path.name}")
    return slug


DRAFTS = ROOT / "automation" / "state" / "drafts"


def _verdict(post):
    """'Seedha Faisla' text of a guide ('' when the writer gave none)."""
    v = post.get("verdict")
    v = v.strip() if isinstance(v, str) else ""
    return re.sub(r"^seedha faisla\s*[:\-–—]\s*", "", v, flags=re.I)  # the template adds the label


def _record(post, kind, model, prods, sensitive, source=None, also=None):
    now = datetime.now(IST)
    rec = {
        "type": kind,
        "slug": writer.slugify(post.get("slug_en") or post["title"]),
        "title": post["title"].strip(),
        "summary": post["summary"].strip(),
        "category": "guides" if kind in ("guide", "evergreen") else post["category"],
        "date": now.isoformat(timespec="seconds"),
        "key_points": post["key_points"][:5],
        "sections": post.get("sections") or [],
        "why_it_matters": post["why_it_matters"].strip(),
        "faq": (post.get("faq") or [])[:5],
        "products": prods,
        "sensitive": sensitive,
        "generated_by": model,
        "image_query": (post.get("image_query") or "").strip()[:60],
        "photo_subject": (post.get("photo_subject") or "").strip()[:60],
        "words": writer.post_words(post),
    }
    subs = [s.strip()[:60] for s in (post.get("photo_subjects") or []) if isinstance(s, str) and s.strip()][:3]
    if subs:  # 2-3 exact Wikipedia titles, specific -> broad (last = place/institution backup photo)
        rec["photo_subjects"] = subs
    if isinstance(post.get("verdict"), str) and post["verdict"].strip():  # guides: 'Seedha Faisla' box
        rec["verdict"] = _verdict(post)
    if post.get("proofread"):
        rec["proofread"] = True
    if post.get("card_title"):
        rec["card_title"] = post["card_title"].strip()
    add_social(rec, log)
    if source:
        rec["source"] = source
        rec["also_reported_by"] = also or []
    return rec


def _expand(post, prompt, need, models, system, categories):
    """One retry when a draft comes back too short: show the model its own draft
    and ask for a fuller version from the same material."""
    have = writer.post_words(post)
    log(f"  draft too short ({have} words) - asking for a fuller version")
    ask = (prompt + "\n\nTUMHARA PICHHLA DRAFT:\n" + json.dumps(post, ensure_ascii=False)
           + f"\n\nYeh draft sirf {have} shabd ka hai; kam se kam {need} shabd chahiye. Upar ke material mein jo"
           " facts abhi post mein nahi aaye wo jodo (naye facts mat banao, koi baat dobara mat likho) aur poora JSON dobara do.")
    try:
        post, model = writer.call_gemini(ask, models, log, system=system)
    except Exception as e:
        return post, "", f"writer error: {e}"
    return post, model, writer.validate(post, categories, min_words=need)


def write_samples(sample, cfg, auto, clusters, models):
    """Write one sample of each new post type to automation/state/drafts/ for review.
    Nothing is published and nothing is marked as seen."""
    DRAFTS.mkdir(parents=True, exist_ok=True)
    categories = {c["slug"] for c in cfg["categories"]}
    tag = auto.get("amazon_tag", "")
    done, tries = set(), 0
    for c in order_for_rotation(clusters, auto, log):
        if {"news", "explainer"} <= done or tries >= 4:
            break
        if len(c["sources"]) < 2:
            continue
        all_text = " ".join(i["title"] + " " + i["summary"] for i in c["items"])
        if safety.classify(all_text) != "ok" or safety.is_tragedy(all_text):
            continue
        kind = "news" if "news" not in done else "explainer"
        articles = {}
        for it in c["items"][:3]:
            text = collect.fetch_article_text(it["link"], log)
            if len(text) > 500:
                articles[it["link"]] = text
        if sum(len(t) for t in articles.values()) < 2500:
            continue  # long posts need real source material
        tries += 1
        log(f"sample {kind}: {c['items'][0]['title']}")
        system = writer.NEWS_SYSTEM if kind == "news" else writer.EXPLAINER_SYSTEM
        try:
            post, model = writer.call_gemini(writer.build_prompt(c, articles), models, log, system=system)
        except Exception as e:
            log(f"  writer error: {e}")
            return
        need = 450 if kind == "news" else 600
        err = writer.validate(post, categories, min_words=need)
        if err.startswith("too thin"):
            post, model, err = _expand(post, writer.build_prompt(c, articles), need, models, system, categories)
        if err:
            log(f"  rejected: {err}")
            continue
        sensitive = bool(post.get("sensitive"))
        prods = [] if sensitive else products.amazon_products(post.get("product_keywords", []), tag, log)
        primary = c["items"][0]
        rec = _record(post, kind, model, prods, sensitive, {"name": primary["source"], "url": primary["link"]},
                      [x for x in c["sources"] if x != primary["source"]])
        photo = images.find_photo(rec["image_query"], log)
        if photo:
            rec.update(photo)
        (DRAFTS / f"{kind}-{rec['slug']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log(f"  SAMPLE {kind}: {rec['title']} ({rec['words']} words, products {len(prods)})")
        done.add(kind)

    topic, keyword = sample.get("guide_topic"), sample.get("guide_keyword")
    if topic and keyword:
        items = products.amazon_guide_items(keyword, tag, log, count=5)
        if len(items) >= 3:
            try:
                post, model = writer.call_gemini(writer.build_guide_prompt(topic, items), models, log,
                                                  system=writer.GUIDE_SYSTEM)
                err = writer.validate(post, categories, min_words=600)
                if err.startswith("too thin"):
                    post, model, err = _expand(post, writer.build_guide_prompt(topic, items), 600, models,
                                               writer.GUIDE_SYSTEM, categories)
                if err:
                    log(f"  guide rejected: {err}")
                else:
                    prods = [{k: v for k, v in it.items() if k not in ("features", "brand")} for it in items]
                    rec = _record(post, "guide", model, prods, False)
                    photo = images.find_photo(rec["image_query"], log)
                    if photo:
                        rec.update(photo)
                    (DRAFTS / f"guide-{rec['slug']}.json").write_text(
                        json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    log(f"  SAMPLE guide: {rec['title']} ({rec['words']} words, products {len(prods)})")
            except Exception as e:
                log(f"  guide writer error: {e}")
        else:
            log("  guide: not enough Amazon products with feature data")


def load_secrets():
    """The workflow passes every repo secret as JSON (ALL_SECRETS), so a new
    key added in GitHub settings works without editing the workflow."""
    raw = os.environ.get("ALL_SECRETS", "")
    if not raw:
        return
    try:
        for k, v in json.loads(raw).items():
            if k.isupper() and isinstance(v, str) and not os.environ.get(k):
                os.environ[k] = v
    except Exception:
        log("could not read ALL_SECRETS")


def image_model_probe():
    """One-time check: can this Gemini key make images? Result saved in automation/state/image_model.json."""
    import requests
    out = ROOT / "automation" / "state" / "image_model.json"
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if out.exists() or not key:
        return
    res = {"checked": datetime.now(IST).isoformat(timespec="seconds"), "models": [], "test": {}}
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000},
                         headers={"x-goog-api-key": key}, timeout=30)
        for m in r.json().get("models", []):
            n = m.get("name", "")
            if "image" in n.lower() or "imagen" in n.lower():
                res["models"].append({"name": n, "methods": m.get("supportedGenerationMethods", [])})
    except Exception as e:
        res["error"] = str(e)[:200]
    for m in res["models"][:4]:
        name = m["name"].split("/")[-1]
        try:
            if "generateContent" in m["methods"]:
                body = {"contents": [{"parts": [{"text": "A simple flat illustration of a cup of chai on a table, no text"}]}],
                        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
                rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent",
                                   headers={"x-goog-api-key": key}, json=body, timeout=90)
            elif "predict" in m["methods"]:
                rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{name}:predict",
                                   headers={"x-goog-api-key": key}, timeout=90,
                                   json={"instances": [{"prompt": "A cup of chai on a table"}], "parameters": {"sampleCount": 1}})
            else:
                continue
            got = "inlineData" in rr.text or "bytesBase64Encoded" in rr.text
            res["test"][name] = {"status": rr.status_code, "image_returned": got,
                                 "message": "" if got else rr.text[:300]}
        except Exception as e:
            res["test"][name] = {"error": str(e)[:200]}
    out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    log(f"image model probe: {json.dumps(res['test'])[:400]}")


def main():
    load_secrets()
    try:
        image_model_probe()
    except Exception as e:
        log(f"image model probe failed: {e}")
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    auto = cfg.get("automation", {})
    if auto.get("amazon_selftest"):
        log("AMAZON SELF-TEST (no news run)")
        for p in products.amazon_products(["chess board set", "cricket bat"], auto.get("amazon_tag", ""), log):
            log(f"  result: {p}")
        LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return 0
    if auto.get("paused"):
        log("automation is PAUSED in config.json — nothing to do")
        return 0
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    timed = event == "schedule" or (event == "workflow_dispatch" and os.environ.get("FORCE_RUN", "").lower() == "false")
    if timed and not post_is_due(auto):
        return 0  # timer wake-up (GitHub cron or external cron), nothing due: exit without touching files

    categories = {c["slug"] for c in cfg["categories"]}
    feeds = json.loads((ROOT / "automation" / "feeds.json").read_text(encoding="utf-8"))["feeds"]
    seen = load_seen()

    clusters = collect.collect(feeds, auto.get("max_age_hours", 12), log)
    want = auto.get("posts_per_run", 1)
    max_tries = auto.get("max_candidates_per_run", 6)
    models = auto.get("gemini_models", ["gemini-3.8-flash", "gemini-flash-latest"])

    if auto.get("sample_drafts"):
        write_samples(auto["sample_drafts"], cfg, auto, clusters, models)
        LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return 0

    amazon_guide_photos(auto)
    try:
        check_broken_images()
    except Exception as e:
        log(f"broken-image check error: {e}")
    backfill_images()
    try:
        backfill_proofread()
    except Exception as e:
        log(f"proofread backfill error: {e}")
    try:
        backfill_card_titles()
    except Exception as e:
        log(f"card title backfill error: {e}")
    backfill_evergreen(auto)

    published, tried = 0, 0
    new_slugs = []
    since_guide = hours_since_type("guide")
    now_h = datetime.now(IST).hour
    if auto.get("guide_topics") and (since_guide is None or since_guide >= auto.get("guide_every_hours", 48)) \
            and 10 <= now_h < 20:
        try:
            slug = publish_guide(cfg, auto, models)
        except Exception as e:
            log(f"  guide error: {e}")
            slug = None
        if slug:
            published += 1
            new_slugs.append(slug)
    if auto.get("howto_every_hours", 24) and 8 <= now_h < 21:
        last = None
        for f in POSTS.glob("*.json"):
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if p.get("type") == "evergreen" and p.get("generated_by"):
                t = datetime.fromisoformat(p["date"])
                last = t if last is None or t > last else last
        if last is None or (datetime.now(IST) - last).total_seconds() / 3600 >= auto.get("howto_every_hours", 24):
            try:
                slug = publish_howto(cfg, auto, models)
            except Exception as e:
                log(f"  howto error: {e}")
                slug = None
            if slug:
                published += 1
                new_slugs.append(slug)
    since_explainer = hours_since_type("explainer")
    explainer_due = since_explainer is None or since_explainer >= auto.get("explainer_every_hours", 20)
    tragedy_min = auto.get("tragedy_min_sources", 5)
    tragedy_cap = auto.get("max_tragedy_posts_per_day", 1)
    tragedy_today = tragedy_posted_today()
    held_back = 0
    for c in order_for_rotation(clusters, auto, log):
        if published >= want or tried >= max_tries:
            break
        head = c["items"][0]["title"]
        if already_seen(c, seen) or is_followup(c, seen, log):
            continue
        all_text = " ".join(i["title"] + " " + i["summary"] for i in c["items"])
        verdict = safety.classify(all_text)
        if verdict == "skip":
            log(f"SAFETY SKIP: {head}")
            seen.append({"tok": sorted(c["tok"]), "links": [i["link"] for i in c["items"]], "status": "safety-skip"})
            continue
        if safety.is_tragedy(all_text):
            # deaths / war / disasters: only very big stories, and at most one a day
            if len(c["sources"]) < tragedy_min or (tragedy_cap and tragedy_today):
                held_back += 1
                continue

        if same_story_update(c, log):
            seen.append({"tok": sorted(c["tok"]), "links": [i["link"] for i in c["items"]],
                         "ts": int(time.time()), "status": "merged"})
            continue
        tried += 1
        log(f"candidate ({len(c['sources'])} sources: {', '.join(c['sources'])}): {head}")
        articles = {}
        for it in c["items"][:3]:
            text = collect.fetch_article_text(it["link"], log)
            if len(text) > 500:
                articles[it["link"]] = text
        material = sum(len(i["summary"]) for i in c["items"]) + sum(len(t) for t in articles.values())
        if material < auto.get("min_source_chars", 700):
            log(f"  skip: not enough source material ({material} chars)")
            continue

        source_chars = sum(len(t) for t in articles.values())
        kind = "explainer" if (explainer_due and c["cat_hint"] in auto.get("explainer_categories", [])
                               and source_chars >= 4000 and len(c["sources"]) >= 2) else "news"
        system = writer.EXPLAINER_SYSTEM if kind == "explainer" else writer.NEWS_SYSTEM
        need, most = writer.length_for(kind, articles, c["items"])
        prompt = writer.build_prompt(c, articles) + writer.length_note(need, most)
        log(f"  length: {need}-{most} words for {source_chars} source characters")
        try:
            post, model = writer.call_gemini(prompt, models, log, system=system)
        except Exception as e:
            log(f"  writer error: {e}")
            log("  Gemini unavailable — stopping this run; the story will be retried next run")
            break
        err = writer.validate(post, categories, min_words=need)
        if "Devanagari" in err:
            log("  draft had Devanagari — asking for a Roman Hinglish rewrite")
            post, model2, err = _fix_script(post, models, system, categories)
            model = model2 or model
        if err.startswith("too thin"):
            post, model2, err = _expand(post, prompt, need, models, system, categories)
            model = model2 or model
        if not err:
            try:  # headline + facts against the source, before anything is published or shared
                editor_review(post, "\n\n".join(f"{i['title']}\n{i['summary']}\n{articles.get(i['link'], '')}"
                                               for i in c["items"][:4]), log)
            except Exception as e:
                log(f"  editor check error: {e}")
            try:
                proofread(post, log)
                post["proofread"] = True
            except Exception as e:
                log(f"  proofread error: {e}")
        record = {"tok": sorted(c["tok"]), "links": [i["link"] for i in c["items"]], "ts": int(time.time())}
        if err:
            log(f"  rejected ({kind}): {err}")
            seen.append({**record, "status": "rejected"})
            continue

        sensitive = verdict == "sensitive" or bool(post.get("sensitive")) \
            or safety.classify(post_text(post)) != "ok"
        prods = [] if sensitive else products.amazon_products(
            post.get("product_keywords", []), auto.get("amazon_tag", ""), log)

        now = datetime.now(IST)
        primary = c["items"][0]
        out = _record(post, kind, model, prods, sensitive, {"name": primary["source"], "url": primary["link"]},
                      [x for x in c["sources"] if x != primary["source"]])
        out.pop("words", None)
        slug = out["slug"] = unique_slug(out["slug"])
        if kind == "explainer":
            explainer_due = False
        if not sensitive and not safety.is_tragedy(core_text(out)):
            embeds = []
            for it in c["items"][:3]:
                for e in collect.EMBEDS.get(it["link"], []):
                    if e["url"] not in [x["url"] for x in embeds]:
                        embeds.append(e)
            if embeds:
                out["embeds"] = embeds[:2]
                log(f"  embeds: {', '.join(e['url'] for e in embeds[:2])}")
        if not safety.is_tragedy(core_text(out)):
            photo = images.find_photo(out["image_query"], log, title=out["title"], sensitive=sensitive,
                                      subject=out.get("photo_subjects") or out.get("photo_subject"), context=photo_context(out))
            if photo:
                out.update(photo)
                out["image_verified"] = True
            out["image_checked"] = True
        else:
            log("  image: tragedy-related story — headline card only")
        path = POSTS / f"{now:%Y-%m-%d-%H%M}-{slug}.json"
        path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        seen.append({**record, "status": "published", "slug": slug})
        published += 1
        new_slugs.append(slug)
        log(f"  PUBLISHED {kind}: {out['title']}  -> {path.name} (products: {len(prods)}, sensitive: {sensitive})")

    if held_back:
        log(f"held back {held_back} death/violence stories (need {tragedy_min}+ sources, max {tragedy_cap} a day)")
    SEEN.write_text(json.dumps(seen[-1500:], ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"done: {published} published, {tried} tried")
    out_file = os.environ.get("GITHUB_OUTPUT")
    if out_file:
        with open(out_file, "a", encoding="utf-8") as f:
            f.write(f"new_posts={' '.join(new_slugs)}\n")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
