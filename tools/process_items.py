"""Post-process art_out/items_raw/<id>.png -> drawable-nodpi/<id>.png (256px).

Soft matte instead of a hard white flood: flood-fill from the border
through light pixels (the dark outline stops it), then inside that exterior
region un-mix white into alpha ("color to alpha").
Soft rare glows / sparkles fade out smoothly instead of leaving a white
fringe; the object itself (inside the outline) stays fully opaque.

Raw files: gen_*.png = one generator per image; sheet_*.png = 12 items in
a 4x3 grid (see SHEETS), sliced by snapping cuts to the emptiest lines.

Usage:
  python tools/process_items.py            # all raws
  python tools/process_items.py sheet_1 gen_fruit_2   # subset (raw names)
  python tools/process_items.py --sheet    # also write art_out/items_sheet.png
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "art_out" / "items_raw"
DST = ROOT / "app" / "src" / "main" / "res" / "drawable-nodpi"
SHEET = ROOT / "art_out" / "items_sheet.png"
WORK = 640      # matte at this size (BFS speed), then downscale
SIZE = 256
PAD = 8
SHEET_W = 1600   # sheets are matted at this width (4 cells of 400px)

# Item sheets: 12 icons per image in a 4x3 grid, reading order.
SHEETS = [
    ("sheet_1", [f"fruit_{i}" for i in range(1, 12)] + ["bakery_1"]),
    ("sheet_2", [f"bakery_{i}" for i in range(2, 11)] + [f"drink_{i}" for i in range(1, 4)]),
    ("sheet_3", [f"drink_{i}" for i in range(4, 9)] + [f"viet_{i}" for i in range(1, 8)]),
    ("sheet_rare", [f"rare_{f}_{t}" for f in ("fruit", "bakery", "drink", "viet")
                    for t in (1, 2, 3)]),
]
SHEET_COLS, SHEET_ROWS = 4, 3
FLOOD_LUM = 150  # exterior flood passes pixels brighter than this
NOISE = 0.05     # background noise floor (alpha below this -> 0)


def matte(img: Image.Image) -> Image.Image:
    rgb = np.asarray(img.convert("RGB")).astype(np.float32)
    h, w = rgb.shape[:2]
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    passable = lum > FLOOD_LUM

    ext = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if passable[y, x] and not ext[y, x]:
                ext[y, x] = True; q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if passable[y, x] and not ext[y, x]:
                ext[y, x] = True; q.append((y, x))
    while q:
        y, x = q.popleft()
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < h and 0 <= nx < w and passable[ny, nx] and not ext[ny, nx]:
                ext[ny, nx] = True; q.append((ny, nx))

    # color-to-alpha against white: smallest alpha that explains the pixel
    # as some color composited over white. Gemini's background is ~250-255
    # noise, so ramp away a small floor instead of keying on the median.
    a = ((255.0 - rgb) / 255.0).max(axis=2)
    a = np.clip((a - NOISE) / (1.0 - NOISE), 0.0, 1.0)
    safe = np.maximum(a, 1e-3)[..., None]
    col = np.clip((rgb - 255.0 * (1.0 - safe)) / safe, 0, 255)

    alpha = np.where(ext, a, 1.0)
    out_rgb = np.where(ext[..., None], col, rgb)
    out = np.dstack([out_rgb, alpha * 255.0]).astype(np.uint8)
    return Image.fromarray(out)


def fit(img: Image.Image) -> Image.Image:
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if bbox:
        img = img.crop(bbox)
    inner = SIZE - 2 * PAD
    sc = min(inner / img.width, inner / img.height)
    img = img.resize((max(1, round(img.width * sc)), max(1, round(img.height * sc))),
                     Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.alpha_composite(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
    return canvas


def snap_cuts(profile: np.ndarray, n: int) -> list[int]:
    """n-1 cut positions near the even split, snapped to the emptiest
    line within +-1/4 cell (icons are never perfectly grid-aligned)."""
    size = len(profile)
    cell = size / n
    cuts = [0]
    for k in range(1, n):
        c = round(k * cell)
        lo, hi = max(cuts[-1] + 1, round(c - cell / 4)), min(size - 1, round(c + cell / 4))
        cuts.append(lo + int(np.argmin(profile[lo:hi + 1])))
    return cuts + [size]


def process_sheet(src: Path, ids: list[str]):
    img = Image.open(src).convert("RGB")
    img = img.resize((SHEET_W, round(img.height * SHEET_W / img.width)), Image.LANCZOS)
    m = matte(img)
    alpha = np.asarray(m.getchannel("A")).astype(np.float32) / 255.0
    ys = snap_cuts(alpha.sum(axis=1), SHEET_ROWS)
    for r in range(SHEET_ROWS):
        band = alpha[ys[r]:ys[r + 1]]
        xs = snap_cuts(band.sum(axis=0), SHEET_COLS)
        for c in range(SHEET_COLS):
            item_id = ids[r * SHEET_COLS + c]
            cell = m.crop((xs[c], ys[r], xs[c + 1], ys[r + 1]))
            fit(cell).save(DST / f"{item_id}.png", optimize=True)
            print("ok", item_id, "<-", src.stem)


def process(src: Path) -> Image.Image:
    img = Image.open(src).convert("RGB")
    img = img.resize((WORK, round(img.height * WORK / img.width)), Image.LANCZOS)
    out = fit(matte(img))
    out.save(DST / f"{src.stem}.png", optimize=True)
    return out


ROWS = [
    ("gen_fruit", 3), ("gen_bakery", 3), ("gen_drink", 3), ("gen_viet", 3),
    ("fruit", 11), ("bakery", 10), ("drink", 8), ("viet", 7),
    ("rare_fruit", 3), ("rare_bakery", 3), ("rare_drink", 3), ("rare_viet", 3),
]


def sheet():
    cell, label = 110, 90
    tile = (255, 246, 232)
    im = Image.new("RGB", (label + cell * 11, cell * len(ROWS)), (40, 40, 48))
    d = ImageDraw.Draw(im)
    for r, (prefix, n) in enumerate(ROWS):
        d.text((6, r * cell + cell // 2 - 6), prefix, fill=(240, 230, 120))
        for i in range(n):
            f = DST / f"{prefix}_{i + 1}.png"
            x, y = label + i * cell, r * cell
            d.rounded_rectangle((x + 4, y + 4, x + cell - 4, y + cell - 4), 14, fill=tile)
            if f.exists():
                spr = Image.open(f).convert("RGBA").resize((cell - 16, cell - 16), Image.LANCZOS)
                im.paste(spr, (x + 8, y + 8), spr)
    im.save(SHEET)
    print("sheet ->", SHEET)


def main():
    args = sys.argv[1:]
    want_sheet = "--sheet" in args
    ids = {a for a in args if not a.startswith("--")}
    sheets = dict(SHEETS)
    for f in sorted(RAW.glob("*.png")):
        if ids and f.stem not in ids:
            continue
        if f.stem in sheets:
            process_sheet(f, sheets[f.stem])
        elif f.stem.startswith("gen_"):
            process(f)
            print("ok", f.stem)
    if want_sheet:
        sheet()


if __name__ == "__main__":
    main()
