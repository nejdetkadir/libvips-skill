#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Adjust tone and colour or apply filters (brightness, contrast, saturation, hue, gamma, levels, B&W, sepia, sharpen, blur, rotate, flip...) in the order given.

Operations run left to right exactly as written on the command line, so
"--rotate 10 --sharpen" differs from "--sharpen --rotate 10". Saturation and hue
work in LCh (perceptual: no hue shift when saturating); --grayscale uses CIE
luminance, not a channel average; --gamma G uses vips gamma, which computes
in ** (1/G), so G > 1 brightens mid-tones; --normalize stretches luminance between
the PCT and 100-PCT percentiles. Alpha is preserved: only colour bands are touched.
--rotate by a multiple of 90 is lossless; other angles fill corners with --background.

Examples:
  python3 scripts/adjust.py photo.jpg --brightness 1.1 --contrast 1.2 --saturation 1.3
  python3 scripts/adjust.py photo.jpg --normalize --sharpen -o fixed.jpg
  python3 scripts/adjust.py photo.jpg --grayscale
  python3 scripts/adjust.py photo.jpg --sepia --gamma 1.2
  python3 scripts/adjust.py photo.jpg --hue 30
  python3 scripts/adjust.py photo.jpg --blur 4
  python3 scripts/adjust.py scan.jpg --rotate 2.5 --background "#ffffff"
  python3 scripts/adjust.py photo.jpg --flip horizontal --pixelate 16
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}

OPS = [
    ("brightness", dict(type=float, metavar="F", help="multiply colour values (1 = unchanged, 1.2 = 20%% brighter)")),
    ("contrast", dict(type=float, metavar="F", help="scale around mid-grey (1 = unchanged)")),
    ("saturation", dict(type=float, metavar="F", help="scale chroma in LCh (0 = grey, 1 = unchanged)")),
    ("hue", dict(type=float, metavar="DEG", help="rotate hue in LCh by degrees")),
    ("gamma", dict(type=float, metavar="G", help="vips gamma: in ** (1/G); G > 1 brightens mid-tones")),
    ("normalize", dict(type=float, nargs="?", const=1.0, metavar="PCT", help="auto-levels on luminance, clipping PCT%% each end (default 1)")),
    ("equalize", dict(nargs=0, help="histogram-equalise luminance")),
    ("grayscale", dict(nargs=0, help="black and white from CIE luminance")),
    ("sepia", dict(nargs=0, help="sepia tone")),
    ("invert", dict(nargs=0, help="negative")),
    ("sharpen", dict(type=float, nargs="?", const=0.5, metavar="SIGMA", help="unsharp mask (default sigma 0.5, good for web downsizes)")),
    ("blur", dict(type=float, metavar="SIGMA", help="gaussian blur, sigma in pixels")),
    ("median", dict(type=int, metavar="SIZE", help="median filter (removes speckle noise)")),
    ("pixelate", dict(type=int, metavar="BLOCK", help="mosaic with BLOCK-pixel squares")),
    ("rotate", dict(type=float, metavar="DEG", help="rotate clockwise; multiples of 90 are lossless")),
    ("flip", dict(choices=["horizontal", "vertical"], help="mirror")),
]


def build_parser():
    ap = C.Parser(prog="adjust.py", description=__doc__)
    ap.add_argument("input", help="image file")
    ap.add_argument("-o", "--output", help="output file (default <name>_adjusted.<ext>)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality")
    ap.add_argument("--background", default="#000000", help="corner fill for non-right-angle --rotate")
    g = ap.add_argument_group("operations (applied in command-line order)")

    class Op(argparse.Action):
        def __call__(self, parser, ns, values, option_string=None):
            ns.ops = (getattr(ns, "ops", None) or []) + [(self.dest, values)]
            setattr(ns, self.dest, values if values != [] else True)

    for name, kw in OPS:
        g.add_argument(f"--{name}", action=Op, **kw)
    C.add_common(ap)
    return ap


def split_alpha(im):
    if im.hasalpha():
        return im.extract_band(0, n=im.bands - 1), im.extract_band(im.bands - 1)
    return im, None


def colour_op(im, fn, *a):
    rgb, alpha = split_alpha(im)
    rgb = fn(rgb, *a)
    if rgb.format != "uchar":
        rgb = rgb.cast("uchar")
    return rgb.bandjoin(alpha) if alpha is not None else rgb


