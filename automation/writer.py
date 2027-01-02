"""Turn a story cluster into a Hinglish KhabarKaro post using Google Gemini."""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

RULES = """Tum KhabarKaro ke senior writer ho. KhabarKaro ek Hinglish (Roman script mein Hindi + English) news aur explainer website hai.

STRICT RULES:
1. Facts sirf neeche diye SOURCE MATERIAL se. Koi naya number, naam, quote, date ya claim mat banao. Jo source mein nahi hai, woh mat likho.
2. Apne shabdon mein likho, source ke sentences copy nahi. Kisi source se 10 shabdon se lamba direct quote nahi.
3. Bhasha: aasaan, conversational Hinglish, Roman script only (Devanagari nahi). Technical/proper nouns English mein.
4. Tone neutral. Koi political opinion ya side lena nahi. Sensational/clickbait headline nahi.
5. Source kam ho, aapas mein contradict kare, ya story sensitive ho (communal, sexual violence, suicide, minors, court case ka faisla) to "skip": true.
6. Headline 60-100 characters, informative.
7. Jo aarop/daawa saabit nahi hua, use fact ki tarah mat likho: "X ne aarop lagaya", "X ka daawa" likho, inkaar ho to woh bhi.
8. Padding nahi: har paragraph mein reader ke liye kuch naya ho (context, asar, aage kya). Ek hi baat dohrao mat.
9. FAQ ke sawaal woh ho jo log Google par sach mein poochte hain; jawab sirf source material se, 1-3 sentences.


LIKHNE KA ANDAAZ (sabse zaroori — post insaan ki likhi lage, template jaisi nahi):
A. Pehli 1-2 line mein sabse badi baat + reader ke liye uska matlab. "...ka intezar kiya ja raha hai" jaisi feeki shuruaat NAHI.
B. Bol-chaal ki Hinglish, jaise dost WhatsApp par samjhata hai. Sarkari/kitaabi Hindi NAHI: "aayojit, vishesh, aashwasan, pradarshan, silsile, sammanit, uparokt, tatha, evam, hetu, dwara, sankalan, kadam uthaya, aatmanirbhar (galat jagah), flashpoint" ki jagah "hoga, khaas, bharosa diya, khel/performance, isi wajah se, izzat di, aur, ke liye, ne".
C. Chhote paragraph: 1-3 sentence. Beech-beech mein ek line ka zor wala paragraph bhi chalega. Har section ek jaisa na dikhe.
D. Har daave ke saath number, naam ya example (source se). "Kaafi badha" nahi, "12% badha".
D2. English shabd ka Hindi anuvaad karke bracket mein English mat do ("khud se sankalan (cognizance)" galat); seedha woh shabd likho jo log bolte hain ("khud notice liya").
E. Jahan list banti ho (steps, features, kaun khele, kya check karein, fayde-nuksaan) wahan BULLET LIST do: us paragraph string ko "- " se shuru hone wali alag-alag lines mein likho, jaise "- Pehli baat\n- Doosri baat". Har post mein kam se kam ek bullet list ho, lekin poori post list na ho.
F. Headline mein EK main baat (3 khabrein ek saath nahi). Clickbait nahi, par seedhi aur dilchasp.
G. Filler shabd nahi: "bada khulasa", "ahem bhumika", "gaur karna zaroori", "is lekh mein hum jaanenge", "aaiye jaante hain", "nishkarsh".
G2. Spelling dhyan se: Hinglish shabd sahi likho (rokne, karega, hoga), headline dobara padh kar check karo.
H. Aakhri section ek kaam ki baat ya agle kadam par khatam ho, summary dohra kar nahi.

Output sirf JSON, is shape mein:
{
  "skip": false,
  "skip_reason": "",
  "title": "Hinglish headline",
  "card_title": "Instagram/Facebook card ke liye 4-9 shabd ki chatpati, bolchaal wali Hinglish headline (RVCJ jaisi) jo sach ho aur khabar se mel khaye — jhooth ya clickbait nahi; 1-2 sabse zaroori shabd *asterisk* mein (jaise 'Akshay ne Twinkle ko bola *Jackpot*'). Maut/haadsa/tragedy wali khabar mein seedhi samvedansheel bhasha, koi mazaak ya emoji nahi.",
  "summary": "1-2 line saar (max 200 chars)",
  "category": "india|world|tech|business|sports|entertainment|auto|viral",
  "key_points": ["3-4 chhote points"],
  "sections": [{"heading": "chhota Hinglish subheading", "paragraphs": ["2-4 sentences", "..."]}],
  "why_it_matters": "'Aap par kya asar' box: 2-3 seedhe bullet ('- ' se shuru, '\\n' se alag) ki aam reader ki jeb, kaam, safar ya rozmarra par kya farq padega; source mein asar na ho to khali string",
  "faq": [{"q": "sawaal?", "a": "jawab"}],
  "slug_en": "short-english-url-words-5-to-8",
  "sensitive": false,
  "image_query": "2-4 English words, stock photo search: PEHLA shabd main subject (jaise 'motorcycle factory', 'cricket stadium', 'smartphone camera'). Kisi asli insaan ka naam, brand ya logo NAHI.",
  "photo_subject": "Khabar ka asli subject jiski REAL photo Wikipedia/Wikimedia Commons par mil sake, uska exact English Wikipedia article title, naam doosre mashhoor insaan se milta ho to bracket ke saath jaise 'Imran Khan (actor)' (company ho to poora naam: 'Meta Platforms', 'Apple Inc.', 'Tata Motors'; ek shabd ka gol-mol naam nahi). Khabar kisi khaas insaan ke baare mein ho (player, actor, neta, CEO) to PEHLE us insaan ka poora naam (jaise 'Ishan Kishan', 'Narendra Modi'); warna jagah, building, sanstha, company, product ya jaanwar (jaise 'Bombay Stock Exchange', 'Parliament of India', 'Cheetah'). 1-4 English words. Na ho to khali.",
  "photo_subjects": ["2-3 exact English Wikipedia article titles, sabse specific pehle: (1) khabar ka main insaan ya company/app/sanstha, (2) doosra juda insaan/cheez, (3) AAKHRI hamesha woh jagah ya sanstha jahan khabar hui (jaise 'Parliament of India', 'Supreme Court of India', 'Mumbai', 'United States Capitol', 'Wankhede Stadium') — jiski photo pakka mile"],
  "product_keywords": ["0-3 Amazon India search phrases jo is post se seedhe jude ho"]
}

product_keywords: zyada-tar posts mein 2-3 aise products jo reader ko naturally yaad aayein (phone launch -> wahi phone + cover; sports -> us khel ka saaman; finance -> personal finance books; movie/OTT -> streaming device; car/bike -> accessories, helmet). Brand tabhi jab post usi brand ki ho. Product seedha post ke topic se juda ho aur reader use sach mein khareedna chahe: koi random movie DVD/CD nahi, kisi neta/celebrity/vivad se judi book nahi. Shaq ho to empty list. Sirf death, disaster, crime, war, accident, caste, religion, communal, politics ya kisi vivad wali story mein empty list aur "sensitive": true."""

