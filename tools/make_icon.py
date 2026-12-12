"""Render the app icon: a gold ledger with a rose bookmark, on nothing.

Sijil (سجل) is a register - a book things are written into and kept. The mark
is that book, face-on, with the ribbon that says "this page". The rail shows
the same PNG, so the window, the taskbar and the app agree on one mark.

There is no SVG rasteriser in the dependency set, so it is drawn with Pillow
primitives on a 1024px canvas and downsampled - which is also what gives the
anti-aliasing an .ico needs at 16px.

    uv run python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT_DIR = Path(__file__).resolve().parent.parent / "sijil" / "web"
SIZES = (16, 24, 32, 48, 64, 128, 256)
S = 1024                    # supersampled canvas; every constant below is in these units
SS = 4                      # ... which is 4x the 256px master

COVER_TOP, COVER_BOTTOM = (246, 214, 160), (201, 148, 84)   # the accent, lit from above
SPINE_TOP, SPINE_BOTTOM = (176, 124, 64), (132, 90, 44)
RULE = (118, 80, 40)
RIBBON_TOP, RIBBON_BOTTOM = (238, 98, 114), (184, 50, 72)   # --c-rose, deepened


def _ramp(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    """A vertical gradient the size of `size`."""
    w, h = size
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        col.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return col.resize((w, h), Image.Resampling.BICUBIC)


def _mask(size: int, draw_fn) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw_fn(ImageDraw.Draw(mask))
    return mask


def render(size: int = S) -> Image.Image:
    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # No tile behind the book. 2.2 sat it on a dark espresso square, which on
    # a light taskbar read as a black box; the book alone holds up on both.
    # The glyph lives in a 24-unit box, like the UI's SVG icons, scaled so
    # the book (and its ribbon) fill the canvas.
    u = size / 21.0
    mid_x, mid_y = 12.1, 12.0               # the middle of the book and ribbon

    def p(x: float, y: float) -> tuple[float, float]:
        return (size / 2 + (x - mid_x) * u, size / 2 + (y - mid_y) * u)

    left, top, right, bottom = 4.6, 2.6, 19.6, 21.4
    spine = 8.2

    # A soft shadow under the book, so it lifts off any background.
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([p(left + 0.3, top + 0.9), p(right + 0.3, bottom + 0.9)],
                                             radius=2.4 * u, fill=(0, 0, 0, 90))
    icon.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(size * 0.018)))

    # The cover, then the spine inside the same rounded outline.
    cover = _mask(size, lambda d: d.rounded_rectangle([p(left, top), p(right, bottom)], radius=2.4 * u, fill=255))
    icon.paste(_ramp((size, size), COVER_TOP, COVER_BOTTOM), (0, 0), cover)
    spine_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(spine_mask).rectangle([p(left, top), p(spine, bottom)], fill=255)
    spine_mask = Image.composite(spine_mask, Image.new("L", (size, size), 0), cover)
    icon.paste(_ramp((size, size), SPINE_TOP, SPINE_BOTTOM), (0, 0), spine_mask)

    draw = ImageDraw.Draw(icon)
    # The fold between spine and cover, and a lit edge along the cover's top.
    draw.line([p(spine, top + 0.2), p(spine, bottom - 0.2)], fill=(104, 70, 34, 255), width=round(0.55 * u))
    draw.line([p(spine + 0.9, top + 0.55), p(right - 1.4, top + 0.55)], fill=(255, 236, 200, 150), width=round(0.35 * u))

    # Three ruled lines - the register's entries.
    w = round(1.15 * u)
    for y, end in ((12.6, 17.2), (15.5, 17.2), (18.4, 14.6)):
        draw.line([p(10.6, y), p(end, y)], fill=RULE, width=w)
        for x in (10.6, end):                     # round caps
            cx, cy = p(x, y)
            draw.ellipse([cx - w / 2, cy - w / 2, cx + w / 2, cy + w / 2], fill=RULE)

    # The bookmark: out of the top edge, down over the cover, a notch at its foot.
    rx0, rx1, ry0, ry1, notch = 13.9, 17.0, top - 0.6, 10.4, 1.3
    ribbon_shape = [p(rx0, ry0), p(rx1, ry0), p(rx1, ry1), p((rx0 + rx1) / 2, ry1 - notch), p(rx0, ry1)]
    rshadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(rshadow).polygon([(x + 0.35 * u, y + 0.45 * u) for x, y in ribbon_shape], fill=(70, 40, 16, 120))
    icon.alpha_composite(rshadow.filter(ImageFilter.GaussianBlur(size * 0.006)))
    ribbon = _mask(size, lambda d: d.polygon(ribbon_shape, fill=255))
    icon.paste(_ramp((size, size), RIBBON_TOP, RIBBON_BOTTOM), (0, 0), ribbon)

    return icon


def main() -> None:
    master = render()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    png = OUT_DIR / "icon.png"
    master.resize((256, 256), Image.Resampling.LANCZOS).save(png)

    # Pillow can build every size itself, but hand-resizing with LANCZOS from
    # the 1024px master keeps the 16px entry legible instead of muddy.
    frames = [
        master.resize((s * SS, s * SS), Image.Resampling.LANCZOS)
              .resize((s, s), Image.Resampling.LANCZOS)
        for s in SIZES
    ]
    frames[-1].save(OUT_DIR / "icon.ico", format="ICO",
                    sizes=[(s, s) for s in SIZES], append_images=frames[:-1])

    print(f"wrote {png} and {OUT_DIR / 'icon.ico'}")


if __name__ == "__main__":
    main()
