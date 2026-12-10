"""Draw the integration icon (speech bubble with a question mark)."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "custom_components" / "voice_games" / "brand"
FONT = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"


def icon(size: int) -> Image.Image:
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        for x in range(size):
            k = (x + y) / (2 * size)
            px[x, y] = (int(255 * (1 - k) + 124 * k), int(94 * (1 - k) + 77 * k), int(58 * (1 - k) + 255 * k), 255)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=int(56 * s), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([int(40 * s), int(44 * s), int(216 * s), int(180 * s)], radius=int(40 * s), fill="white")
    d.polygon([(int(80 * s), int(170 * s)), (int(72 * s), int(222 * s)), (int(124 * s), int(176 * s))], fill="white")
    font = ImageFont.truetype(FONT, int(120 * s))
    d.text((int(128 * s), int(112 * s)), "?", font=font, fill=(124, 77, 255, 255), anchor="mm")
    for cx, cy in ((190, 66), (66, 66)):
        r = int(9 * s)
        d.ellipse([int(cx * s) - r, int(cy * s) - r, int(cx * s) + r, int(cy * s) + r], fill=(255, 94, 58, 255))
    return img


OUT.mkdir(parents=True, exist_ok=True)
icon(256).save(OUT / "icon.png")
icon(512).save(OUT / "icon@2x.png")
print("ok")
