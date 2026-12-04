"""Turn a story cluster into a Hinglish KhabarKaro post using Google Gemini."""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM = """Tum KhabarKaro ke news writer ho. KhabarKaro ek Hinglish (Roman script mein Hindi + English) news website hai.

STRICT RULES:
1. Sirf neeche diye gaye SOURCE MATERIAL ke facts use karo. Koi naya number, naam, quote, date ya claim mat banao. Agar koi detail source mein nahi hai, to mat likho.
2. Apne shabdon mein likho. Source ke sentences copy mat karo. Kisi bhi source se 10 shabdon se lamba direct quote mat do.
3. Bhasha: aasaan, conversational Hinglish, Roman script only (Devanagari nahi). Technical/proper nouns English mein hi rakho.
4. Tone neutral rakho. Koi political opinion, side lena, ya sensational/clickbait headline nahi.
5. Agar source material kam hai, aapas mein contradict karta hai, ya story sensitive hai (communal, sexual violence, suicide, minors, ongoing court case ka faisla), to "skip": true do.
6. Headline 70-100 characters, informative, clickbait nahi.
7. Headline aur summary mein koi bhi aarop (blame) jise doosra paksh nakaar raha ho ya jo abhi saabit nahi hua, use FACT ki tarah mat likho. "X ne Y par aarop lagaya", "X ka daawa" jaisa attribution do, aur inkaar ho to woh bhi likho.

Output sirf JSON, is shape mein:
{
  "skip": false,
  "skip_reason": "",
  "title": "Hinglish headline",
  "summary": "1-2 line Hinglish saar (max 200 chars)",
  "category": "india|world|tech|business|sports|entertainment|auto|viral",
  "key_points": ["3-4 chhote points"],
  "body": ["3-5 paragraphs, har ek 2-4 sentences"],
  "why_it_matters": "2-3 sentences: aam padhne wale par iska kya asar",
  "slug_en": "short-english-url-words-5-to-8",
  "sensitive": false,
  "image_query": "2-4 English words, stock photo search ke liye. PEHLA shabd main subject ho (jo photo mein saaf dikhna chahiye), phir 1-2 detail words: jaise 'motorcycle factory', 'cricket stadium', 'smartphone camera', 'medicine tablets'. Common cheez ya jagah chuno jo stock photo sites par aasani se mile. Kisi asli insaan ka naam, brand ya logo NAHI.",
  "product_keywords": ["0-3 Amazon India search phrases jo is khabar se seedhe jude ho, warna empty list"]
}

product_keywords rules: zyada-tar khabron mein 2-3 aise products do jo reader ko is khabar se naturally yaad aayein aur Amazon India par milte hon. Examples: phone launch -> wahi phone + phone cover; cricket/chess/sports -> us khel ka saaman (cricket bat, chess board set); budget/tax/market news -> personal finance books; travel/weather -> umbrella, travel bag; movie/OTT -> streaming device; car/bike launch -> car accessories, helmet; temple/festival -> pooja items. Brand ka naam tabhi do jab khabar usi brand ki ho. Sirf death, disaster, crime, war, accident, communal ya serious politics wali khabar mein empty list aur "sensitive": true."""


def build_prompt(cluster, articles):
    parts = [f"CATEGORY HINT: {cluster['cat_hint']}", f"SOURCES COVERING THIS: {', '.join(cluster['sources'])}", ""]
    for i, it in enumerate(cluster["items"][:6], 1):
        parts.append(f"--- SOURCE {i}: {it['source']}\nHEADLINE: {it['title']}\nRSS SUMMARY: {it['summary']}")
        if articles.get(it["link"]):
            parts.append(f"ARTICLE TEXT:\n{articles[it['link']]}")
        parts.append("")
    parts.append("Upar ke SOURCE MATERIAL se KhabarKaro post ka JSON banao.")
    return "\n".join(parts)


QUOTA_FILE = Path(__file__).resolve().parent / "state" / "gemini_quota.json"


def _quota_day():
    """Gemini free-tier daily quotas reset at midnight Pacific time."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


def _load_exhausted():
    try:
        data = json.loads(QUOTA_FILE.read_text(encoding="utf-8"))
        return set(data.get("models", [])) if data.get("day") == _quota_day() else set()
    except Exception:
        return set()


def _mark_exhausted(model):
    used = _load_exhausted() | {model}
    QUOTA_FILE.write_text(json.dumps({"day": _quota_day(), "models": sorted(used)}) + "\n", encoding="utf-8")


def call_gemini(prompt, models, log, attempts=2):
    """Try each model in order. Every request (even a failed one) counts against
    the free quota, so: at most `attempts` tries per model, and a model whose
    daily quota is used up (HTTP 429) is skipped until the quota resets."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY secret is not set")
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    exhausted = _load_exhausted()
    if exhausted:
        log(f"gemini: skipping models out of quota today: {', '.join(sorted(exhausted))}")
    last_err = None
    for model in models:
        if model in exhausted:
            continue
        for attempt in range(attempts):
            try:
                r = requests.post(API.format(model=model), headers={"x-goog-api-key": key}, json=body, timeout=120)
            except Exception as e:
                last_err = e
                log(f"gemini {model} attempt {attempt + 1}: network error {e}")
                time.sleep(10)
                continue
            if r.status_code == 200:
                try:
                    data = r.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(text), model
                except Exception as e:
                    last_err = e
                    log(f"gemini {model}: unreadable reply ({e}): {r.text[:300]}")
                    break
            detail = r.text[:400].replace("\n", " ")
            last_err = f"{r.status_code} {detail}"
            log(f"gemini {model} attempt {attempt + 1}: HTTP {r.status_code} {detail}")
            if r.status_code in (400, 401, 403):
                raise RuntimeError(f"Gemini rejected the request (check GEMINI_API_KEY): {last_err}")
            if r.status_code == 404:
                break  # model not available, try next
            if r.status_code == 429:
                if "quota" in r.text.lower() and "per day" in r.text.lower() or "PerDay" in r.text:
                    _mark_exhausted(model)
                    log(f"gemini {model}: daily quota used up — skipping it until the quota resets")
                else:
                    log(f"gemini {model}: rate limit hit — switching to next model")
                break
            if r.status_code in (500, 503, 504):
                if attempt + 1 < attempts:
                    time.sleep(20)
                continue
            break
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:80].strip("-") or "khabar"


def validate(post, categories):
    """Return an error string, or '' if the post is usable."""
    if post.get("skip"):
        return f"model skipped: {post.get('skip_reason', '')}"
    for f in ("title", "summary", "body", "key_points", "why_it_matters"):
        if not post.get(f):
            return f"missing field {f}"
    if post.get("category") not in categories:
        return f"bad category {post.get('category')}"
    if not (30 <= len(post["title"]) <= 140):
        return "title length out of range"
    if not isinstance(post["body"], list) or len(post["body"]) < 2:
        return "body too short"
    if sum(len(p) for p in post["body"]) < 400:
        return "body too thin"
    if re.search(r"[ऀ-ॿ]", json.dumps(post, ensure_ascii=False)):
        return "contains Devanagari (should be Roman Hinglish)"
    return ""
