"""Portrait social cards (1080x1350 JPEG) for Instagram / Facebook posts.

Full-bleed photo (face-aware crop) with a dark gradient; headline over the
gradient with the story's main name highlighted in orange, a one-line hook
from the summary, and the KhabarKaro wordmark. Photo credit on the image
(required for CC BY photos). Tragedy posts (no photo) get a brand-colour
background instead. Made only for recent posts; cached in .card-cache/social/.
"""
import hashlib
import io
import re
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from .cards import _font, _hex, _wrap
from . import focal

W, H = 1080, 1350
ROOT = Path(__file__).resolve().parent.parent
NAVY = (12, 17, 29)
ORANGE = (251, 146, 60)
WHITE = (255, 255, 255)
GREY = (203, 213, 225)


def _load_photo(url):
    if url.startswith("/"):
        return Image.open(ROOT / "content" / "posts" / url.lstrip("/")).convert("RGB")
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (KhabarKaro bot)"})
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def _cover(img, w, h, pos):
    try:
        fx, fy = (float(v.strip("%")) / 100 for v in pos.split())
    except Exception:
        fx, fy = 0.5, 0.35
    s = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x = round((img.width - w) * fx)
    y = round((img.height - h) * fy)
    return img.crop((x, y, x + w, y + h))


def _credit_parts(p):
    """(author, licence) — licence is never cut off (CC BY needs it in full)."""
    c = p.get("image_credit") or {}
    name, site = (c.get("name") or "").strip(), (c.get("site") or "").strip()
    lic = site.rsplit(",", 1)[-1].strip() if "," in site else site
    return name, lic


def _highlight_words(p):
    """Words of the story's main name (photo subject) to colour orange in the headline."""
    subj = p.get("photo_subject") or ""
    if isinstance(subj, list):
        subj = subj[0] if subj else ""
    subj = re.sub(r"\(.*?\)", "", subj).strip()
    title_words = {re.sub(r"\W", "", w).lower() for w in p["title"].split()}
    words = {w.lower() for w in re.findall(r"\w+", subj) if len(w) > 2}
    return words if words and words <= title_words else set()


def _gradient(h, top_alpha=0, bottom_alpha=250):
    g = Image.new("L", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        g.putpixel((0, y), int(top_alpha + (bottom_alpha - top_alpha) * (t ** 1.4)))
    return g.resize((W, h))


def _parse_marked(text):
    """'Akshay ne bola *Jackpot*' -> [(word, highlighted), ...]"""
    out, hl = [], False
    for tok in re.split(r"(\*)", text):
        if tok == "*":
            hl = not hl
            continue
        for w in tok.split():
            out.append((w, hl))
    return out


def _wrap_marked(d, words, font, max_w):
    lines, cur = [], []
    for w, hl in words:
        test = " ".join(x for x, _ in cur + [(w, hl)])
        if cur and d.textlength(test, font=font) > max_w:
            lines.append(cur)
            cur = [(w, hl)]
        else:
            cur.append((w, hl))
    if cur:
        lines.append(cur)
    return lines


FONTS = Path(__file__).resolve().parent / "fonts"
RED = (220, 38, 38)
DARK = (17, 17, 17)
BRAND = (249, 115, 22)


def _f(name, size):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTS / name), size)


def _clean(t):
    return (t or "").replace("₹", "Rs ").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').strip()


def _draw_lines(d, lines, font, y, lh, base, hi, W_):
    for ln in lines:
        txt = " ".join(w for w, _ in ln)
        x = (W_ - d.textlength(txt, font=font)) / 2
        for i, (w, h) in enumerate(ln):
            word = w + (" " if i < len(ln) - 1 else "")
            d.text((x, y), word, font=font, fill=hi if h else base)
            x += d.textlength(word, font=font)
        y += lh
    return y


def _fit(d, words, name, sizes, max_w, max_lines):
    for size in sizes:
        f = _f(name, size)
        lines = _wrap_marked(d, words, f, max_w)
        if len(lines) <= max_lines:
            return f, lines, size
    return f, lines[:max_lines], size


