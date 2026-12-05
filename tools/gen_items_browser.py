"""Batch-drive the open Gemini Edge tab to generate board item / generator art.

One prompt per item in a single chat so Nano Banana keeps the style
coherent. Gemini must already be in image mode with the right aspect ratio
(1:1 for single generators, 4:3 for item sheets).
Raw full-size downloads land in art_out/items_raw/<id>.png, then run
`python tools/process_items.py` to matte + resize into drawable-nodpi.

Usage:
  python -u tools/gen_items_browser.py 'gen_*'          # generators, 1 per image (1:1)
  python -u tools/gen_items_browser.py --sheets         # items, 12 per image (4:3)
  python -u tools/gen_items_browser.py --sheet-prompts  # print sheet prompts only
  python -u tools/gen_items_browser.py id1 'gen_*' ...  # subset (prefix* ok)

Run generators and items in SEPARATE chats — the pedestal style leaks
through chat context otherwise.
  python -u tools/gen_items_browser.py --list           # print prompts only

Distinctness rules baked into the prompts:
  * every generator stands on a round chunky pedestal in its family color
    (fruit = red, bakery = golden orange, drink = cyan, viet = jade green),
    items never have a pedestal -> generator vs item readable at a glance.
  * each family owns one palette + motif: fruit = whole fresh fruit, red/pink;
    bakery = golden baked goods, caramel/cream; drink = blue glassware;
    viet = banana leaf + chopsticks, green/red.
  * rare items get a golden aura, gem-like gloss and floating sparkles.
"""
import sys, time, os, glob, shutil, hashlib
import pyautogui, pyperclip
import win32gui, win32con
from PIL import ImageGrab

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
pyautogui.FAILSAFE = False

# Edge window titled "Google Gemini" — handle changes every time Edge restarts.
HWND = 0x308b0
# Maximized Edge on the 1920x1080 primary screen; chat column is centered.
CHAT = (560, 110, 1400, 900)      # region scanned for image bands
INPUT_POS = (900, 851)            # bottom input box
SCROLL_PT = (960, 500)
VIEWER_DL = (1697, 111)          # download icon in the image viewer
VIEWER_BACK = (50, 111)          # viewer back arrow
DL_DIR = os.path.expanduser("~/Downloads")
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "art_out", "items_raw")

STYLE = (", cute chunky mobile merge game icon, bold clean dark-brown "
         "outline, soft cel shading with glossy highlights, vibrant "
         "saturated colors, slight 3/4 front view, single object centered "
         "filling most of the frame, plain pure white background, no "
         "text, no letters, no numbers, no watermark, no ground shadow")

GEN_FX = {
    "fruit": ", standing on a thick round glossy cherry-red pedestal base, "
             "red and leaf-green color scheme",
    "bakery": ", standing on a thick round glossy golden-orange pedestal "
              "base, warm golden orange and cream color scheme",
    "drink": ", standing on a thick round glossy bright cyan pedestal base, "
             "cyan and sky-blue color scheme",
    "viet": ", standing on a thick round glossy jade-green pedestal base, "
            "jade green with red and yellow accents",
}

RARE_FX = (", RARE legendary treasure item: radiant golden aura glow "
           "behind it, thin shining gold rim light along the outline, "
           "jewel-like extra glossy shine, floating golden four-pointed "
           "sparkle stars around it, premium luxurious look")

