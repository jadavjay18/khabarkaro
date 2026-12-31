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


GOLD = (245, 185, 66)
INK = (11, 12, 16)
SOFT = (200, 204, 212)


def _round_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    return m


def _spaced(d, xy, text, font, fill, spacing=3, anchor_right=False):
    w = sum(d.textlength(c, font=font) + spacing for c in text) - spacing
    x, y = xy
    if anchor_right:
        x -= w
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor="lm")
        x += d.textlength(c, font=font) + spacing
    return w


def _left_lines(d, lines, font, x, y, lh, base, hi):
    for ln in lines:
        xx = x
        for i, (w, h) in enumerate(ln):
            word = w + (" " if i < len(ln) - 1 else "")
            d.text((xx, y), word, font=font, fill=hi if h else base)
            xx += d.textlength(word, font=font)
        y += lh
    return y


def make_social_card(p, cfg, out_path):
    """Premium dark news card (our KhabarKaro brand): wordmark + category on top,
    big condensed headline (key words gold), rounded inset photo, one clean
    sentence, thin divider footer with 'link in bio' and the site."""
    out_path = Path(out_path)
    photo = p.get("image") or ""
    ct = _clean(p.get("card_title"))
    key = hashlib.md5(f"p2|{p['title']}|{ct}|{p.get('summary','')}|{photo}".encode()).hexdigest()[:10]
    stamp = out_path.with_suffix(".key")
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path

    # background: deep ink with a faint vertical glow
    img = Image.new("RGB", (W, H), INK)
    glow = Image.new("RGB", (W, H), (24, 26, 34))
    img.paste(glow, (0, 0), _gradient(H, 255, 0).resize((W, H)))
    d = ImageDraw.Draw(img)
    pad = 64
    maxw = W - 2 * pad

    # top row: wordmark (left), category (right)
    wf = _font("serif", 40)
    first_, second_ = cfg["name_first"], cfg["name_second"]
    d.text((pad, 74), first_, font=wf, fill=WHITE, anchor="lm")
    d.text((pad + d.textlength(first_, font=wf), 74), second_, font=wf, fill=BRAND, anchor="lm")
    cf = _f("Inter-Bold.ttf", 20)
    cw = _spaced(d, (W - pad, 74), p["cat"]["name"].upper(), cf, GOLD, 4, anchor_right=True)
    d.ellipse([W - pad - cw - 22, 68, W - pad - cw - 10, 80], fill=GOLD)
    d.line([(pad, 118), (W - pad, 118)], fill=(44, 47, 58), width=2)

    # headline
    if ct:
        words = [(w.upper(), h) for w, h in _parse_marked(ct)]
    else:
        hi = _highlight_words(p)
        words = [(w.upper(), re.sub(r"\W", "", w).lower() in hi) for w in _clean(p["title"]).split()]
    hf, hlines, hs = _fit(d, words, "Anton-Regular.ttf", (100, 92, 84, 76, 70, 64, 58, 52), maxw, 3)
    hlh = int(hs * 1.1)
    head_top = 150

    # detail sentence
    summ = _clean(p.get("summary"))
    sent = re.split(r"(?<=[.!?])\s", summ)[0] if summ else ""
    dfont = _f("Inter-Regular.ttf", 34)
    dwords = [(w, False) for w in sent.split()]
    all_d = _wrap_marked(d, dwords, dfont, maxw) if dwords else []
    dlines = all_d[:3]
    if len(all_d) > 3:
        last = dlines[-1]
        dlines[-1] = last[:-1] + [(last[-1][0].rstrip(".,") + "…", False)]
    dlh = 46

    footer_h = 110
    detail_h = len(dlines) * dlh + (40 if dlines else 0)
    photo_top = head_top + len(hlines) * hlh + 30
    photo_h = max(440, H - photo_top - detail_h - footer_h - 20)
    px, pw = 40, W - 80

    # headline draw
    _left_lines(d, hlines, hf, pad, head_top, hlh, WHITE, GOLD)

    # photo (rounded, inset)
    bg = None
    if photo:
        try:
            bg = _cover(_load_photo(photo), pw, photo_h, focal.focal(photo) or focal.DEFAULT)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    got_photo = bg is not None
    if bg is None:
        color = _hex(p["cat"]["color"])
        bg = Image.new("RGB", (pw, photo_h), tuple(int(v * 0.45) for v in color))
        td = ImageDraw.Draw(bg)
        for i in range(-photo_h, pw, 120):
            td.line([(i, photo_h), (i + photo_h, 0)], fill=tuple(int(v * 0.55) for v in color), width=40)
    img.paste(bg, (px, photo_top), _round_mask(pw, photo_h, 28))
    d = ImageDraw.Draw(img)
    if got_photo:
        name, lic = _credit_parts(p)
        if name or lic:
            crf = _f("Inter-Regular.ttf", 18)
            tail = (" · " + lic) if lic else ""
            while name and d.textlength("Photo: " + name + tail, font=crf) > pw - 60 and len(name) > 6:
                name = name[:-3].rstrip() + "…"
            credit = ("Photo: " + name + tail) if name else ("Photo" + tail)
            tw = d.textlength(credit, font=crf)
            x1, y1 = px + pw - 18, photo_top + photo_h - 18
            d.rounded_rectangle([x1 - tw - 22, y1 - 30, x1, y1], radius=15, fill=(0, 0, 0))
            d.text((x1 - 11, y1 - 15), credit, font=crf, fill=(220, 223, 230), anchor="rm")

    # detail
    if dlines:
        y = photo_top + photo_h + 34
        d.rectangle([pad, y + 8, pad + 6, y + len(dlines) * dlh - 12], fill=GOLD)
        _left_lines(d, dlines, dfont, pad + 26, y, dlh, SOFT, SOFT)

    # footer
    fy = H - 58
    d.line([(pad, fy - 40), (W - pad, fy - 40)], fill=(44, 47, 58), width=2)
    ff = _f("Inter-Bold.ttf", 24)
    d.text((pad, fy), "Poori khabar: link in bio", font=ff, fill=GOLD, anchor="lm")
    d.text((W - pad, fy), cfg["base_url"].split("//", 1)[-1].strip("/"), font=_f("Inter-Regular.ttf", 22),
           fill=(150, 156, 168), anchor="rm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=92)
    stamp.write_text(key)
    return out_path