def lab_parts(im):
    lab = im.colourspace("lab")
    return lab.extract_band(0), lab.extract_band(1, n=2)


def join_lab(L, ab):
    return L.bandjoin(ab).copy(interpretation="lab").colourspace("srgb")


def op_normalize(im, pct):
    L, ab = lab_parts(im)
    lo, hi = L.percent(pct), L.percent(100 - pct)
    if hi <= lo:
        return im
    return join_lab((L - lo) * (100 / (hi - lo)), ab)


def op_equalize(im):
    L, ab = lab_parts(im)
    L8 = (L * 2.55).cast("uchar").hist_equal()
    return join_lab(L8 / 2.55, ab)


def op_sepia(im):
    pyvips = C.vips()
    m = pyvips.Image.new_from_array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]])
    return im.recomb(m)


def op_pixelate(im, block):
    small = im.resize(1 / block, kernel="linear")
    big = small.resize(block, kernel="nearest")
    if big.width < im.width or big.height < im.height:          # rounding: keep the exact size
        big = big.embed(0, 0, max(im.width, big.width), max(im.height, big.height), extend="copy")
    return big.crop(0, 0, im.width, im.height)


def apply(im, name, v, bg):
    if name == "brightness":
        return colour_op(im, lambda x: x.linear(v, 0))
    if name == "contrast":
        return colour_op(im, lambda x: x.linear(v, 128 * (1 - v)))
    if name == "saturation":
        return colour_op(im, lambda x: (x.colourspace("lch") * [1, v, 1]).colourspace("srgb"))
    if name == "hue":
        return colour_op(im, lambda x: (x.colourspace("lch") + [0, 0, v]).colourspace("srgb"))
    if name == "gamma":
        return colour_op(im, lambda x: x.gamma(exponent=v))
    if name == "normalize":
        return colour_op(im, op_normalize, v)
    if name == "equalize":
        return colour_op(im, op_equalize)
    if name == "grayscale":
        return colour_op(im, lambda x: x.colourspace("b-w").colourspace("srgb"))
    if name == "sepia":
        return colour_op(im, op_sepia)
    if name == "invert":
        return colour_op(im, lambda x: x.invert())
    # filters touch the colour bands only, so the alpha channel (cut-out edges) stays exactly as it was
    if name == "sharpen":
        return colour_op(im, lambda x: x.sharpen(sigma=v))
    if name == "blur":
        return colour_op(im, lambda x: x.gaussblur(v))
    if name == "median":
        return colour_op(im, lambda x: x.median(v))
    if name == "pixelate":
        return colour_op(im, op_pixelate, v)
    if name == "rotate":
        if v % 90 == 0:
            return im.rot(f"d{int(v) % 360}")
        fill = list(bg)[:3]
        if im.hasalpha():
            fill = fill + [bg[3] if len(bg) > 3 else 0]
        return im.rotate(v, background=fill[:im.bands])
    if name == "flip":
        return im.flip(v)
    raise ValueError(name)


def validate(ops):
    for name, v in ops:
        if name in ("blur", "sharpen") and v is not None and v <= 0:
            C.die(f"--{name} sigma must be > 0")
        if name in ("median", "pixelate") and v < 2:
            C.die(f"--{name} must be >= 2")
        if name == "normalize" and not 0 <= v < 50:
            C.die("--normalize percent must be in 0..50")
        if name in ("brightness", "contrast", "gamma") and v <= 0:
            C.die(f"--{name} must be > 0")
        if name == "saturation" and v < 0:
            C.die("--saturation must be >= 0")


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    ops = getattr(args, "ops", None) or []
    if not ops:
        C.die("no operation given", hint="e.g. --brightness 1.1 --sharpen; see --help")
    validate(ops)
    bg = C.parse_colour(args.background)
    src = C.in_path(args.input)
    out = C.out_path(args.output or C.default_output(src, "adjusted"))
    C.vips()
    # histogram ops read the image twice; rotate/flip read out of order
    needs_random = any(n in ("normalize", "equalize", "rotate", "flip") for n, _ in ops)
    im = C.to_srgb(C.open_image(src, sequential=not needs_random).autorot())
    for name, v in ops:
        C.plan(name, value=v)
        im = apply(im, name, v, bg)
    C.save(im, out, quality=args.quality, background=bg[:3])
    return C.emit(operations=[{"op": n, "value": v} for n, v in ops])


if __name__ == "__main__":
    C.run(main)