# (id, subject, extra)
ITEMS = [
    # ---- generators: tier = same theme getting bigger and grander ----
    ("gen_fruit_1", "a small red wooden fruit crate overflowing with "
     "cherries, strawberries and apples, green leaves tucked in", GEN_FX["fruit"]),
    ("gen_fruit_2", "a cute wooden fruit cart on two wheels painted red, "
     "red-and-white striped canopy, piled high with red apples, "
     "strawberries and watermelons", GEN_FX["fruit"]),
    ("gen_fruit_3", "a cute rounded red delivery truck, its open cargo bed "
     "piled high with giant strawberries, watermelons and apples, side "
     "view", GEN_FX["fruit"]),
    ("gen_bakery_1", "a golden yellow pastry gift box with an orange "
     "ribbon, lid half open, croissants and bread rolls peeking out",
     GEN_FX["bakery"]),
    ("gen_bakery_2", "a cute round domed brick bread oven glowing warm "
     "orange inside, a golden loaf on a wooden peel in its mouth, a giant "
     "croissant ornament on top", GEN_FX["bakery"]),
    ("gen_bakery_3", "a cute small bakery building shaped like a giant "
     "golden bread loaf, chimney puffing cream-colored steam, round "
     "windows, croissant sign above the door", GEN_FX["bakery"]),
    ("gen_drink_1", "a cute cyan electric blender with a clear jug full of "
     "swirling blue drink and ice cubes", GEN_FX["drink"]),
    ("gen_drink_2", "a cute rounded sky-blue mini fridge with a glass door "
     "showing rows of colorful drink bottles, frosty ice on the top",
     GEN_FX["drink"]),
    ("gen_drink_3", "a cute compact cyan drink kiosk booth with a giant "
     "bubble tea cup sign on its roof, cups and bottles on the counter",
     GEN_FX["drink"]),
    ("gen_viet_1", "a small traditional Vietnamese clay charcoal stove "
     "with glowing red coals and a little clay cooking pot on top",
     GEN_FX["viet"]),
    ("gen_viet_2", "a big jade-green two-burner stove with a black wok on "
     "top, bright orange flames and steam rising", GEN_FX["viet"]),
    ("gen_viet_3", "a cute small Vietnamese restaurant building with a "
     "curved jade-green tiled roof and hanging red lanterns, yellow walls, "
     "steaming bowls on the window sill", GEN_FX["viet"]),

    # ---- fruit chain: whole fresh fruit, juicy reds/pinks/greens ----
    ("fruit_1", "a pair of glossy red cherries with a green stem and leaf", ""),
    ("fruit_2", "a fresh plump red strawberry with green leaves and tiny "
     "seeds", ""),
    ("fruit_3", "a round bright orange citrus fruit with a small green "
     "leaf", ""),
    ("fruit_4", "a shiny red apple with a brown stem and a green leaf", ""),
    ("fruit_5", "a bunch of glossy purple grapes with a green vine leaf", ""),
    ("fruit_6", "a juicy triangle slice of watermelon with red flesh, "
     "black seeds and green rind", ""),
    ("fruit_7", "a whole spiky golden yellow pineapple with a green crown "
     "of leaves", ""),
    ("fruit_8", "a round red ceramic plate piled with colorful fresh fruit "
     "pieces: strawberries, kiwi slices, orange wedges and grapes", ""),
    ("fruit_9", "a thick pink strawberry smoothie served inside a "
     "hollowed-out round watermelon half used as a bowl, whole "
     "strawberries and a mint leaf on top, pink straw", ""),
    ("fruit_10", "a round fruit tart completely covered with glossy "
     "strawberries, kiwi slices, blueberries and mango, the fruit fully "
     "dominates, red and multicolor", ""),
    ("fruit_11", "a spectacular tall cake shaped like a giant strawberry, "
     "glossy red glaze with seeds, crowned with fresh berries, cherries "
     "and green leaves, a red satin ribbon around its base", ""),

    # ---- bakery chain: golden brown / caramel / cream, no fresh fruit ----
    ("bakery_1", "a small bundle of golden wheat stalks tied with a brown "
     "twine bow", ""),
    ("bakery_2", "a loaf of fluffy white bread with a golden brown crust, "
     "one slice cut", ""),
    ("bakery_3", "a golden flaky buttery croissant", ""),
    ("bakery_4", "a round golden chocolate chip cookie", ""),
    ("bakery_5", "a donut with caramel glaze and colorful sprinkles", ""),
    ("bakery_6", "a cupcake with tall swirled vanilla buttercream "
     "frosting and caramel drizzle in a golden paper cup, no fruit", ""),
    ("bakery_7", "a tall stack of golden fluffy pancakes with dripping "
     "honey and a butter cube on top", ""),
    ("bakery_8", "a slice of layered chocolate and cream cake with "
     "chocolate drizzle, brown and cream tones only, no fruit", ""),
    ("bakery_9", "a round caramel cream birthday cake with lit colorful "
     "candles and cream swirls, golden caramel tones, no fruit", ""),
    ("bakery_10", "a majestic three-tier golden royal cake with a shiny "
     "golden crown topper, gold and cream frosting with caramel drip and "
     "pearl decorations, regal and elegant, no fruit", ""),

    # ---- drink chain: all in glassware/cups, cool blue/teal palette ----
    ("drink_1", "a clear glass of pure cool blue-tinted water with an ice "
     "cube and a sparkle", ""),
    ("drink_2", "a small cyan teacup of hot green tea on a blue saucer, "
     "steam swirls", ""),
    ("drink_3", "a glass bottle of fresh white milk with a blue cap and a "
     "blue label", ""),
    ("drink_4", "a blue ceramic mug of coffee latte with heart latte art "
     "and steam", ""),
    ("drink_5", "a tall clear cup of brown pearl milk tea with black boba "
     "pearls, a blue dome lid and a thick blue straw", ""),
    ("drink_6", "a tall glass of bright orange juice with ice, a blue "
     "striped straw and an orange slice on the rim", ""),
    ("drink_7", "a vivid blue tropical mocktail in a curvy glass with ice "
     "cubes, mint leaves and a small paper umbrella", ""),
    ("drink_8", "a fancy layered blue and purple party drink in a tall "
     "stemmed glass with a sparkler and confetti", ""),

    # ---- viet chain: banana leaf green + herbs + chopsticks ----
    ("viet_1", "a small blue-and-white ceramic bowl of steamed white rice "
     "with chopsticks, on a green banana leaf", ""),
    ("viet_2", "a Vietnamese banh mi baguette sandwich stuffed with fresh "
     "green herbs, cucumber and pork, crispy golden crust", ""),
    ("viet_3", "a steaming bowl of pho noodle soup with beef slices and "
     "green herbs, chopsticks resting on the bowl, green banana leaf "
     "underneath", ""),
    ("viet_4", "three fresh Vietnamese spring rolls with pink shrimp and "
     "green herbs on a green banana leaf, a small bowl of peanut dip", ""),
    ("viet_5", "a bowl of bun cha with grilled pork patties, white rice "
     "noodles and green herbs, chopsticks, banana leaf underneath", ""),
    ("viet_6", "a round woven bamboo tray holding a Vietnamese family meal "
     "of several small dishes, rice bowl, soup and greens, on banana "
     "leaves", ""),
    ("viet_7", "a grand festive Vietnamese feast table with a red "
     "tablecloth, a whole roast dish in the center, many small dishes, "
     "red lanterns and a golden trophy-like ornament", ""),

    # ---- rare chains: golden aura, gem gloss, sparkles ----
    ("rare_fruit_1", "a plump golden-yellow mango with a green leaf", RARE_FX),
    ("rare_fruit_2", "a heart-shaped glowing pink immortal peach with a "
     "green leaf", RARE_FX),
    ("rare_fruit_3", "a golden netted cantaloupe melon with a small golden "
     "crown on top", RARE_FX),
    ("rare_bakery_1", "a golden Portuguese egg tart with caramelized "
     "spots", RARE_FX),
    ("rare_bakery_2", "a golden honey waffle with dripping honey and a "
     "butter pat", RARE_FX),
    ("rare_bakery_3", "a wobbly caramel custard flan with glossy amber "
     "caramel sauce on a gold-rimmed plate", RARE_FX),
    ("rare_drink_1", "a ceramic bowl of frothy bright green matcha tea "
     "with a bamboo whisk", RARE_FX),
    ("rare_drink_2", "a crystal wine glass of red fruit sangria with "
     "orange slices and berries", RARE_FX),
    ("rare_drink_3", "a golden champagne bottle popping its cork with "
     "bubbly foam spraying out", RARE_FX),
    ("rare_viet_1", "a bowl of fiery red spicy noodle soup with red "
     "chillies and flames rising from it", RARE_FX),
    ("rare_viet_2", "two big grilled tiger prawns on a skewer, glossy "
     "orange shells with char marks", RARE_FX),
    ("rare_viet_3", "a bright red lobster with garlic butter sauce on a "
     "gold-rimmed plate", RARE_FX),
]


