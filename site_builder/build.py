"""KhabarKaro static site builder.

Reads config.json + content/posts/*.json + content/pages/*.json
and writes the full website into _site/.

Run:  python -m site_builder.build
"""
import html as html_lib
import json
import math
import re
import shutil
import time
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

try:
    from . import focal
except ImportError:
    import focal

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .cards import make_card, make_brand_images

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
TEMPLATES = Path(__file__).resolve().parent / "templates"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}$")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_date(s):
    # Accepts "2026-11-26" or full ISO "2026-11-26T10:30:00+05:30"
    if len(s) == 10:
        return datetime.fromisoformat(s + "T00:00:00+05:30")
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


REDIRECTS = []


def load_posts(cfg):
    cats = {c["slug"]: c for c in cfg["categories"]}
    posts = []
    for path in sorted((ROOT / "content" / "posts").glob("*.json")):
        try:
            p = load_json(path)
        except Exception as e:  # never let one bad file break the site
            print(f"SKIP {path.name}: invalid JSON ({e})")
            continue
        if p.get("draft"):
            continue
        if p.get("redirect_to"):  # merged duplicate: only a redirect stub is written
            REDIRECTS.append((p.get("slug", ""), p["redirect_to"]))
            continue
        slug = p.get("slug", "")
        if not SLUG_RE.match(slug) or p.get("category") not in cats or not p.get("title"):
            print(f"SKIP {path.name}: missing/invalid slug, title or category")
            continue
        d = parse_date(p["date"])
        body = p.get("body", [])
        sec_text = [par for sec in p.get("sections", []) for par in sec.get("paragraphs", [])]
        words = sum(len(x.split()) for x in body + sec_text) + len(" ".join(p.get("key_points", [])).split())
        for k in ("title", "summary"):  # some feeds/Gemini outputs carry &#x27; style entities
            if p.get(k):
                p[k] = html_lib.unescape(html_lib.unescape(p[k]))
        for pr in p.get("products", []):  # older posts stored names cut mid-word at 120 chars
            n = pr.get("name") or ""
            if len(n) >= 110 and not n.endswith("…"):
                pr["name"] = n[:100].rsplit(" ", 1)[0].rstrip(" ,-–(/|") + "…"
        by_asin = {pr.get("asin"): pr for pr in p.get("products", []) if pr.get("asin")}
        for sec in p.get("sections", []):
            sec["product"] = by_asin.get(sec.get("asin"))
        p["inline_asins"] = [s["asin"] for s in p.get("sections", []) if s.get("product")]
        p.update(
            cat=cats[p["category"]],
            dt=d,
            date_label=f"{d.day} {MONTHS[d.month - 1]} {d.year}",
            read_min=p.get("read_min") or max(1, math.ceil(words / 200)),
            url=f"/post/{slug}/",
            author=p.get("author", "KhabarKaro Desk"),
            products=p.get("products", []),
            sensitive=bool(p.get("sensitive")),
        )
        posts.append(p)
    posts.sort(key=lambda x: x["dt"], reverse=True)
    return posts


