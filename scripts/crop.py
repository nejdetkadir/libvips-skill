#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Crop an image: an exact box, the most interesting region at an aspect ratio (smart crop), or a flat border trimmed away.

No resizing: the result keeps the source's pixels (after EXIF auto-rotation, so box
coordinates refer to the upright image you see). --aspect keeps the largest
possible region of that ratio; the region is chosen by --crop (attention looks for
skin tones, saturation and edges; entropy for busy detail; centre ignores content).
The crop rectangle is reported in the JSON as "crop".

Examples:
  python3 scripts/crop.py photo.jpg --box 100,50,800,600
  python3 scripts/crop.py photo.jpg --aspect 16:9 -o banner.jpg
  python3 scripts/crop.py photo.jpg --aspect 1:1 --crop entropy
  python3 scripts/crop.py photo.jpg --aspect 4:5 --crop centre --gravity north
  python3 scripts/crop.py scan.png --trim --trim-threshold 20
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}
CROPS = ["attention", "entropy", "centre", "low", "high"]


def build_parser():
    ap = C.Parser(prog="crop.py", description=__doc__)
    ap.add_argument("input", help="image file")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--box", help="exact region LEFT,TOP,WIDTH,HEIGHT in upright pixels")
    mode.add_argument("--aspect", help="largest region with this ratio W:H, e.g. 16:9, 1:1")
    mode.add_argument("--trim", action="store_true", help="remove a flat border")
    ap.add_argument("--crop", default="attention", choices=CROPS, help="region strategy for --aspect (default attention)")
    ap.add_argument("--gravity", default="centre", choices=C.GRAVITIES, help="placement for --aspect with --crop centre")
    ap.add_argument("--trim-threshold", type=float, default=10, help="difference from the border colour that counts as content")
    ap.add_argument("--trim-colour", help="border colour for --trim (default: the top-left pixel)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality")
    ap.add_argument("-o", "--output", help="output file (default <name>_crop.<ext>)")
    C.add_common(ap)
    return ap


def parse_box(text):
    try:
        vals = [int(v) for v in text.replace(" ", "").split(",")]
    except ValueError:
        vals = []
    if len(vals) != 4 or vals[2] <= 0 or vals[3] <= 0 or vals[0] < 0 or vals[1] < 0:
        C.die(f"bad box: {text}", hint="use LEFT,TOP,WIDTH,HEIGHT with non-negative integers, e.g. 10,20,300,200")
    return vals


def parse_aspect(text):
    try:
        a, b = (float(v) for v in text.split(":"))
        if a <= 0 or b <= 0:
            raise ValueError
    except ValueError:
        C.die(f"bad aspect ratio: {text}", hint="use W:H, e.g. 16:9")
    return a, b


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    box = parse_box(args.box) if args.box else None
    aspect = parse_aspect(args.aspect) if args.aspect else None
    if args.trim_colour:
        C.parse_colour(args.trim_colour)
    src = C.in_path(args.input)
    out = C.out_path(args.output or C.default_output(src, "crop"))
    C.vips()
    # smart crop and trim read the image more than once: random access
    im = C.open_image(src, sequential=False).autorot()

    if box:
        left, top, w, h = box
        if left + w > im.width or top + h > im.height:
            C.die(f"box {args.box} is outside the {im.width}x{im.height} (upright) image")
    elif aspect:
        ratio = aspect[1] / aspect[0]
        w, h = im.width, round(im.width * ratio)
        if h > im.height:
            w, h = round(im.height / ratio), im.height
        w, h = max(1, min(w, im.width)), max(1, min(h, im.height))
        if args.crop == "centre":
            left, top = C.gravity_xy(args.gravity, im.width, im.height, w, h)
        else:
            if (w, h) == (im.width, im.height):
                left, top = 0, 0
            else:
                part = im.smartcrop(w, h, interesting=args.crop)
                left, top = -part.xoffset, -part.yoffset   # smartcrop records the origin as negative offsets
    else:
        flat = im.flatten(background=[255, 255, 255]) if im.hasalpha() else im
        bg = C.parse_colour(args.trim_colour)[:flat.bands] if args.trim_colour else flat(0, 0)[:flat.bands]
        left, top, w, h = flat.find_trim(threshold=args.trim_threshold, background=bg)
        if w <= 0 or h <= 0:
            C.die("trim found nothing but border colour", hint="lower --trim-threshold or set --trim-colour")
    rect = {"left": int(left), "top": int(top), "width": int(w), "height": int(h)}
    C.plan("crop", **rect)
    C.save(im.crop(left, top, w, h), out, quality=args.quality)
    return C.emit(crop=rect)


if __name__ == "__main__":
    C.run(main)