# Items are generated 12 per image (4 cols x 3 rows, Gemini aspect 4:3) to
# save prompts; generators stay one-per-image. process_items.py slices
# items_raw/<sheet>.png back into ids in reading order.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from process_items import SHEETS, SHEET_COLS, SHEET_ROWS  # noqa: E402

SHEET_STYLE = (", cute chunky mobile merge game icons, bold clean dark-brown "
               "outline, soft cel shading with glossy highlights, vibrant "
               "saturated colors, slight 3/4 front view, all icons drawn at "
               "the same scale in one consistent style, plain pure white "
               "background, no text, no letters, no numbers, no labels, no "
               "watermark, no ground shadow, no grid lines, no borders")


def sheet_prompt(ids):
    by_id = {i: (subj, extra) for i, subj, extra in ITEMS}
    rare = all(i.startswith("rare_") for i in ids)
    parts = [f"{n}) {by_id[i][0]}" for n, i in enumerate(ids, 1)]
    fx = RARE_FX.replace("RARE legendary treasure item", "every icon is a "
                         "RARE legendary treasure item") if rare else ""
    return ("Generate an image: a sprite sheet of 12 separate food game "
            f"icons arranged in a neat grid of {SHEET_COLS} columns and "
            f"{SHEET_ROWS} rows, evenly spaced with wide empty white gaps "
            "between icons, each icon centered in its own cell and never "
            "touching or overlapping another, no pedestal or base under any "
            "icon. In reading order, left to right then top to bottom: "
            + "; ".join(parts) + fx + SHEET_STYLE)