def jsonld(p, cfg):
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": p["title"][:110],
        "description": p.get("summary", ""),
        "datePublished": p["dt"].isoformat(),
        "dateModified": p["dt"].isoformat(),
        "inLanguage": cfg["language"],
        "mainEntityOfPage": cfg["base_url"] + p["url"],
        "author": {"@type": "Organization", "name": p["author"]},
        "publisher": {"@type": "Organization", "name": cfg["site_name"], "url": cfg["base_url"] + "/",
                      "logo": {"@type": "ImageObject", "url": cfg["base_url"] + "/assets/logo.png", "width": 600, "height": 60}},
    }
    if p.get("share_image"):
        data["image"] = [p["share_image"]]
    if p.get("type") in ("explainer", "guide", "evergreen"):
        data["@type"] = "Article"
    if p.get("updated"):
        data["dateModified"] = parse_date(p["updated"]).isoformat()
    graph = [data]
    if p.get("faq"):
        graph.append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
            for f in p["faq"] if f.get("q") and f.get("a")]})
    graph.append({"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": cfg["base_url"] + "/"},
        {"@type": "ListItem", "position": 2, "name": p["cat"]["name"], "item": f"{cfg['base_url']}/category/{p['cat']['slug']}/"},
        {"@type": "ListItem", "position": 3, "name": p["title"][:110]}]})
    ctx = data.pop("@context")
    data = {"@context": ctx, "@graph": graph}
    # escape "</" so the JSON can't close the <script> tag
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def para_html(text):
    """A paragraph, or a bullet list when its lines start with '- ' / '• '."""
    from markupsafe import Markup, escape as esc
    text = (text or "").strip()
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    items = [re.sub(r"^[-•*]\s+", "", l) for l in lines if re.match(r"^[-•*]\s+", l)]
    if items and len(items) == len(lines):
        return Markup("<ul class=\"blist\">" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>")
    if items:  # intro line + bullets
        intro = [l for l in lines if not re.match(r"^[-•*]\s+", l)]
        return Markup(f"<p>{esc(' '.join(intro))}</p><ul class=\"blist\">" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>")
    return Markup(f"<p>{esc(text)}</p>")


def meta_desc(text, limit=155):
    """Meta description within ~155 characters, cut at a word."""
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


CAT_DESC = {
    "india": "Desh ki badi khabrein — politics, sarkar ke faisle, courts aur aapke shehar ka haal, seedhi Hinglish mein samjhaya.",
    "world": "Duniya bhar ki zaroori khabrein — US, China, Middle East aur padosi desh — aur India par unka asar, aasaan Hinglish mein.",
    "tech": "Naye phones, apps, AI aur internet ki duniya ki khabrein — kya naya aaya, kaam ka hai ya nahi, Hinglish mein.",
    "business": "Share market, companies, paisa aur naukri ki khabrein — aapki jeb par kya asar, seedhe shabdon mein.",
    "sports": "Cricket, football aur baaki khel ki latest khabrein, match results aur players ki baat — Hinglish mein.",
    "entertainment": "Bollywood, OTT, TV aur celebs ki taaza khabrein — box office, nayi films aur reviews, Hinglish mein.",
    "auto": "Nayi cars, bikes aur EV ki khabrein — launch, features, service cost aur kharidne se pehle kya jaanein.",
    "viral": "Internet par jo chal raha hai — viral videos, trends aur dilchasp khabrein, sach aur context ke saath.",
    "guides": "Kharidne se pehle padhiye — mixer grinder se smartphone tak buying guides aur paisa bachane ki tips, Hinglish mein.",
}


def seo_title(title, site, limit=60):
    """<title> within ~60 chars: add the site name only when it fits, else cut at a word."""
    title = (title or "").strip()
    if len(title) + len(site) + 3 <= limit:
        return f"{title} | {site}"
    if len(title) <= limit:
        return title
    cut = title[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,:;—-")
    return cut


def sized(url, w):
    """Lighter image URL: Unsplash -> w px, auto WebP/AVIF, q70; Commons thumbs -> w px."""
    if not url:
        return url
    if "images.unsplash.com" in url:
        base, _, qs = url.partition("?")
        keep = [kv for kv in qs.split("&") if kv and kv.split("=")[0] not in ("w", "q", "fm", "auto", "fit", "crop")]
        return base + "?" + "&".join(keep + [f"w={w}", "q=70", "auto=format", "fit=crop"])
    if "wikimedia.org" in url and "/thumb/" in url:
        # Wikimedia only serves standard thumbnail widths (others give an error): snap up to the next one
        steps = [250, 330, 500, 960, 1280, 1920]
        w2 = next((x for x in steps if x >= w), 1920)
        return re.sub(r"/(\d+)px-", f"/{w2}px-", url)
    if "images.pexels.com" in url:
        base, _, _ = url.partition("?")
        return f"{base}?auto=compress&cs=tinysrgb&fit=crop&w={w}&h={int(w * 9 / 16)}"
    return url


def site_jsonld(cfg):
    """WebSite (with search box) + Organization for the homepage."""
    org = {"@type": "Organization", "@id": cfg["base_url"] + "/#org", "name": cfg["site_name"],
           "url": cfg["base_url"] + "/",
           "logo": {"@type": "ImageObject", "url": cfg["base_url"] + "/assets/logo.png", "width": 600, "height": 60},
           "sameAs": list(dict.fromkeys(u for u in ["https://t.me/" + cfg["telegram_channel"].lstrip("@") if cfg.get("telegram_channel") else None,
                                  cfg["super_deals_india"].get("website")] + list((cfg.get("social") or {}).values()) if u))}
    alt = [f"{cfg['name_first']} {cfg['name_second']}", f"{cfg['site_name']} Hinglish News"]
    org["alternateName"] = alt
    site = {"@type": "WebSite", "@id": cfg["base_url"] + "/#website", "name": cfg["site_name"], "alternateName": alt,
            "url": cfg["base_url"] + "/", "inLanguage": cfg["language"], "publisher": {"@id": cfg["base_url"] + "/#org"},
            "potentialAction": {"@type": "SearchAction",
                                "target": cfg["base_url"] + "/search/?q={search_term_string}",
                                "query-input": "required name=search_term_string"}}
    return json.dumps({"@context": "https://schema.org", "@graph": [site, org]}, ensure_ascii=False).replace("</", "<\\/")


def write(rel, html):
    path = OUT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


def build():
    cfg = load_json(ROOT / "config.json")
    base = cfg["base_path"].rstrip("/")
    posts = load_posts(cfg)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(ROOT / "assets", OUT / "assets")
    if (ROOT / "content" / "posts" / "img").exists():  # our own copies of photos (Pixabay etc.)
        shutil.copytree(ROOT / "content" / "posts" / "img", OUT / "img")
    (OUT / ".nojekyll").write_text("")
    if cfg.get("indexnow_key"):  # IndexNow (Bing, Yandex...) proves site ownership with this file
        (OUT / f"{cfg['indexnow_key']}.txt").write_text(cfg["indexnow_key"])
    for name in ("favicon.ico", "site.webmanifest"):  # Google search looks for /favicon.ico at the site root
        if (ROOT / "assets" / name).exists():
            shutil.copy(ROOT / "assets" / name, OUT / name)
    try:  # logo.png, og-default.png, apple-touch-icon.png — only if the designed ones are missing
        if not all((ROOT / "assets" / n).exists() for n in ("logo.png", "og-default.png", "apple-touch-icon.png")):
            make_brand_images(cfg, OUT / "assets")
    except Exception as e:
        print(f"brand images failed: {e}")

    # Portrait social cards (Instagram / Facebook) for posts from the last 3 days
    from datetime import datetime, timedelta, timezone
    from .social_card import make_social_card
    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    for p in posts:
        try:
            if datetime.fromisoformat(p["date"]) < cutoff:
                continue
            if not make_social_card(p, cfg, ROOT / ".card-cache" / "social" / f"{p['slug']}.jpg"):
                continue  # photo missing or would not load: no card, so nothing blank is shared
            (OUT / "social").mkdir(exist_ok=True)
            shutil.copy(ROOT / ".card-cache" / "social" / f"{p['slug']}.jpg", OUT / "social" / f"{p['slug']}.jpg")
        except Exception as e:
            print(f"social card failed for {p['slug']}: {e}")

    # Headline cards: share image for every post, picture when no photo
    for p in posts:
        try:
            make_card(p["title"], p["cat"]["name"], p["cat"]["color"], cfg["name_first"], cfg["name_second"],
                      ROOT / ".card-cache" / f"{p['slug']}.png")
            (OUT / "cards").mkdir(exist_ok=True)
            shutil.copy(ROOT / ".card-cache" / f"{p['slug']}.png", OUT / "cards" / f"{p['slug']}.png")
            card = f"{base}/cards/{p['slug']}.png"
            thumb_file = OUT / "cards" / f"{p['slug']}-t.webp"
            from PIL import Image
            with Image.open(ROOT / ".card-cache" / f"{p['slug']}.png") as im:
                im.convert("RGB").resize((480, 252)).save(thumb_file, "WEBP", quality=75)
            card_thumb = f"{base}/cards/{p['slug']}-t.webp"
        except Exception as e:
            print(f"card failed for {p['slug']}: {e}")
            card = card_thumb = None
        p["card"] = card
        if p.get("image"):  # Discover wants 1200px+ hero photos (Unsplash/Pexels resize on request)
            p["image"] = sized(p["image"], 1200 if ("unsplash.com" in p["image"] or "pexels.com" in p["image"]) else 960)
        for sec in p.get("sections", []):
            if sec.get("image"):
                sec["image"] = sized(sec["image"], 800)
        p["thumb"] = sized(p.get("image"), 480) if p.get("image") else (card_thumb or card)
        if p.get("image") and not p.get("image_product"):
            p["focal"] = focal.focal(sized(p["image"], 480))
            p["image_tall"] = focal.is_tall(sized(p["image"], 480))
        for sec in p.get("sections", []):
            if sec.get("image") and not sec.get("image_product"):
                sec["focal"] = focal.focal(sized(sec["image"], 480))
        p["share_image"] = (cfg["base_url"] + p["image"] if (p.get("image") or "").startswith("/") else p.get("image")) or (cfg["base_url"] + f"/cards/{p['slug']}.png" if card else None)

    focal.save()
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.globals["seo_title"] = seo_title
    env.globals["meta_desc"] = meta_desc
    env.globals["CAT_DESC"] = CAT_DESC
    env.globals["para_html"] = para_html
    guides = [p for p in posts if p.get("type") in ("evergreen", "guide")][:5]
    common = dict(cfg=cfg, base=base, year=datetime.now().year, build_id=int(time.time()), popular_guides=guides)

    # Homepage
    featured = posts[0] if posts else None
    trending = posts[1:5]
    latest = posts[5:17] if len(posts) > 5 else []
    cat_sections = []
    # Guides first: evergreen buying/how-to guides are the pages that earn
    cats_order = sorted(cfg["categories"], key=lambda c: c["slug"] != "guides")
    for c in cats_order:
        cp = [p for p in posts if p["category"] == c["slug"]][: cfg.get("posts_per_category_section", 3)]
        if cp:
            cat_sections.append({"cat": c, "posts": cp})
    write("index.html", env.get_template("index.html").render(
        **common, active="home", featured=featured, trending=trending, latest=latest, cat_sections=cat_sections, site_ld=site_jsonld(cfg)))

    # Posts
    tpl = env.get_template("post.html")
    stop = {"aur", "hai", "hain", "mein", "par", "ke", "ki", "ka", "ko", "se", "ne", "kya", "kaise", "ye", "yeh", "the",
            "and", "for", "with", "india", "best", "news", "naya", "nayi", "baad", "liye", "karein", "guide", "poori"}
    words = {id(r): {w for w in re.findall(r"[a-z0-9]{3,}", r["title"].lower())} - stop for r in posts}
    for p in posts:
        mine = words[id(p)]
        def score(r):
            return len(mine & words[id(r)]) * 3 + (2 if r["category"] == p["category"] else 0)
        ranked = sorted((r for r in posts if r is not p), key=lambda r: (score(r), r["date"]), reverse=True)
        related = ranked[:4]
        # 1-2 contextual links inside the article body (internal linking helps Google index and rank pages)
        p["body_links"] = [r for r in ranked if len(mine & words[id(r)]) >= 1][:2] or ranked[:1]
        p["jsonld"] = jsonld(p, cfg)
        write(f"post/{p['slug']}/index.html", tpl.render(**common, active=p["category"], p=p, related=related))

    # Categories
    tpl = env.get_template("category.html")
    per = cfg.get("posts_per_category_page", 24)
    cat_pages = []
    for c in cfg["categories"]:
        cp = [p for p in posts if p["category"] == c["slug"]]
        pages_n = max(1, math.ceil(len(cp) / per))
        for n in range(1, pages_n + 1):
            rel = f"category/{c['slug']}/" + (f"page/{n}/" if n > 1 else "")
            if n > 1:
                cat_pages.append((f"/{rel}", cp[(n - 1) * per]["dt"].date().isoformat()))
            write(rel + "index.html", tpl.render(**common, active=c["slug"], cat=c, posts=cp[(n - 1) * per:n * per],
                                                 total=len(cp), page_no=n, pages=pages_n))

    # Merged duplicates: static redirect stubs (GitHub Pages has no 301s); not in sitemap/feed/search
    for old_slug, new_slug in REDIRECTS:
        if SLUG_RE.match(old_slug) and SLUG_RE.match(new_slug):
            to = f"{cfg['base_url']}/post/{new_slug}/"
            write(f"post/{old_slug}/index.html",
                  f'<!DOCTYPE html><html lang="hi-Latn"><head><meta charset="utf-8"><title>Moved | {cfg["site_name"]}</title>'
                  f'<meta name="robots" content="noindex, follow"><link rel="canonical" href="{to}">'
                  f'<meta http-equiv="refresh" content="0; url={to}"><script>location.replace("{to}")</script></head>'
                  f'<body><p>Ye khabar ab yahan hai: <a href="{to}">{to}</a></p></body></html>')

    # Static pages
    tpl = env.get_template("page.html")
    pages = []
    for path in sorted((ROOT / "content" / "pages").glob("*.json")):
        pg = load_json(path)
        pg["html"] = pg["html"].replace("{{contact_email}}", cfg.get("contact_email", ""))
        if not pg.get("description"):  # unique meta description from the page's own first text
            txt = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", pg["html"]))).strip()
            pg["description"] = (txt[:150].rsplit(" ", 1)[0] + "…") if len(txt) > 155 else txt
        pages.append(pg)
        write(f"{pg['slug']}/index.html", tpl.render(**common, active=None, page=pg))

    # Search page + index
    write("search/index.html", env.get_template("search.html").render(**common, active=None))
    search_items = [
        {"title": p["title"], "summary": p.get("summary", ""), "cat": p["cat"]["name"],
         "color": p["cat"]["color"], "url": p["url"], "date": p["date_label"], "thumb": p.get("thumb")}
        for p in posts
    ]
    write("search.json", json.dumps(search_items, ensure_ascii=False))

    # 404
    write("404.html", env.get_template("page.html").render(
        **common, active=None,
        page={"title": "Page nahi mila", "slug": "404",
              "html": f'<p>Yeh page exist nahi karta. <a href="{base}/" style="color:var(--accent)">Homepage par jao →</a></p>'}))

    # RSS feed (latest 30)
    items = []
    for p in posts[:30]:
        link = cfg["base_url"] + p["url"]
        items.append(
            "<item>"
            f"<title>{escape(p['title'])}</title><link>{link}</link><guid>{link}</guid>"
            f"<pubDate>{format_datetime(p['dt'])}</pubDate>"
            f"<category>{escape(p['cat']['name'])}</category>"
            f"<description>{escape(p.get('summary', ''))}</description>"
            "</item>")
    write("feed.xml",
          '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
          f"<title>{escape(cfg['site_name'])}</title><link>{cfg['base_url']}/</link>"
          f"<description>{escape(cfg['description'])}</description><language>hi</language>"
          + "".join(items) + "</channel></rss>")

    # Sitemap (with last-changed dates) + Google News sitemap (posts of the last 2 days) + robots
    newest = posts[0]["dt"].date().isoformat() if posts else datetime.now().date().isoformat()
    entries = [("/", newest)] \
        + [(f"/category/{c['slug']}/", next((p["dt"].date().isoformat() for p in posts if p["category"] == c["slug"]), newest))
           for c in cfg["categories"]] \
        + cat_pages \
        + [(f"/{pg['slug']}/", None) for pg in pages] \
        + [(p["url"], (parse_date(p["updated"]) if p.get("updated") else p["dt"]).date().isoformat()) for p in posts]  # improved posts get re-crawled
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
          + "".join(f"<url><loc>{cfg['base_url']}{u}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>"
                    for u, d in entries) + "</urlset>")
    cutoff = datetime.now(timezone.utc).timestamp() - 2 * 86400
    news = [p for p in posts if p["dt"].timestamp() >= cutoff and p.get("type") != "evergreen"][:1000]
    write("news-sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
          + "".join(
              f"<url><loc>{cfg['base_url']}{p['url']}</loc><news:news><news:publication>"
              f"<news:name>{escape(cfg['site_name'])}</news:name><news:language>hi</news:language></news:publication>"
              f"<news:publication_date>{p['dt'].isoformat()}</news:publication_date>"
              f"<news:title>{escape(p['title'])}</news:title></news:news></url>"
              for p in news) + "</urlset>")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {cfg['base_url']}/sitemap.xml\n"
                        f"Sitemap: {cfg['base_url']}/news-sitemap.xml\n")

    print(f"Built {len(posts)} posts, {len(cfg['categories'])} categories, {len(pages)} pages -> {OUT}")


if __name__ == "__main__":
    build()
