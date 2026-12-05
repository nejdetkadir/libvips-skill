#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Make a profile picture or rounded card: smart crop to size, then a circle or rounded-corner anti-aliased alpha mask.

The crop uses vips_thumbnail with a smart-crop strategy (attention by default, which
favours faces/skin tones and saturated detail). The mask is a signed distance field
(vips sdf, libvips 8.17+) with a 1-pixel anti-aliased edge; older libvips falls
back to an SVG mask rendered by librsvg. Formats without alpha (JPEG) get the
corners filled with --background.

Examples:
  python3 scripts/avatar.py face.jpg -o avatar.png
  python3 scripts/avatar.py face.jpg --size 512 --crop entropy -o avatar.webp
  python3 scripts/avatar.py card.jpg --shape rounded --radius 32 --size 800x450 -o card.png
  python3 scripts/avatar.py face.jpg --background "#f0f0f0" -o avatar.jpg
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}
CROPS = ["attention", "entropy", "centre", "low", "high"]


def build_parser():
    ap = C.Parser(prog="avatar.py", description=__doc__)
    ap.add_argument("input", help="image file")
    ap.add_argument("--size", default="256", help="N or WxH (default 256)")
    ap.add_argument("--shape", default="circle", choices=["circle", "rounded", "square"], help="mask shape (default circle)")
    ap.add_argument("--radius", type=float, help="corner radius in output pixels for rounded (default 12%% of the shorter side)")
    ap.add_argument("--crop", default="attention", choices=CROPS, help="smart-crop strategy (default attention)")
    ap.add_argument("--background", default="#ffffff", help="corner fill for formats without alpha (JPEG)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality")
    ap.add_argument("-o", "--output", help="output file (default <name>_avatar.png)")
    C.add_common(ap)
    return ap


def mask_sdf(pyvips, w, h, shape, radius):
    if shape == "circle":
        d = pyvips.Image.sdf(w, h, "circle", a=[(w - 1) / 2, (h - 1) / 2], r=min(w, h) / 2)
    else:
        d = pyvips.Image.sdf(w, h, "rounded-box", a=[-0.5, -0.5], b=[w - 0.5, h - 0.5], corners=[radius] * 4)
    # sdf: negative inside, positive outside -> 0.5 - d gives a one-pixel anti-aliased edge
    return ((0.5 - d).clamp(min=0, max=1) * 255).cast("uchar")


def mask_svg(pyvips, w, h, shape, radius):
    if shape == "circle":
        el = f'<circle cx="{w / 2}" cy="{h / 2}" r="{min(w, h) / 2}" fill="#fff"/>'
    else:
        el = f'<rect width="{w}" height="{h}" rx="{radius}" ry="{radius}" fill="#fff"/>'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">{el}</svg>'
    return pyvips.Image.svgload_buffer(svg.encode()).extract_band(3)


def make_mask(pyvips, w, h, shape, radius):
    try:
        return mask_sdf(pyvips, w, h, shape, radius), "sdf"
    except (AttributeError, pyvips.Error):
        return mask_svg(pyvips, w, h, shape, radius), "svg"


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    w, h = C.parse_size(args.size)
    if w <= 0 or h <= 0:                       # C.parse_size("0") returns (0, 0)
        C.die(f"size must be positive: {args.size}")
    if w >= 10_000_000 or h >= 10_000_000:
        C.die("avatar needs both dimensions", hint="use N or WxH")
    if w * h > 100_000_000:
        C.die(f"{w}x{h} is over 100 megapixels", hint="avatars are small: use e.g. --size 512")
    if args.radius is not None and args.radius < 0:
        C.die("--radius must be >= 0")
    bg = C.parse_colour(args.background)
    src = C.in_path(args.input)
    out = C.out_path(args.output or C.default_output(src, "avatar", "png"))
    pyvips = C.vips()
    if args.dry_run:                           # header only: no smart crop pixel work
        pyvips.Image.new_from_file(src)        # still proves the input opens
        C.plan("avatar", width=w, height=h, shape=args.shape)
        return C.emit(shape=args.shape)

    im = C.to_srgb(C.thumbnail(src, w, height=h, crop=args.crop, output_profile="srgb"))
    if im.hasalpha():
        im = im.flatten(background=bg[:3])
    how = None
    if args.shape != "square":
        radius = args.radius if args.radius is not None else 0.12 * min(w, h)
        mask, how = make_mask(pyvips, im.width, im.height, args.shape, radius)
        im = im.bandjoin(mask)
    C.plan("avatar", width=im.width, height=im.height, shape=args.shape, mask=how)
    C.save(im, out, quality=args.quality, keep="none", background=bg[:3])
    return C.emit(shape=args.shape, mask=how)


if __name__ == "__main__":
    C.run(main)
