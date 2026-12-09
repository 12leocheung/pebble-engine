"""Generate the Pebble application icon (assets/pebble.ico).

The mark matches the editor logo: a white stone split by a fracture, on a black
badge. Coordinates use the same 128-unit grid as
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

STONE = (
    (32, 39), (47, 28), (79, 26), (98, 36), (102, 58),
    (95, 79), (73, 96), (42, 94), (26, 75), (26, 51),
)
CRACK = ((81, 22), (61, 48), (71, 60), (57, 84), (62, 102))


def make_image(size: int = 1024) -> Image.Image:
    scale = size / 128
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def pts(points: tuple[tuple[float, float], ...]) -> list[tuple[int, int]]:
        return [(int(round(x * scale)), int(round(y * scale))) for x, y in points]

    draw.rounded_rectangle(
        (int(round(6 * scale)), int(round(6 * scale)), int(round(122 * scale)), int(round(122 * scale))),
        radius=int(round(30 * scale)),
        fill=BLACK,
    )
    draw.polygon(pts(STONE), fill=WHITE)
    draw.line(pts(CRACK), fill=BLACK, width=max(1, int(round(7 * scale))), joint="curve")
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
