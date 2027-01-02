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
    """The photo, or an error. Commons originals are huge and get throttled, so a standard size is asked for."""
    import time
    if url.startswith("/"):
        return Image.open(ROOT / "content" / "posts" / url.lstrip("/")).convert("RGB")
    last = None
    for wait, ua in ((0, "KhabarKaro/1.0 (https://khabarkaro.superdealsind.com; support@superdealsind.com)"),
                     (5, "Mozilla/5.0 (compatible; KhabarKaroBot/1.0; +https://khabarkaro.superdealsind.com)"),
                     (20, "KhabarKaro/1.0 (https://khabarkaro.superdealsind.com; support@superdealsind.com)")):
        time.sleep(wait)
        try:
            r = requests.get(url, timeout=25, headers={"User-Agent": ua})
            r.raise_for_status()
            return Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception as e:
            last = e
    raise last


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


def _balanced(wrap, maxw):
    """Same number of lines but evenly filled, so no single word hangs alone on the last line."""
    lines, w = wrap(maxw), maxw
    while w > maxw * 0.55:
        w -= 20
        t = wrap(w)
        if len(t) > len(lines):
            break
        best = t
        lines = best
    return lines


def _boxed_lines(d, lines, font, size, y, lh):
    """Centred headline; the key words sit on a gold block with dark text."""
    space = d.textlength(" ", font=font)
    for ln in lines:
        widths = [d.textlength(w, font=font) for w, _ in ln]
        x = (W - sum(widths) - space * (len(ln) - 1)) / 2
        i = 0
        while i < len(ln):
            j = i
            while j < len(ln) and ln[j][1] == ln[i][1]:
                j += 1
            run = " ".join(w for w, _ in ln[i:j])
            rw = d.textlength(run, font=font)
            if ln[i][1]:
                d.rounded_rectangle([x - 12, y + size * 0.14, x + rw + 12, y + size * 1.36], radius=8, fill=GOLD)
            d.text((x, y), run, font=font, fill=INK if ln[i][1] else WHITE)
            x += rw + space
            i = j
        y += lh
    return y


def _plain_lines(d, text, font, maxw, limit):
    lines = _balanced(lambda w: _wrap(d, text, font, w), maxw)
    if len(lines) > limit:
        lines = lines[:limit]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    return lines


def make_social_card(p, cfg, out_path):
    """v6: big full-width photo that melts into ink, the whole story in the headline (key words on a gold block), one
    new fact, one punch line. Returns None when there is no usable photo: a blank card is never made.
    Only tragedy posts (no photo on purpose) get a plain text card."""
    from automation import safety
    out_path = Path(out_path)
    photo, sc = p.get("image") or "", p.get("social") or {}
    stamp = out_path.with_suffix(".key")
    if "media-amazon" in photo:  # Amazon product photos stay on the site; keep the card made at publish time, if any
        return out_path if out_path.exists() and stamp.exists() and stamp.read_text().startswith("6") else None
    title = _clean(sc.get("title") or p.get("card_title") or p["title"])
    detail = _clean(sc.get("detail") or re.split(r"(?<=[.!?])\s", p.get("summary") or "")[0])
    kicker = _clean(sc.get("kicker"))
    key = "6" + hashlib.md5(f"{title}|{detail}|{kicker}|{photo}".encode()).hexdigest()[:10]
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path
    tragedy = safety.is_tragedy(p["title"] + " " + (p.get("summary") or ""))
    src = None
    if photo:
        try:
            src = _load_photo(photo)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    if src is None and not tragedy:
        for old in (out_path, stamp):
            old.unlink(missing_ok=True)
        return None

    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)
    maxw = W - 2 * 56
    words = [(w.upper(), h) for w, h in _parse_marked(re.sub(r"\*\s*([,.!?])", r"\1*", title))]
    hf, hl, hs = _fit(d, words, "Anton-Regular.ttf", (94, 88, 82, 76, 70, 64, 58, 54), maxw, 3)
    hl = _balanced(lambda w: _wrap_marked(d, words, hf, w), maxw) if len(_wrap_marked(d, words, hf, maxw)) <= 3 else hl
    hlh = int(hs * 1.3)
    df = _f("Inter-Bold.ttf", 36)
    dl = _plain_lines(d, detail, df, maxw - 30, 3)
    kf = _f("Inter-Bold.ttf", 32)
    kl = _plain_lines(d, kicker, kf, maxw - 60, 1) if kicker else []
    block = len(hl) * hlh + 26 + len(dl) * 48 + (70 if kl else 0)
    foot = 84
    top = H - foot - block - 14

    if src is not None:
        ph = min(H, top + 130)  # the photo runs a little way behind the headline
        pos = focal.focal(photo) or focal.DEFAULT
        img.paste(_cover(src, W, ph, pos), (0, 0))
        fade = 330
        mask = Image.new("L", (1, fade))
        for y in range(fade):
            mask.putpixel((0, y), int(255 * min(1, (y / (fade * 0.72)) ** 1.5)))
        img.paste(Image.new("RGB", (W, fade), INK), (0, ph - fade), mask.resize((W, fade)))
        d = ImageDraw.Draw(img)
    else:
        top = (H - foot - block) // 2 + 20

    # brand (top left) and category (top right) on dark pills, readable on any photo
    wf = _font("serif", 36)
    a, b = cfg["name_first"], cfg["name_second"]
    wa, wb = d.textlength(a, font=wf), d.textlength(b, font=wf)
    d.rounded_rectangle([40, 40, 40 + wa + wb + 44, 104], radius=32, fill=INK)
    d.text((62, 72), a, font=wf, fill=WHITE, anchor="lm")
    d.text((62 + wa, 72), b, font=wf, fill=BRAND, anchor="lm")
    cf = _f("Inter-Bold.ttf", 22)
    cat = p["cat"]["name"].upper()
    cw = d.textlength(cat, font=cf)
    d.rounded_rectangle([W - 40 - cw - 40, 46, W - 40, 98], radius=26, fill=INK)
    d.text((W - 60, 72), cat, font=cf, fill=GOLD, anchor="rm")

    y = _boxed_lines(d, hl, hf, hs, top, hlh) + 26
    for ln in dl:
        d.text((W / 2, y + 20), ln, font=df, fill=(232, 235, 241), anchor="mm")
        y += 48
    if kl:
        d.text((W / 2, y + 36), kl[0], font=kf, fill=GOLD, anchor="mm")

    fy = H - 38
    d.line([(56, H - 76), (W - 56, H - 76)], fill=(44, 47, 58), width=2)
    d.text((56, fy), "@khabarkaronews", font=_f("Inter-Bold.ttf", 22), fill=SOFT, anchor="lm")
    if src is not None:
        name, lic = _credit_parts(p)
        crf = _f("Inter-Regular.ttf", 18)
        tail = (" · " + lic) if lic else ""
        while name and d.textlength("Photo: " + name + tail, font=crf) > 640 and len(name) > 6:
            name = name[:-3].rstrip("… ") + "…"
        if name or lic:
            d.text((W - 56, fy), "Photo: " + name + tail if name else "Photo" + tail, font=crf, fill=(150, 156, 168), anchor="rm")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=92)
    stamp.write_text(key)
    return out_path
