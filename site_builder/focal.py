"""Smart crop for photos: find faces (or keep the upper-middle) and return a CSS
object-position, so 16:9 / 2:1 frames keep heads and the main subject in view.
The photo itself is not changed — only where the frame sits on it."""
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".card-cache" / "focal.json"
DEFAULT = "50% 35%"
_cache = None
_new = 0


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            _cache = {}
    return _cache


def save():
    if _cache is not None:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(_cache), encoding="utf-8")


MODEL = Path(__file__).resolve().parent / "face_yunet.onnx"  # OpenCV Zoo YuNet face detector (MIT)


def _faces(img):
    import cv2
    h, w = img.shape[:2]
    scale = 640 / max(h, w)
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
    sh, sw = small.shape[:2]
    det = cv2.FaceDetectorYN.create(str(MODEL), "", (sw, sh), score_threshold=0.75)
    _, faces = det.detect(small)
    if faces is None:
        return []
    k = 1 / scale if scale < 1 else 1
    return [(f[0] * k, f[1] * k, f[2] * k, f[3] * k) for f in faces]


def _detect(url):
    import cv2
    import numpy as np
    r = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0 (KhabarKaro bot)"})
    img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return DEFAULT
    h, w = img.shape[:2]
    _load()[url + "#ratio"] = round(w / h, 3)
    faces = _faces(img)
    if not faces:
        return DEFAULT
    big = max(f[2] * f[3] for f in faces)
    faces = [f for f in faces if f[2] * f[3] >= big * 0.25]  # ignore small background faces
    x0 = min(f[0] for f in faces); x1 = max(f[0] + f[2] for f in faces)
    y0 = min(f[1] for f in faces); y1 = max(f[1] + f[3] for f in faces)
    cx = (x0 + x1) / 2 / w
    cy = (y0 + y1) / 2 / h - 0.08  # keep the face in the upper part of the frame, head never cut
    clamp = lambda v: max(0, min(100, round(v * 100)))
    return f"{clamp(cx)}% {clamp(cy)}%"


def is_tall(url):
    """True for portrait / square-ish photos: they are shown whole (no heavy zoom-crop) in 16:9 frames."""
    r = _load().get(url + "#ratio")
    return bool(r) and r < 1.2


def focal(url, limit=150):
    """CSS object-position for this photo (cached; new photos analysed up to `limit` per build)."""
    global _new
    if not url or "media-amazon.com" in url:
        return None
    c = _load()
    if url in c and (url + "#ratio") in c:
        return c[url]
    if _new >= limit:
        return DEFAULT
    _new += 1
    try:
        c[url] = _detect(url)
    except Exception as e:
        print(f"focal: {url[:80]} -> {e}")
        return DEFAULT
    return c[url]
