"""Draw the integration icon: Creative's chevron-over-bar in a house, on Creative's orange.

uv run scripts/make_icon.py custom_components/creative_ble/brand
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

N = 2048  # draw big, downscale for antialiasing
out = Path(sys.argv[1])


def rounded(points, radius):
    """Polygon mask with rounded corners (blur + threshold)."""
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).polygon(points, fill=255)
    return m.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: 255 if v > 128 else 0)


s = N / 1024
P = lambda pts: [(x * s, y * s) for x, y in pts]

# House: roof apex, eaves, walls. Rounded corners.
house = rounded(P([(512, 70), (960, 470), (960, 950), (64, 950), (64, 470)]), 34 * s)

# Orange gradient like the Creative app icon, lighter at the top.
grad = Image.new("RGBA", (N, N))
top, bottom = (255, 160, 20), (240, 98, 0)
gd = ImageDraw.Draw(grad)
for y in range(N):
    t = y / (N - 1)
    gd.line(
        [(0, y), (N, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,)
    )

img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
img.paste(grad, (0, 0), house)

# White chevron (legs parallel, ~72 units thick), echoing the roof.
d = ImageDraw.Draw(img)
d.polygon(P([(512, 300), (316, 715), (396, 715), (512, 469), (628, 715), (708, 715)]), fill="white")

# The bar, as 7 segments: the GS5's lighting zones.
x0, x1, y0, y1, gap = 316, 708, 792, 836, 9
w = (x1 - x0 - gap * 6) / 7
for i in range(7):
    a = x0 + i * (w + gap)
    d.rounded_rectangle(P([(a, y0), (a + w, y1)]), radius=6 * s, fill="white")

# Brand images are trimmed: crop to the house, then centre it on a square canvas.
img = img.crop(img.getbbox())
side = max(img.size)
square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))

out.mkdir(parents=True, exist_ok=True)
for size, name in ((256, "icon.png"), (512, "icon@2x.png")):
    square.resize((size, size), Image.LANCZOS).save(out / name, optimize=True)
print("ok")
