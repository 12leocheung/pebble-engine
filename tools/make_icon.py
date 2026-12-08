"""Generate the Pebble application icon (assets/pebble.ico).

The mark matches the editor logo: a warm stone with two eyes and a smile.
Run from the project root:  python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "pebble.ico"


def make_image(size: int = 1024) -> Image.Image:
    scale = size / 1024
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def s(value: float) -> int:
        return int(round(value * scale))

    # Soft shadow under the stone.
    draw.ellipse((s(196), s(760), s(830), s(920)), fill=(0, 0, 0, 55))

    # Body.
    draw.rounded_rectangle(
        (s(176), s(150), s(848), s(824)),
        radius=s(190),
        fill=(238, 139, 74),
        outline=(196, 96, 42),
        width=s(14),
    )

    # Top highlight.
    draw.rounded_rectangle(
        (s(244), s(214), s(780), s(400)),
        radius=s(120),
        fill=(248, 176, 118),
    )

    # Eyes.
    draw.ellipse((s(330), s(392), s(462), s(560)), fill=(38, 31, 35))
    draw.ellipse((s(562), s(392), s(694), s(560)), fill=(38, 31, 35))
    draw.ellipse((s(366), s(418), s(410), s(466)), fill=(255, 255, 255))
    draw.ellipse((s(598), s(418), s(642), s(466)), fill=(255, 255, 255))

    # Smile.
    draw.arc(
        (s(356), s(496), s(668), s(708)),
        start=20,
        end=160,
        fill=(38, 31, 35),
        width=s(34),
    )

    # Cheeks.
    draw.ellipse((s(266), s(560), s(348), s(622)), fill=(226, 112, 74))
    draw.ellipse((s(676), s(560), s(758), s(622)), fill=(226, 112, 74))
    return image


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    image = make_image()
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    image.save(OUT, format="ICO", sizes=sizes)
    preview = ROOT / "assets" / "pebble_icon.png"
    image.resize((256, 256), Image.LANCZOS).save(preview, format="PNG")
    print(f"Wrote {OUT} and {preview}")


if __name__ == "__main__":
    main()