LESSONS = Path(__file__).resolve().parent / "lessons.json"


def lessons(*groups):
    """Rules learned from past mistakes (automation/lessons.json), as bullet lines."""
    try:
        data = json.loads(LESSONS.read_text(encoding="utf-8"))
    except Exception:
        return ""
    return "\n".join(f"- {x}" for g in groups for x in data.get(g, []))


def length_for(kind, articles, items):
    """(min, max) words for a post: a story with little material stays short instead of repeating itself."""
    texts = sorted((len(t) for t in articles.values()), reverse=True) or [sum(len(i["summary"]) for i in items)]
    words = (texts[0] + 0.35 * sum(texts[1:])) / 6  # other outlets mostly repeat the same facts
    low, high = (350, 600) if kind == "explainer" else (180, 450)
    need = int(max(low, min(high, words * 0.45)))
    return need, int(need * 1.6)


def length_note(need, most):
    return (f"\n\nLAMBAI: {need} se {most} shabd. Yeh source ke maal ke hisaab se hai: isse zyada mat kheencho, aur koi baat "
            "do baar mat likho.\n\nPICHHLI GALTIYAN, DOBARA NAHI:\n" + lessons("headline", "body"))


NEWS_SYSTEM = RULES + """

POST TYPE: NEWS. 2-4 sections, utne hi jitna source mein maal ho (lambai neeche LAMBAI mein di hai): (1) kya hua - poori detail, (2) background - yeh kyun ho raha hai, (3) asar, (4) aage kya. Jis hisse ke liye source mein naya maal na ho, woh section mat banao. faq: 0-3 sawaal, sirf woh jinka jawab article mein pehle nahi aaya; warna khali list."""

