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


YELLOW = (255, 201, 60)
BLACK = (10, 10, 12)


def make_social_card(p, cfg, out_path):
    """RVCJ-style news card: photo on top, big bold short line on black below
    (key words in yellow), thin brand-orange frame, KhabarKaro wordmark."""
    out_path = Path(out_path)
    photo = p.get("image") or ""
    ct = (p.get("card_title") or "").strip()
    key = hashlib.md5(f"r1|{p['title']}|{ct}|{p['cat']['name']}|{photo}".encode()).hexdigest()[:10]
    stamp = out_path.with_suffix(".key")
    if out_path.exists() and stamp.exists() and stamp.read_text() == key:
        return out_path

    frame, pad = 12, 60
    color = _hex(p["cat"]["color"])
    img = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(img)

    # text first (decides how tall the photo can be)
    if ct:
        words = _parse_marked(ct)
    else:
        hi = _highlight_words(p)
        words = [(w, re.sub(r"\W", "", w).lower() in hi) for w in p["title"].split()]
    for size in (96, 88, 80, 72, 66, 60, 54, 48):
        hf = _font("sans", size)
        lines = _wrap_marked(d, words, hf, W - 2 * pad)
        if len(lines) <= 4:
            break
    lines = lines[:4]
    lh = int(size * 1.18)
    footer_h = 110
    text_h = len(lines) * lh + 70
    photo_h = H - frame - footer_h - text_h
    photo_h = max(600, min(860, photo_h))

    bg = None
    if photo:
        try:
            src = _load_photo(photo)
            bg = _cover(src, W - 2 * frame, photo_h, focal.focal(photo) or focal.DEFAULT)
        except Exception as e:
            print(f"social card photo failed for {p['slug']}: {e}")
    got_photo = bg is not None
    if bg is None:  # tragedy / no photo: brand colour with soft stripes
        bg = Image.new("RGB", (W - 2 * frame, photo_h), tuple(int(v * 0.6) for v in color))
        td = ImageDraw.Draw(bg)
        for i in range(-photo_h, W, 110):
            td.line([(i, photo_h), (i + photo_h, 0)], fill=tuple(int(v * 0.7) for v in color), width=34)
    img.paste(bg, (frame, frame))
    # soft dark edge at photo bottom so it meets the black panel cleanly
    edge = 90
    img.paste(Image.new("RGB", (W - 2 * frame, edge), BLACK), (frame, frame + photo_h - edge), _gradient(edge, 0, 255).crop((0, 0, W - 2 * frame, edge)))
    d = ImageDraw.Draw(img)

    # chip + credit on the photo
    chip_font = _font("sans", 28)
    chip = p["cat"]["name"].upper()
    cw = d.textlength(chip, font=chip_font)
    d.rounded_rectangle([frame + 36, frame + 36, frame + 36 + cw + 36, frame + 84], radius=24, fill=color)
    d.text((frame + 54, frame + 60), chip, font=chip_font, fill=WHITE, anchor="lm")
    if got_photo:
        name, lic = _credit_parts(p)
        if name or lic:
            cf = _font("sans", 19, bold=False)
            tail = (" · " + lic) if lic else ""
            maxw = W - 2 * frame - 120
            while name and d.textlength("Photo: " + name + tail, font=cf) > maxw and len(name) > 6:
                name = name[:-3].rstrip() + "…"
            credit = ("Photo: " + name + tail) if name else ("Photo" + tail)
            tw = d.textlength(credit, font=cf)
            x1, y1 = W - frame - 20, frame + photo_h - 20
            d.rounded_rectangle([x1 - tw - 24, y1 - 32, x1, y1], radius=8, fill=(0, 0, 0))
            d.text((x1 - 12, y1 - 16), credit, font=cf, fill=(229, 231, 235), anchor="rm")

    # big line, centred, key words yellow
    y = frame + photo_h + 30
    for ln in lines:
        txt = " ".join(w for w, _ in ln)
        x = (W - d.textlength(txt, font=hf)) / 2
        for i, (w, hl) in enumerate(ln):
            word = w + (" " if i < len(ln) - 1 else "")
            d.text((x, y), word, font=hf, fill=YELLOW if hl else WHITE)
            x += d.textlength(word, font=hf)
        y += lh

    # footer
    fy = H - frame - 52
    wf = _font("serif", 44)
    first, second = cfg["name_first"], cfg["name_second"]
    d.text((pad, fy), first, font=wf, fill=WHITE, anchor="lm")
    d.text((pad + d.textlength(first, font=wf), fy), second, font=wf, fill=ORANGE, anchor="lm")
    d.text((W - pad, fy), cfg["base_url"].split("//", 1)[-1].strip("/"), font=_font("sans", 25, bold=False),
           fill=GREY, anchor="rm")

    # brand frame
    d.rectangle([0, 0, W - 1, H - 1], outline=ORANGE, width=frame)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
    stamp.write_text(key)
    return out_path
