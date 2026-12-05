#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Add a text or logo watermark: one corner/edge placement or tiled across the image, with opacity, margin and rotation.

Text is rendered with Pango (fontconfig font names, Pango markup with --markup) at
a height relative to the image's shorter side, so the mark looks the same on any
resolution. A logo keeps its own alpha and is sized relative to the image width.
The input is auto-rotated first so "south-east" means the corner you see.

Examples:
  python3 scripts/watermark.py photo.jpg --text "© ACME 2026"
  python3 scripts/watermark.py photo.jpg --text "© ACME" --gravity south-west --margin 24 --opacity 0.6
  python3 scripts/watermark.py photo.jpg --text DRAFT --tile --angle -30 --opacity 0.15 --size 0.08
  python3 scripts/watermark.py photo.jpg --logo logo.png --width 0.2 --gravity north-east -o out.webp
  python3 scripts/watermark.py photo.jpg --logo logo.png --tile --opacity 0.1
"""
import math
import os
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}


def build_parser():
    ap = C.Parser(prog="watermark.py", description=__doc__)
    ap.add_argument("input", help="image file")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="watermark text (plain; use --markup for Pango tags)")
    src.add_argument("--logo", help="image to overlay (PNG/SVG with alpha works best)")
    ap.add_argument("--gravity", default="south-east", choices=C.GRAVITIES, help="placement (default south-east)")
    ap.add_argument("--margin", type=int, help="pixels from the edge (default 3%% of the shorter side)")
    ap.add_argument("--opacity", type=float, default=0.7, help="0-1 (default 0.7)")
    ap.add_argument("--colour", "--color", dest="colour", default="#ffffff", help="text colour (default white)")
    ap.add_argument("--font", default="sans bold", help="fontconfig family/style, e.g. 'DejaVu Sans Bold' (default 'sans bold')")
    ap.add_argument("--fontfile", help="load this .ttf/.otf (also give its family name in --font)")
    ap.add_argument("--markup", action="store_true", help="--text already contains Pango markup")
    ap.add_argument("--size", type=float, default=0.05, help="text height as a fraction of the shorter side (default 0.05)")
    ap.add_argument("--width", type=float, default=0.2, help="logo width as a fraction of the image width (default 0.2)")
    ap.add_argument("--tile", action="store_true", help="repeat the mark over the whole image")
    ap.add_argument("--angle", type=float, default=0, help="rotate the mark, degrees")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality")
    ap.add_argument("-o", "--output", help="output file (default <name>_watermarked.<ext>)")
    C.add_common(ap)
    return ap


def text_mark(pyvips, text, height, colour, font, fontfile, markup):
    kw = {"font": f"{font} 100", "dpi": 72}           # ~100 px tall glyphs, then scaled to height
    if fontfile:
        kw["fontfile"] = fontfile
    mask = pyvips.Image.text(text if markup else escape(text), **kw)
    if mask.height > 0 and abs(height / mask.height - 1) > 0.01:
        mask = mask.resize(height / mask.height)
    ink = mask.new_from_image(colour[:3]).copy(interpretation="srgb")
    return ink.bandjoin(mask)


def with_opacity(mark, opacity):
    if not mark.hasalpha():
        mark = mark.addalpha()
    if opacity >= 1:
        return mark
    n = mark.bands
    return mark.extract_band(0, n=n - 1).bandjoin((mark.extract_band(n - 1) * opacity).cast("uchar"))


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if args.fontfile:
        C.in_path(args.fontfile)
        # Homebrew's Pango on macOS renders through CoreText, which silently ignores `fontfile`
        # (measured: a monospace file gave 127 px for "iiii" vs 536 px for "mmmm"); the fontconfig
        # backend honours it (379 vs 378). Must be set before the first text render.
        os.environ.setdefault("PANGOCAIRO_BACKEND", "fc")
    if args.text is not None and not args.text.strip():
        C.die("--text is empty", hint="give the text to draw, or use --logo")
    if not 0 < args.opacity <= 1:
        C.die("--opacity must be in (0, 1]")
    if args.margin is not None and args.margin < 0:
        C.die("--margin must be >= 0")
    if not math.isfinite(args.angle):
        C.die("--angle must be a finite number of degrees")
    if args.quality is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    if not 0 < args.size < 1 or not 0 < args.width <= 1:
        C.die("--size must be in (0, 1) and --width in (0, 1]")
    colour = C.parse_colour(args.colour)
    src = C.in_path(args.input)
    if args.logo:
        C.in_path(args.logo)
    out = C.out_path(args.output or C.default_output(src, "watermarked"))
    pyvips = C.vips()

    base = C.to_srgb(C.open_image(src).autorot())
    short = min(base.width, base.height)
    margin = args.margin if args.margin is not None else int(short * 0.03)
    if args.text is not None:
        mark = text_mark(pyvips, args.text, max(8, int(short * args.size)), colour, args.font, args.fontfile, args.markup)
    else:
        mark = C.to_srgb(C.thumbnail(args.logo, max(1, int(base.width * args.width)), height=10_000_000))
    mark = with_opacity(mark, args.opacity)
    if args.angle:
        mark = mark.rotate(args.angle, background=[0, 0, 0, 0])

    if args.tile:
        gap = max(mark.width, mark.height) // 2
        cell = mark.embed(gap // 2, gap // 2, mark.width + gap, mark.height + gap, background=[0, 0, 0, 0])
        layer = cell.replicate(base.width // cell.width + 1, base.height // cell.height + 1).crop(0, 0, base.width, base.height)
        result = base.composite2(layer, "over")
        placement = {"tile": True, "cell": [cell.width, cell.height]}
    else:
        if mark.width > base.width or mark.height > base.height:
            C.die("the watermark is larger than the image", hint="lower --size / --width")
        x, y = C.gravity_xy(args.gravity, base.width, base.height, mark.width, mark.height, margin)
        if x < 0 or y < 0 or x + mark.width > base.width or y + mark.height > base.height:
            C.die(f"--margin {margin} pushes the watermark outside the image", hint="lower --margin or --size")
        result = base.composite2(mark, "over", x=x, y=y)
        placement = {"tile": False, "left": x, "top": y, "width": mark.width, "height": mark.height}
    if not base.hasalpha() and result.hasalpha():
        result = result.flatten()                        # composite adds alpha; drop it again
    C.plan("watermark", **placement)
    C.save(result.cast("uchar"), out, quality=args.quality)
    return C.emit(watermark=placement)


if __name__ == "__main__":
    C.run(main)