EXPLAINER_SYSTEM = RULES + """

POST TYPE: EXPLAINER. Is khabar ke peeche ka topic samjhao, jaise ek dost samjhata hai: "X kya hai, kaise kaam karta hai, aap par kya asar". 3-5 sections (lambai neeche LAMBAI mein di hai). Headline "... kya hai?" ya "... samjhiye aasaan bhasha mein" jaisi ho, jo log Google par search karte hain. Aam, sab jaante hain aisi basic jaankari (jaise GST kya hai) likh sakte ho, par khabar ke specific numbers, naam aur dates sirf source se. faq: 0-3 sawaal, sirf woh jinka jawab article mein pehle nahi aaya. category wahi jo khabar ki ho."""

GUIDE_SYSTEM = """Tum KhabarKaro ke shopping guide writer ho. KhabarKaro Hinglish (Roman script) website hai.

STRICT RULES:
1. Product ki jaankari SIRF neeche diye PRODUCT DATA (title aur features) se. Koi spec, number, rating, price ya claim mat banao. Price bilkul mat likho.
2. Aasaan conversational Hinglish, Roman script only. Product names English mein.
3. Honest raho: har product kis ke liye theek hai aur kis ke liye nahi. Kisi ko "sabse best" tabhi bolo jab data se saaf ho.
4. Headline: "Best <product> India mein (<Month Year>): ..." jaisi, jo log Google par search karte hain. 60-100 characters.
5. "verdict" mein Seedha Faisla: 2-3 line mein saaf bolo kaunsa product kis tarah ke kharidaar ke liye (data ke hisaab se), aur kisko inme se koi nahi lena chahiye.


LIKHNE KA ANDAAZ (sabse zaroori — post insaan ki likhi lage, template jaisi nahi):
A. Pehli 1-2 line mein sabse badi baat + reader ke liye uska matlab. "...ka intezar kiya ja raha hai" jaisi feeki shuruaat NAHI.
B. Bol-chaal ki Hinglish, jaise dost WhatsApp par samjhata hai. Sarkari/kitaabi Hindi NAHI: "aayojit, vishesh, aashwasan, pradarshan, silsile, sammanit, uparokt, tatha, evam, hetu, dwara, sankalan, kadam uthaya, aatmanirbhar (galat jagah), flashpoint" ki jagah "hoga, khaas, bharosa diya, khel/performance, isi wajah se, izzat di, aur, ke liye, ne".
C. Chhote paragraph: 1-3 sentence. Beech-beech mein ek line ka zor wala paragraph bhi chalega. Har section ek jaisa na dikhe.
D. Har daave ke saath number, naam ya example (source se). "Kaafi badha" nahi, "12% badha".
E. Jahan list banti ho (steps, features, kaun khele, kya check karein, fayde-nuksaan) wahan BULLET LIST do: us paragraph string ko "- " se shuru hone wali alag-alag lines mein likho, jaise "- Pehli baat\n- Doosri baat". Har post mein kam se kam ek bullet list ho, lekin poori post list na ho.
F. Headline mein EK main baat (3 khabrein ek saath nahi). Clickbait nahi, par seedhi aur dilchasp.
G. Filler shabd nahi: "bada khulasa", "ahem bhumika", "gaur karna zaroori", "is lekh mein hum jaanenge", "aaiye jaante hain", "nishkarsh".
H. Aakhri section ek kaam ki baat ya agle kadam par khatam ho, summary dohra kar nahi.

Output sirf JSON:
{
  "skip": false, "skip_reason": "",
  "title": "...", "summary": "1-2 line (max 200 chars)", "category": "tech|auto|sports|entertainment|business|viral|india|world",
  "key_points": ["3-4 points: kya dhyan rakhein"],
  "sections": [
    {"heading": "Kharidne se pehle kya dekhein", "paragraphs": ["..."]},
    {"heading": "<product ka chhota naam>: kis ke liye best", "paragraphs": ["2-3 paragraphs: features (data se), kis ke liye theek, kis ke liye nahi"], "asin": "<us product ka ASIN>"}
  ],
  "verdict": "Seedha Faisla: 2-3 line",
  "why_it_matters": "2-3 sentences: sahi choice kaise karein",
  "faq": [{"q": "...", "a": "..."}],
  "slug_en": "best-...-india", "sensitive": false,
  "image_query": "2-3 English words, product ka generic photo (jaise 'wireless earbuds')",
  "product_keywords": []
}
Har diye gaye product ka ek section (asin ke saath), plus pehla "kya dekhein" section. Kul 800-1100 shabd. faq: 4 sawaal."""


