"""Generate the Pebble application icon (assets/pebble.ico).

The mark matches the editor logo: a white stone with a black rim and a black
geometric P cut into it. Coordinates use the same 128-unit grid as
``pebble.editor.icons.editor_logo`` and ``web/favicon.svg``.
Run from the project root:  python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "pebble.ico"

BLACK = (0, 0, 0, 255)
WHITE = (255, 255, 255, 255)


def make_image(size: int = 1024) -> Image.Image:
    scale = size / 128
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def s(value: float) -> int:
        return int(round(value * scale))

    def box(x1: float, y1: float, x2: float, y2: float) -> tuple[int, int, int, int]:
        return (s(x1), s(y1), s(x2), s(y2))

    # Stone body: white fill, black rim drawn inside the bounds.
    rim = s(5)
    x1, y1, x2, y2 = box(14.5, 18.5, 113.5, 109.5)
    inset = rim // 2
    radius = s(27.5)
    draw.rounded_rectangle(
        (x1 + inset, y1 + inset, x2 - inset, y2 - inset),
        radius=radius,
        fill=WHITE,
        outline=BLACK,
        width=rim,
    )

    # The P: stem plus a bowl, with the counter punched back to the stone white.
    draw.rectangle(box(36, 30, 51, 98), fill=BLACK)
    draw.rounded_rectangle(box(36, 30, 92, 78), radius=s(17), fill=BLACK)
    draw.rounded_rectangle(box(51, 45, 77, 63), radius=s(9), fill=WHITE)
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
