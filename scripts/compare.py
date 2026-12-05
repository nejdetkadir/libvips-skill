#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Compare two images and measure how different they are: mean/max pixel difference, RMSE, PSNR, share of changed pixels and CIEDE2000 colour difference, with optional diff and side-by-side images.

Both images are auto-rotated and converted to 8-bit sRGB first (alpha is flattened onto
white), so a CMYK JPEG and its sRGB WebP export compare by appearance. dE00 is the
perceptual colour difference: below ~1 is invisible, ~2-3 is barely noticeable.
`similar` is true when the mean dE00 is at most --max-de. --fail-over turns a big
difference into a failure (exit 1, error kind "verification", metrics in error.details), which
is handy as a regression gate after re-encoding.

Examples:
  python3 scripts/compare.py original.jpg exported.webp
  python3 scripts/compare.py a.png b.png --diff diff.png --side-by-side pair.jpg
  python3 scripts/compare.py big.jpg thumb.jpg --resize
  python3 scripts/compare.py before.jpg after.jpg --threshold 10 --fail-over 2.5 --json
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "verification", "inputs": ["image", "image"], "outputs": ["json", "image"], "visual_check": False}


def build_parser():
    ap = C.Parser(prog="compare.py", description=__doc__)
    ap.add_argument("a", help="reference image")
    ap.add_argument("b", help="image to compare against the reference")
    ap.add_argument("--resize", action="store_true", help="resize B to A's size when they differ (else sizes must match)")
    ap.add_argument("--threshold", type=float, default=8.0,
                    help="a pixel counts as changed when any band differs by more than this (0-255, default 8)")
    ap.add_argument("--max-de", type=float, default=1.0, help="mean dE00 at or below this is 'similar' (default 1.0)")
    ap.add_argument("--fail-over", type=float, help="exit 1 (kind verification) when mean dE00 exceeds this")
    ap.add_argument("--diff", help="write a diff image: grey copy of A with changed pixels in red")
    ap.add_argument("--side-by-side", help="write A | B | diff joined horizontally")
    C.add_common(ap)
    return ap


def prepare(pyvips, path):
    im = pyvips.Image.new_from_file(path).autorot()
    im = C.to_srgb(im)
    if im.hasalpha():
        im = im.flatten(background=[255, 255, 255])
    if im.bands == 1:
        im = im.colourspace("srgb")
    return im


def diff_overlay(a, changed):
    grey = a.colourspace("b-w").linear(0.5, 128).cast("uchar").colourspace("srgb")
    return changed.ifthenelse([255, 0, 0], grey)


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    for name in ("max_de", "fail_over", "threshold"):
        v = getattr(args, name, None)
        if v is not None and v < 0:
            C.die(f"--{name.replace('_', '-')} must be >= 0")
    a_path, b_path = C.in_path(args.a), C.in_path(args.b)
    for o in (args.diff, args.side_by_side):
        if o:
            C.out_path(o)
    pyvips = C.vips()
    a, b = prepare(pyvips, a_path), prepare(pyvips, b_path)
    size_a, size_b = [a.width, a.height], [b.width, b.height]
    if size_a != size_b:
        if not args.resize:
            C.die(f"sizes differ: {size_a[0]}x{size_a[1]} vs {size_b[0]}x{size_b[1]}",
                  hint="pass --resize to scale B to A's size before comparing")
        b = b.thumbnail_image(a.width, height=a.height, size="force")
    C.plan("compare", a=a_path, b=b_path, size=size_a, resized=size_a != size_b)
    if args.dry_run:
        return C.emit()

    a = a.copy_memory()                    # both are read several times
    b = b.copy_memory()
    diff = (a.cast("float") - b.cast("float")).abs()
    per_pixel = diff.extract_band(0)
    for i in range(1, diff.bands):
        band = diff.extract_band(i)
        per_pixel = (band > per_pixel).ifthenelse(band, per_pixel)   # maxpair is missing before libvips 8.18
    mean_abs = diff.avg()
    max_abs = diff.max()
    rmse = math.sqrt((diff * diff).avg())
    psnr = None if rmse == 0 else round(20 * math.log10(255.0 / rmse), 3)
    changed = per_pixel > args.threshold                    # uchar 0/255
    changed_pct = changed.avg() / 255 * 100
    de = a.colourspace("lab").dE00(b.colourspace("lab"))
    de_mean, de_max = de.avg(), de.max()
    metrics = {
        "size": size_a, "size_b": size_b, "resized": size_a != size_b,
        "mean_abs_diff": round(mean_abs, 4), "max_abs_diff": round(max_abs, 4),
        "rmse": round(rmse, 4), "psnr_db": psnr,
        "changed_pixels_pct": round(changed_pct, 4), "threshold": args.threshold,
        "de00_mean": round(de_mean, 4), "de00_max": round(de_max, 4),
        "identical": max_abs == 0, "similar": de_mean <= args.max_de, "max_de": args.max_de,
    }
    if args.diff or args.side_by_side:
        ov = diff_overlay(a, changed)
        if args.diff:
            C.save(ov, args.diff, keep="none")
        if args.side_by_side:
            sheet = pyvips.Image.arrayjoin([a, b, ov], across=3, shim=8, background=[255, 255, 255])
            C.save(sheet, args.side_by_side, keep="none")
    if not args.json:
        print(f"psnr {psnr if psnr is not None else 'inf'} dB  rmse {metrics['rmse']}  "
              f"changed {metrics['changed_pixels_pct']}%  dE00 mean {metrics['de00_mean']} max {metrics['de00_max']}  "
              f"{'identical' if metrics['identical'] else 'similar' if metrics['similar'] else 'different'}")
    if args.fail_over is not None and de_mean > args.fail_over:
        C.die(f"difference above threshold: mean dE00 {de_mean:.3f} > {args.fail_over}", "verification", details=metrics)
    return C.emit(metrics=metrics)


if __name__ == "__main__":
    C.run(main)