LEGACY_SYSTEM = """Tum KhabarKaro ke news writer ho. KhabarKaro ek Hinglish (Roman script mein Hindi + English) news website hai.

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
  "card_title": "Instagram/Facebook card ke liye 4-9 shabd ki chatpati, bolchaal wali Hinglish headline (RVCJ jaisi) jo sach ho aur khabar se mel khaye — jhooth ya clickbait nahi; 1-2 sabse zaroori shabd *asterisk* mein (jaise 'Akshay ne Twinkle ko bola *Jackpot*'). Maut/haadsa/tragedy wali khabar mein seedhi samvedansheel bhasha, koi mazaak ya emoji nahi.",
  "summary": "1-2 line Hinglish saar (max 200 chars)",
  "category": "india|world|tech|business|sports|entertainment|auto|viral",
  "key_points": ["3-4 chhote points"],
  "body": ["3-5 paragraphs, har ek 2-4 sentences"],
  "why_it_matters": "2-3 sentences: aam padhne wale par iska kya asar",
  "slug_en": "short-english-url-words-5-to-8",
  "sensitive": false,
  "image_query": "2-4 English words, stock photo search ke liye. PEHLA shabd main subject ho (jo photo mein saaf dikhna chahiye), phir 1-2 detail words: jaise 'motorcycle factory', 'cricket stadium', 'smartphone camera', 'medicine tablets'. Common cheez ya jagah chuno jo stock photo sites par aasani se mile. Kisi asli insaan ka naam, brand ya logo NAHI.",
  "photo_subject": "Khabar ka asli subject jiski REAL photo Wikipedia/Wikimedia Commons par mil sake, uska exact English Wikipedia article title (company ho to poora naam: 'Meta Platforms', 'Apple Inc.', 'Tata Motors'; ek shabd ka gol-mol naam nahi). Khabar kisi khaas insaan ke baare mein ho (player, actor, neta, CEO) to PEHLE us insaan ka poora naam (jaise 'Ishan Kishan', 'Narendra Modi'); warna jagah, building, sanstha, company, product ya jaanwar (jaise 'Bombay Stock Exchange', 'Parliament of India', 'Cheetah'). 1-4 English words. Na ho to khali.",
  "product_keywords": ["0-3 Amazon India search phrases jo is khabar se seedhe jude ho, warna empty list"]
}

product_keywords rules: zyada-tar khabron mein 2-3 aise products do jo reader ko is khabar se naturally yaad aayein aur Amazon India par milte hon. Examples: phone launch -> wahi phone + phone cover; cricket/chess/sports -> us khel ka saaman (cricket bat, chess board set); budget/tax/market news -> personal finance books; travel/weather -> umbrella, travel bag; movie/OTT -> streaming device; car/bike launch -> car accessories, helmet; temple/festival -> pooja items. Brand ka naam tabhi do jab khabar usi brand ki ho. Sirf death, disaster, crime, war, accident, communal ya serious politics wali khabar mein empty list aur "sensitive": true."""