# Items must never inherit the generator pedestal from chat context.
ITEM_NEG = (", the item stands alone with no pedestal, no base, no "
            "platform, no stand under it")


def prompt_for(item_id, subj, extra):
    neg = "" if item_id.startswith("gen_") else ITEM_NEG
    return f"Generate an image: {subj}{extra}{neg}{STYLE}"


def activate():
    pyautogui.keyDown("alt"); pyautogui.keyUp("alt")
    win32gui.ShowWindow(HWND, win32con.SW_MAXIMIZE)
    time.sleep(0.3)
    try:
        win32gui.SetForegroundWindow(HWND)
    except Exception:
        pass
    time.sleep(0.4)


def send(text):
    activate()
    pyautogui.click(*INPUT_POS)
    time.sleep(0.5)
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "a"); time.sleep(0.15)
    pyautogui.hotkey("ctrl", "v"); time.sleep(0.5)
    pyautogui.press("enter")


def bottom_band():
    """Lowest tall bright rectangle in the chat column = newest image."""
    img = ImageGrab.grab(bbox=CHAT).convert("L")
    img = img.resize((img.width // 2, img.height // 2))
    W, H = img.size
    px = img.load()
    rows = [sum(1 for x in range(W) if px[x, y] > 200) for y in range(H)]
    bands, cur = [], []
    for y, c in enumerate(rows):
        if c > W * 0.10:
            cur.append(y)
        elif cur:
            bands.append(cur); cur = []
    if cur:
        bands.append(cur)
    bands = [b for b in bands if b[-1] - b[0] > 80]
    if not bands:
        return None
    b = max(bands, key=lambda bb: bb[-1])
    y0, y1 = b[0] * 2 + CHAT[1], b[-1] * 2 + CHAT[1]
    cols = [sum(1 for y in range(b[0], b[-1] + 1) if px[x, y] > 200) for x in range(W)]
    xs = [x for x, c in enumerate(cols) if c > (b[-1] - b[0]) * 0.3]
    if not xs:
        return None
    return xs[0] * 2 + CHAT[0], y0, xs[-1] * 2 + CHAT[0], y1


def band_sig(box):
    x0, y0, x1, y1 = box
    pad_x, pad_y = (x1 - x0) // 6, (y1 - y0) // 6
    crop = ImageGrab.grab(bbox=(x0 + pad_x, y0 + pad_y, x1 - pad_x, y1 - pad_y))
    return crop.resize((24, 24)).convert("L").tobytes()


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b))


def wait_new_image(seen_sigs, timeout=300):
    t0, same, last = time.time(), 0, None
    while time.time() - t0 < timeout:
        scroll_back_to_bottom(quick=True)
        box = bottom_band()
        if box:
            sig = band_sig(box)
            if all(_diff(sig, s) > 1500 for s in seen_sigs):
                same = same + 1 if last and _diff(sig, last) < 800 else 0
                last = sig
                if same >= 2:
                    return box, sig
            else:
                same = 0
        time.sleep(4)
    return None, None