def make_social_card(p, cfg, out_path):
    """News card in the big Indian meme-news layout (our own KhabarKaro brand):
    orange top band + wordmark badge, BIG condensed uppercase headline (key words red),
    photo, detail line, black punch strip, orange footer with handle and site."""
    out_path = Path(out_path)
    photo = p.get("image") or ""
    ct = _clean(p.get("card_title"))
    key = hashlib.md5(f"r2|{p['title']}|{ct}|{p.get('summary','')}|{photo}".encode()).hexdigest()[:10]
    stamp = out_path.with_suffix(".key")
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path

    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    pad = 48
    maxw = W - 2 * pad

    # --- headline (top) ---
    if ct:
        words = [(w.upper(), h) for w, h in _parse_marked(ct)]
    else:
        hi = _highlight_words(p)
        words = [(w.upper(), re.sub(r"\W", "", w).lower() in hi) for w in _clean(p["title"]).split()]
    hf, hlines, hs = _fit(d, words, "Anton-Regular.ttf", (104, 96, 88, 80, 72, 66, 60, 54), maxw, 3)
    hlh = int(hs * 1.08)

    # --- detail (below photo): first sentence of the summary ---
    summ = _clean(p.get("summary"))
    first = re.split(r"(?<=[.!?])\s", summ)[0] if summ else ""
    dwords = [(w.upper(), False) for w in first.split()]
    df, dlines, ds = _fit(d, dwords, "Anton-Regular.ttf", (50, 46, 42, 38), maxw, 3) if dwords else (None, [], 0)
    if dwords and len(_wrap_marked(d, dwords, df, maxw)) > 3:
        last = dlines[-1]
        dlines[-1] = last[:-1] + [(last[-1][0].rstrip(".,") + "…", False)]
    dlh = int(ds * 1.12)

    # --- punch strip text ---
    impact = ""
    for ln in (p.get("why_it_matters") or "").splitlines():
        ln = re.sub(r"^[\-\*•\s]+", "", ln).strip()
        if ln:
            impact = _clean(ln)
            break
    strip = ("AAP PAR ASAR: " + impact.upper()) if impact and len(impact) <= 52 else "POORI KHABAR PADHO — LINK IN BIO"
    sf = _f("Anton-Regular.ttf", 40)
    while d.textlength(strip, font=sf) > maxw and sf.size > 26:
        sf = _f("Anton-Regular.ttf", sf.size - 2)

    band, badge_h, footer_h, strip_h = 64, 0, 56, 84
    head_top = band + 46
    head_h = len(hlines) * hlh
    detail_h = (len(dlines) * dlh + 36) if dlines else 0
    photo_top = head_top + head_h + 24
    photo_h = H - photo_top - detail_h - strip_h - footer_h - 10
    photo_h = max(420, photo_h)

    # top band + wordmark badge
    d.rectangle([0, 0, W, band], fill=BRAND)
    wf = _font("serif", 40)
    first_, second_ = cfg["name_first"], cfg["name_second"]
    bw = d.textlength(first_ + second_, font=wf) + 44
    bx = (W - bw) / 2
    d.rounded_rectangle([bx, band - 34, bx + bw, band + 30], radius=12, fill=WHITE, outline=BRAND, width=4)
    d.text((bx + 22, band - 2), first_, font=wf, fill=DARK, anchor="lm")
    d.text((bx + 22 + d.textlength(first_, font=wf), band - 2), second_, font=wf, fill=BRAND, anchor="lm")
    # category tag, small, top-left of headline area
    cf = _f("Inter-Bold.ttf", 20)
    cat = p["cat"]["name"].upper()
    d.text((pad - 8, band + 20), cat, font=cf, fill=_hex(p["cat"]["color"]), anchor="lm")

    # headline
    _draw_lines(d, hlines, hf, head_top, hlh, DARK, RED, W)

    # photo
    bg = None
    if photo:
        try:
            bg = _cover(_load_photo(photo), W, photo_h, focal.focal(photo) or focal.DEFAULT)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    got_photo = bg is not None
    if bg is None:
        color = _hex(p["cat"]["color"])
        bg = Image.new("RGB", (W, photo_h), tuple(int(v * 0.6) for v in color))
        td = ImageDraw.Draw(bg)
        for i in range(-photo_h, W, 110):
            td.line([(i, photo_h), (i + photo_h, 0)], fill=tuple(int(v * 0.7) for v in color), width=34)
    img.paste(bg, (0, photo_top))
    if got_photo:
        name, lic = _credit_parts(p)
        if name or lic:
            crf = _f("Inter-Regular.ttf", 18)
            tail = (" · " + lic) if lic else ""
            while name and d.textlength("Photo: " + name + tail, font=crf) > W - 80 and len(name) > 6:
                name = name[:-3].rstrip() + "…"
            credit = ("Photo: " + name + tail) if name else ("Photo" + tail)
            tw = d.textlength(credit, font=crf)
            x1, y1 = W - 14, photo_top + photo_h - 12
            d.rounded_rectangle([x1 - tw - 20, y1 - 28, x1, y1], radius=6, fill=(0, 0, 0))
            d.text((x1 - 10, y1 - 14), credit, font=crf, fill=(229, 231, 235), anchor="rm")

    # detail
    y = photo_top + photo_h + 18
    if dlines:
        _draw_lines(d, dlines, df, y, dlh, RED, RED, W)
        y += detail_h - 18

    # black punch strip
    sy = H - footer_h - strip_h
    d.rectangle([0, sy, W, sy + strip_h], fill=DARK)
    d.text((W / 2, sy + strip_h / 2), strip, font=sf, fill=WHITE, anchor="mm")

    # orange footer: handle + site
    fy = H - footer_h
    d.rectangle([0, fy, W, H], fill=BRAND)
    ff = _f("Inter-Bold.ttf", 24)
    ig = cfg.get("social", {}).get("Instagram", "").rstrip("/").rsplit("/", 1)[-1]
    d.text((pad, fy + footer_h / 2), ("@" + ig) if ig else "", font=ff, fill=WHITE, anchor="lm")
    d.text((W - pad, fy + footer_h / 2), cfg["base_url"].split("//", 1)[-1].strip("/"), font=ff, fill=WHITE, anchor="rm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
    stamp.write_text(key)
    return out_path