# Production uses the long formats (approved 9 Dec 2026). LEGACY_SYSTEM kept for reference.
SYSTEM = NEWS_SYSTEM


def build_guide_prompt(topic, items):
    parts = [f"GUIDE TOPIC: {topic}", "", "PRODUCT DATA (Amazon India):"]
    for i, it in enumerate(items, 1):
        feats = "\n".join(f"  - {f}" for f in it.get("features", [])[:6])
        parts.append(f"--- PRODUCT {i}\nASIN: {it['asin']}\nTITLE: {it['name']}\nBRAND: {it.get('brand', '')}\nFEATURES:\n{feats}")
    parts.append("\nUpar ke PRODUCT DATA se buying guide ka JSON banao.")
    return "\n".join(parts)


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


HOWTO_SYSTEM = """Tum KhabarKaro ke evergreen guide writer ho. KhabarKaro aam Indian readers ke liye Hinglish (Roman script) website hai.
Tumhe ek "kaise karein / kaunsa lein / kya hai" type guide likhni hai jo saalon tak kaam aaye.

STRICT RULES:
1. Sirf Roman script Hinglish (Devanagari bilkul nahi). Aasaan, dostana bhasha, jaise ek samajhdaar dost samjha raha ho.
2. Kisi product ki keemat, price range, exact fees, interest rate, taarikh ya badalne wale sarkari niyam mat likho. Jahan niyam badal sakte hain wahan likho "official website/app par current jaankari check karein".
3. Koi brand ya model "sabse best" mat bolo; features aur zaroorat ke hisaab se chunne ka tareeka samjhao.
4. Galat ya bana hua fact mat likho. Pakka na ho to general baat likho.
5. Health, law ya investment par sirf general jaankari; zaroorat ho to expert/doctor/CA se poochne ko kaho.
6. Headline 50-100 characters, jo log Google par Hinglish mein search karte hain (jaise "... kaise chunein? ... — poori guide").
7. "verdict" mein Seedha Faisla: 2-3 line mein saaf jawab (jaise "2-3 logon ke liye 500-600W kaafi, badi family ya idli-dosa batter ke liye 750W copper motor"). Ek section "Aam galtiyan jo log karte hain" bullet list ke saath ho.


LIKHNE KA ANDAAZ (sabse zaroori — post insaan ki likhi lage, template jaisi nahi):
A. Pehli 1-2 line mein sabse badi baat + reader ke liye uska matlab. "...ka intezar kiya ja raha hai" jaisi feeki shuruaat NAHI.
B. Bol-chaal ki Hinglish, jaise dost WhatsApp par samjhata hai. Sarkari/kitaabi Hindi NAHI: "aayojit, vishesh, aashwasan, pradarshan, silsile, sammanit, uparokt, tatha, evam, hetu, dwara, sankalan, kadam uthaya, aatmanirbhar (galat jagah), flashpoint" ki jagah "hoga, khaas, bharosa diya, khel/performance, isi wajah se, izzat di, aur, ke liye, ne".
C. Chhote paragraph: 1-3 sentence. Beech-beech mein ek line ka zor wala paragraph bhi chalega. Har section ek jaisa na dikhe.
D. Har daave ke saath number, naam ya example (source se). "Kaafi badha" nahi, "12% badha".
E. Jahan list banti ho (steps, features, kaun khele, kya check karein, fayde-nuksaan) wahan BULLET LIST do: us paragraph string ko "- " se shuru hone wali alag-alag lines mein likho, jaise "- Pehli baat\n- Doosri baat". Har post mein kam se kam ek bullet list ho, lekin poori post list na ho.
F. Headline mein EK main baat (3 khabrein ek saath nahi). Clickbait nahi, par seedhi aur dilchasp.
G. Filler shabd nahi: "bada khulasa", "ahem bhumika", "gaur karna zaroori", "is lekh mein hum jaanenge", "aaiye jaante hain", "nishkarsh".
H. Aakhri section ek kaam ki baat ya agle kadam par khatam ho, summary dohra kar nahi.

Output sirf JSON:
{
  "skip": false, "skip_reason": "",
  "title": "...", "summary": "1-2 line (max 200 chars)", "category": "guides",
  "key_points": ["4 chhote points"],
  "sections": [
    {"heading": "...", "image_query": "2-3 English words, generic stock photo (jaise 'kitchen mixer')", "paragraphs": ["2-4 chhote paragraphs (ya ek bullet list), kul 130-180 words"]}
  ],
  "verdict": "Seedha Faisla: 2-3 line",
  "why_it_matters": "2-3 sentences",
  "faq": [{"q": "...", "a": "1-2 sentences"}],
  "slug_en": "hinglish-slug-from-title",
  "image_query": "2-3 English words for the main photo"
}
Exactly 5 sections aur 4 FAQ. Sections kul 700-900 shabd (550 se kam wali guide reject hoti hai)."""