def wait_dl(before, wait=120):
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(2)
        for f in glob.glob(DL_DIR + "/*.png"):
            if f not in before or os.path.getmtime(f) > before.get(f, 0):
                if time.time() - os.path.getmtime(f) > 2:
                    return f
    return None


def download(box, wait=120):
    """Click image -> Gemini full-screen viewer -> its download button
    (fixed top-right) -> wait for the file in ~/Downloads -> back arrow
    (Esc does not close the viewer)."""
    before = {f: os.path.getmtime(f) for f in glob.glob(DL_DIR + "/*")}
    activate()
    x0, y0, x1, y1 = box
    pyautogui.click((x0 + x1) // 2, (y0 + y1) // 2)
    time.sleep(2.0)
    pyautogui.click(*VIEWER_DL)
    f = wait_dl(before, wait)
    pyautogui.click(*VIEWER_BACK)
    time.sleep(1.5)
    return f


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def scroll_back_to_bottom(quick=False):
    if not quick:
        activate()
    pyautogui.moveTo(*SCROLL_PT)
    for _ in range(3 if quick else 30):
        pyautogui.scroll(-1500)
        time.sleep(0.1)
    time.sleep(0.6)


def batch_sheets(only):
    os.makedirs(OUT_DIR, exist_ok=True)
    scroll_back_to_bottom()
    prev = bottom_band()
    seen_sigs = [band_sig(prev)] if prev else []
    for sheet_id, ids in SHEETS:
        if only and sheet_id not in only:
            continue
        out = os.path.join(OUT_DIR, f"{sheet_id}.png")
        if os.path.exists(out):
            print(f"[skip] {sheet_id}")
            continue
        print(f"[gen ] {sheet_id}", flush=True)
        send(sheet_prompt(ids))
        time.sleep(8)
        box, sig = wait_new_image(seen_sigs)
        if not box:
            print(f"[fail] {sheet_id}: no new image", flush=True)
            continue
        seen_sigs.append(sig)
        f = download(box)
        if not f:
            print(f"[fail] {sheet_id}: dl timeout", flush=True)
            continue
        shutil.copy(f, out)
        print(f"[ ok ] {sheet_id} <- {os.path.basename(f)}", flush=True)
        time.sleep(2)
    print("DONE", flush=True)


def batch(only):
    os.makedirs(OUT_DIR, exist_ok=True)
    scroll_back_to_bottom()
    prev = bottom_band()
    seen_sigs = [band_sig(prev)] if prev else []
    seen_hashes = {md5(f) for f in glob.glob(os.path.join(OUT_DIR, "*.png"))}
    for item_id, subj, extra in ITEMS:
        if only and not any(item_id == o or (o.endswith("*") and item_id.startswith(o[:-1]))
                            for o in only):
            continue
        out = os.path.join(OUT_DIR, f"{item_id}.png")
        if os.path.exists(out):
            print(f"[skip] {item_id}")
            continue
        print(f"[gen ] {item_id}", flush=True)
        send(prompt_for(item_id, subj, extra))
        time.sleep(8)
        box, sig = wait_new_image(seen_sigs)
        if not box:
            print(f"[fail] {item_id}: no new image", flush=True)
            continue
        seen_sigs.append(sig)
        f = download(box)
        if not f:
            print(f"[fail] {item_id}: dl timeout", flush=True)
            continue
        h = md5(f)
        if h in seen_hashes:
            print(f"[fail] {item_id}: dup", flush=True)
            continue
        seen_hashes.add(h)
        shutil.copy(f, out)
        print(f"[ ok ] {item_id} <- {os.path.basename(f)}", flush=True)
        time.sleep(2)
    print("DONE", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--sheets":
        batch_sheets(set(args[1:]))
    elif args and args[0] == "--sheet-prompts":
        for sheet_id, ids in SHEETS:
            print(sheet_id, "|", sheet_prompt(ids), end="\n\n")
    elif args and args[0] == "--list":
        for item_id, subj, extra in ITEMS:
            print(item_id, "|", prompt_for(item_id, subj, extra))
    else:
        batch(set(args))
