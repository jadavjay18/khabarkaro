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


def make_social_card(p, cfg, out_path):
    out_path = Path(out_path)
    photo = p.get("image") or ""
    key = hashlib.md5(f"s7|{p['title']}|{p['cat']['name']}|{photo}|{p.get('summary', '')}".encode()).hexdigest()[:10]
    stamp = out_path.with_suffix(".key")
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path

    pad = 64
    color = _hex(p["cat"]["color"])
    bg = None
    if photo:
        try:
            src = _load_photo(photo)
            pos = focal.focal(photo) or focal.DEFAULT
            bg = _cover(src, W, H, pos)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    got_photo = bg is not None
    if bg is None:  # tragedy posts / download failed: brand colour with soft diagonal stripes
        bg = Image.new("RGB", (W, H), tuple(int(v * 0.55) for v in color))
        td = ImageDraw.Draw(bg)
        for i in range(-H, W, 110):
            td.line([(i, H), (i + H, 0)], fill=tuple(int(v * 0.65) for v in color), width=34)
    img = bg

    # measure the text block first, then lay the gradient to fit it
    d = ImageDraw.Draw(img)
    hi_words = _highlight_words(p)
    for size in (78, 72, 66, 60, 54, 48):
        hf = _font("serif", size)
        lines = _wrap(d, p["title"], hf, W - 2 * pad)
        if len(lines) <= 4:
            break
    lines = lines[:4]
    lh = int(size * 1.16)
    sf = _font("sans", 32, bold=False)
    hook = (p.get("summary") or "").strip()
    all_hook = _wrap(d, hook, sf, W - 2 * pad)
    hook_lines = all_hook[:2]
    if len(all_hook) > 2:
        hook_lines[-1] = hook_lines[-1].rstrip(".,;:") + "…"
    footer_h = 120
    block_h = 60 + len(lines) * lh + 26 + len(hook_lines) * 44 + footer_h
    grad_h = min(H, block_h + 380)
    img.paste(Image.new("RGB", (W, grad_h), NAVY), (0, H - grad_h), _gradient(grad_h, 0, 248))
    img.paste(Image.new("RGB", (W, 200), (0, 0, 0)), (0, 0), _gradient(200, 0, 140).transpose(Image.FLIP_TOP_BOTTOM))
    d = ImageDraw.Draw(img)

    # top bar: category chip (left), photo credit (right)
    chip_font = _font("sans", 30)
    chip = p["cat"]["name"].upper()
    cw = d.textlength(chip, font=chip_font)
    d.rounded_rectangle([pad, 52, pad + cw + 40, 104], radius=26, fill=color)
    d.text((pad + 20, 78), chip, font=chip_font, fill=WHITE, anchor="lm")
    if got_photo:
        name, lic = _credit_parts(p)
        if name or lic:
            cf = _font("sans", 20, bold=False)
            maxw = W - 2 * pad - cw - 60
            tail = (" · " + lic) if lic else ""
            while name and d.textlength("Photo: " + name + tail, font=cf) > maxw and len(name) > 6:
                name = name[:-2].rstrip() + "…" if not name.endswith("…") else name[:-3].rstrip() + "…"
            credit = ("Photo: " + name + tail) if name else ("Photo" + tail)
            d.text((W - pad, 78), credit, font=cf, fill=(226, 232, 240), anchor="rm")

    # headline (main name in orange)
    y = H - block_h
    d.rounded_rectangle([pad, y, pad + 84, y + 10], radius=5, fill=ORANGE)
    y += 40
    for ln in lines:
        x = pad
        words = ln.split(" ")
        for i, w in enumerate(words):
            word = w + (" " if i < len(words) - 1 else "")
            fill = ORANGE if re.sub(r"\W", "", w).lower() in hi_words else WHITE
            d.text((x, y), word, font=hf, fill=fill)
            x += d.textlength(word, font=hf)
        y += lh
    y += 22
    for hl in hook_lines:
        d.text((pad, y), hl, font=sf, fill=GREY)
        y += 44

    # footer
    fy = H - 60
    d.line([(pad, fy - 44), (W - pad, fy - 44)], fill=(51, 65, 85), width=2)
    wf = _font("serif", 46)
    first, second = cfg["name_first"], cfg["name_second"]
    d.text((pad, fy), first, font=wf, fill=WHITE, anchor="lm")
    d.text((pad + d.textlength(first, font=wf), fy), second, font=wf, fill=ORANGE, anchor="lm")
    d.text((W - pad, fy), cfg["base_url"].split("//", 1)[-1].strip("/"), font=_font("sans", 26, bold=False), fill=GREY, anchor="rm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
    stamp.write_text(key)
    return out_path