def build_howto_prompt(topic):
    return f"GUIDE TOPIC: {topic['title']}\nYeh guide KhabarKaro ke 'Guides' section ke liye hai. Upar ke rules follow karke JSON do.\n\nPICHHLI GALTIYAN, DOBARA NAHI:\n" + lessons("headline", "body")


def call_gemini(prompt, models, log, attempts=2, system=None, _retry=True):
    """Try each model in order. Every request (even a failed one) counts against
    the free quota, so: at most `attempts` tries per model, and a model whose
    daily quota is used up (HTTP 429) is skipped until the quota resets."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY secret is not set")
    body = {
        "systemInstruction": {"parts": [{"text": system or SYSTEM}]},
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
                log(f"gemini {model} attempt {attempt + 1}: network error {e} - trying next model")
                break  # a timed-out model is usually overloaded: don't wait on it again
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
            if r.status_code == 503:
                break  # "high demand": the next model is faster than waiting
            if r.status_code in (500, 504):
                if attempt + 1 < attempts:
                    time.sleep(20)
                continue
            break
    if _retry and ("503" in str(last_err) or "timed out" in str(last_err).lower()):
        log("gemini: all models busy — waiting 45s and trying once more")
        time.sleep(45)
        return call_gemini(prompt, models, log, attempts, system, _retry=False)
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:80].strip("-") or "khabar"


def post_words(post):
    if post.get("sections"):
        return sum(len(par.split()) for sec in post["sections"] for par in sec.get("paragraphs", []))
    return sum(len(p.split()) for p in post.get("body", []))


def validate(post, categories, min_words=None):
    """Return an error string, or '' if the post is usable."""
    if post.get("skip"):
        return f"model skipped: {post.get('skip_reason', '')}"
    post["why_it_matters"] = post.get("why_it_matters") or ""  # optional: the prompt allows it to be empty
    for f in ("title", "summary", "key_points"):
        if not post.get(f):
            return f"missing field {f}"
    if not post.get("sections") and not post.get("body"):
        return "missing sections"
    if post.get("category") not in categories:
        return f"bad category {post.get('category')}"
    if not (30 <= len(post["title"]) <= 140):
        return "title length out of range"
    if min_words is None:  # legacy short-news format
        if post.get("body") and (not isinstance(post["body"], list) or len(post["body"]) < 2):
            return "body too short"
        if post.get("body") and sum(len(p) for p in post["body"]) < 400:
            return "body too thin"
    else:
        words = post_words(post)
        if words < min_words:
            return f"too thin ({words} words, need {min_words})"
    faq = post.get("faq") or []
    if not isinstance(faq, list) or any(not (isinstance(x, dict) and x.get("q") and x.get("a")) for x in faq):
        return "bad faq"
    if re.search(r"[ऀ-ॿ]", json.dumps(post, ensure_ascii=False)):
        return "contains Devanagari (should be Roman Hinglish)"
    return ""
