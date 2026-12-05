#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Fit an image into an exact WxH canvas with the CSS object-fit modes (cover, contain, blur backdrop, fill, inside), optionally trimming a flat border first.

cover fills the box and crops the excess (smart crop); with --no-upscale a source smaller
than the box is cropped to the box's aspect ratio at the largest size the source allows
(so the result keeps W:H but may be smaller than WxH); contain letterboxes onto a
colour or transparent canvas; blur letterboxes over a blurred, enlarged copy of the
image (social stories); fill stretches; inside only shrinks to fit, without padding.
--trim removes a flat border (vips find_trim) before fitting: the e-commerce
"product on a white square" recipe is --trim --mode contain --padding 0.08.

Examples:
  python3 scripts/fit.py photo.jpg 1200x630 --mode cover -o og.jpg
  python3 scripts/fit.py photo.jpg 1080x1080 --mode contain --background "#202020"
  python3 scripts/fit.py photo.jpg 1080x1920 --mode blur -o story.jpg
  python3 scripts/fit.py logo.png 512x512 --mode contain --background transparent -o icon.png
  python3 scripts/fit.py product.jpg 1000x1000 --trim --mode contain --padding 0.08
  python3 scripts/fit.py photo.jpg 300x200 --mode fill
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}
MODES = ["cover", "contain", "blur", "fill", "inside"]
CROPS = ["attention", "entropy", "centre", "low", "high"]


def build_parser():
    ap = C.Parser(prog="fit.py", description=__doc__)
    ap.add_argument("input", help="image file")
    ap.add_argument("size", help="target canvas WxH, e.g. 1200x630")
    ap.add_argument("--mode", default="cover", choices=MODES, help="how the image meets the canvas (default cover)")
    ap.add_argument("--crop", default="attention", choices=CROPS, help="crop strategy for cover (default attention)")
    ap.add_argument("--gravity", default="centre", choices=C.GRAVITIES, help="placement for contain/blur (default centre)")
    ap.add_argument("--background", default="#ffffff", help="canvas colour for contain: #rrggbb, #rrggbbaa or transparent")
    ap.add_argument("--padding", type=float, default=0.0, help="inner margin for contain/blur, fraction of the canvas (0-0.45)")
    ap.add_argument("--trim", action="store_true", help="remove a flat border first")
    ap.add_argument("--trim-threshold", type=float, default=10, help="how different from the border colour counts as content (default 10)")
    ap.add_argument("--trim-colour", help="border colour for --trim (default: the top-left pixel)")
    ap.add_argument("--no-upscale", action="store_true",
                    help="never enlarge the image itself; cover then keeps the W:H aspect at up to source size")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality")
    ap.add_argument("-o", "--output", help="output file (default <name>_fit.<ext>)")
    C.add_common(ap)
    return ap


def parse_wh(text):
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError:
        C.die(f"bad size: {text}", hint="use WxH, e.g. 1200x630")
    if w <= 0 or h <= 0:
        C.die(f"size must be positive: {text}")
    return w, h


def trim(image, threshold, colour):
    flat = image.flatten(background=[255, 255, 255]) if image.hasalpha() else image
    bg = C.parse_colour(colour)[:flat.bands] if colour else flat(0, 0)[:flat.bands]
    left, top, w, h = flat.find_trim(threshold=threshold, background=bg)
    if w <= 0 or h <= 0:
        C.warn("trim: the image is entirely border colour, left unchanged")
        return image, None
    return image.crop(left, top, w, h), {"left": left, "top": top, "width": w, "height": h}


MAX_PIXELS = 100_000_000


def cover_no_upscale(im, W, H, crop):
    """Crop to W:H; shrink to WxH only when the source is big enough, never enlarge."""
    r = W / H
    if im.width / im.height > r:
        ch, cw = im.height, max(1, round(im.height * r))
    else:
        cw, ch = im.width, max(1, round(im.width / r))
    cw, ch = min(cw, im.width), min(ch, im.height)
    if cw >= W:                                    # big enough: a normal shrinking cover
        return im.thumbnail_image(W, height=H, crop=crop)
    return im.smartcrop(cw, ch, interesting=crop)


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    W, H = parse_wh(args.size)
    if W * H > MAX_PIXELS:
        C.die(f"canvas {W}x{H} is over {MAX_PIXELS // 1_000_000} megapixels", hint="use a smaller size")
    if not 0 <= args.padding <= 0.45:
        C.die("--padding must be between 0 and 0.45")
    if args.quality is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    if args.trim_threshold < 0:
        C.die("--trim-threshold must be >= 0")
    transparent = args.background.lower() == "transparent"
    colour = [0, 0, 0, 0] if transparent else C.parse_colour(args.background)
    if args.trim_colour:
        C.parse_colour(args.trim_colour)
    src = C.in_path(args.input)
    ext = None
    if args.mode == "contain" and (transparent or len(colour) == 4) and not args.output:
        ext = "png"
    out = C.out_path(args.output or C.default_output(src, "fit", ext))
    pyvips = C.vips()

    if args.dry_run:                              # header only: no smart crop / trim pixel work
        C.plan("fit", mode=args.mode, width=W, height=H, trim=args.trim)
        return C.emit(mode=args.mode)
    im = C.to_srgb(C.open_image(src, sequential=False).autorot())
    trimmed = None
    if args.trim:
        im, trimmed = trim(im, args.trim_threshold, args.trim_colour)
    C.plan("fit", mode=args.mode, width=W, height=H, trim=trimmed)

    size = "down" if args.no_upscale else "both"
    if args.mode == "cover" and args.no_upscale:
        im = cover_no_upscale(im, W, H, args.crop)
    elif args.mode == "cover":
        im = im.thumbnail_image(W, height=H, crop=args.crop, size=size)
    elif args.mode == "fill":
        im = im.thumbnail_image(W, height=H, size="force")
    else:
        pw, ph = int(W * args.padding), int(H * args.padding)
        bw, bh = W - 2 * pw, H - 2 * ph
        inner = im.thumbnail_image(bw, height=bh, size="down" if args.mode == "inside" else size)
        if args.mode == "inside":
            im = inner
        else:
            if args.mode == "blur":
                backdrop = im.thumbnail_image(W, height=H, crop="centre")
                if backdrop.hasalpha():
                    backdrop = backdrop.flatten(background=colour[:3])
                canvas = backdrop.gaussblur(max(W, H) / 40).cast("uchar")
            else:
                bands = 4 if (len(colour) == 4 or inner.hasalpha()) else 3
                fill = (colour + [255])[:4] if bands == 4 else colour[:3]
                canvas = (pyvips.Image.black(W, H, bands=bands) + fill).cast("uchar").copy(interpretation="srgb")
            if canvas.hasalpha() and not inner.hasalpha():
                inner = inner.addalpha()
            x, y = C.gravity_xy(args.gravity, bw, bh, inner.width, inner.height)
            im = canvas.composite2(inner, "over", x=x + pw, y=y + ph)
            if not canvas.hasalpha() and im.hasalpha():
                im = im.flatten()
            im = im.cast("uchar")
    C.save(im, out, quality=args.quality, background=colour[:3] if not transparent else None)
    return C.emit(mode=args.mode, trim=trimmed)


if __name__ == "__main__":
    C.run(main)
