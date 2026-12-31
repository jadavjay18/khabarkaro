"""Portrait social cards (1080x1350 JPEG) for Instagram / Facebook posts.

Top: the post's own photo (face-aware crop) with category chip and photo credit.
Bottom: dark panel with the Hinglish headline and the KhabarKaro wordmark.
Tragedy posts (no photo) get a plain brand-colour top instead of a photo.
Made only for recent posts; cached in .card-cache/social/.
"""
import hashlib
import io
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from .cards import _font, _hex, _wrap
from . import focal

W, H = 1080, 1350
PHOTO_H = 790
ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".card-cache" / "social"
NAVY = (17, 24, 39)
ORANGE = (251, 146, 60)


def _load_photo(url):
    if url.startswith("/"):
        path = ROOT / "content" / "posts" / url.lstrip("/")
        return Image.open(path).convert("RGB")
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (KhabarKaro bot)"})
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def _cover(img, w, h, pos):
    """Scale to cover w x h, cropping around the focal point ("x% y%")."""
    try:
        fx, fy = (float(v.strip("%")) / 100 for v in pos.split())
    except Exception:
        fx, fy = 0.5, 0.35
    s = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x = round((img.width - w) * fx)
    y = round((img.height - h) * fy)
    return img.crop((x, y, x + w, y + h))


def _credit_text(p):
    c = p.get("image_credit") or {}
    name = (c.get("name") or "").strip()
    site = (c.get("site") or "").strip()
    if not name and not site:
        return ""
    return "Photo: " + " / ".join(x for x in (name, site) if x)


def make_social_card(p, cfg, out_path):
    out_path = Path(out_path)
    photo = p.get("image") or ""
    key = hashlib.md5(f"s4|{p['title']}|{p['cat']['name']}|{photo}".encode()).hexdigest()[:10]
    stamp = out_path.with_suffix(".key")
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path

    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    pad = 64

    top = None
    if photo:
        try:
            src = _load_photo(photo)
            pos = focal.focal(photo) or focal.DEFAULT
            if src.width / src.height < 1.0:  # portrait photo: blurred fill behind the whole photo, no head cut
                bg = _cover(src, W, PHOTO_H, "50% 50%").filter(ImageFilter.GaussianBlur(28))
                fit = src.copy()
                fit.thumbnail((W, PHOTO_H), Image.LANCZOS)
                bg.paste(fit, ((W - fit.width) // 2, (PHOTO_H - fit.height) // 2))
                top = bg
            else:
                top = _cover(src, W, PHOTO_H, pos)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    got_photo = top is not None
    if top is None:  # no photo (tragedy posts) or download failed: brand colour block with soft pattern
        top = Image.new("RGB", (W, PHOTO_H), _hex(p["cat"]["color"]))
        td = ImageDraw.Draw(top)
        for i in range(-PHOTO_H, W, 90):
            td.line([(i, PHOTO_H), (i + PHOTO_H, 0)], fill=tuple(min(255, v + 14) for v in _hex(p["cat"]["color"])), width=28)
    img.paste(top, (0, 0))

    # fade from photo into the panel
    fade = Image.new("L", (1, 120))
    for yy in range(120):
        fade.putpixel((0, yy), int(255 * yy / 119))
    img.paste(Image.new("RGB", (W, 120), NAVY), (0, PHOTO_H - 120), fade.resize((W, 120)))

    # category chip
    chip_font = _font("sans", 30)
    chip = p["cat"]["name"].upper()
    cw = d.textlength(chip, font=chip_font)
    d.rounded_rectangle([pad, 56, pad + cw + 40, 110], radius=10, fill=_hex(p["cat"]["color"]))
    d.text((pad + 20, 83), chip, font=chip_font, fill=(255, 255, 255), anchor="lm")

    # photo credit (required for CC BY photos)
    credit = _credit_text(p) if got_photo else ""
    if credit:
        cf = _font("sans", 20, bold=False)
        while d.textlength(credit, font=cf) > W - 2 * pad and len(credit) > 20:
            credit = credit[:-2]
        tw = d.textlength(credit, font=cf)
        x1 = W - 24
        d.rounded_rectangle([x1 - tw - 24, 22, x1, 56], radius=8, fill=(0, 0, 0))
        d.text((x1 - 12, 39), credit, font=cf, fill=(229, 231, 235), anchor="rm")

    # headline
    for size in (70, 64, 58, 52, 46):
        hf = _font("serif", size)
        lines = _wrap(d, p["title"], hf, W - 2 * pad)
        if len(lines) <= 5:
            break
    lines = lines[:5]
    lh = int(size * 1.2)
    y = PHOTO_H - 30
    d.rectangle([pad, y - 22, pad + 90, y - 14], fill=ORANGE)
    for ln in lines:
        d.text((pad, y), ln, font=hf, fill=(255, 255, 255))
        y += lh

    # footer: wordmark + site
    fy = H - 62
    d.line([(pad, fy - 40), (W - pad, fy - 40)], fill=(55, 65, 81), width=2)
    wf = _font("serif", 44)
    first, second = cfg["name_first"], cfg["name_second"]
    d.text((pad, fy), first, font=wf, fill=(255, 255, 255), anchor="lm")
    d.text((pad + d.textlength(first, font=wf), fy), second, font=wf, fill=ORANGE, anchor="lm")
    sf = _font("sans", 26, bold=False)
    host = cfg["base_url"].split("//", 1)[-1].strip("/")
    d.text((W - pad, fy), host, font=sf, fill=(209, 213, 219), anchor="rm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=88)
    stamp.write_text(key)
    return out_path
