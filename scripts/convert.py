#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Convert and optimise images for delivery: any libvips-readable format in, a web-ready upright sRGB file out.

In order: load (all frames with --animated), auto-rotate by EXIF, optional shrink so
the long edge is at most --max, convert to 8-bit sRGB (CMYK and ICC-tagged inputs go
through their embedded profile, 16-bit is cast down, grey stays grey), flatten alpha
for JPEG onto --background, keep only the metadata in --keep (ICC by default), encode.
--target-kb binary-searches the encoder quality for the largest Q that fits.

Examples:
  python3 scripts/convert.py photo.heic -o photo.jpg
  python3 scripts/convert.py photo.png -o photo.webp --quality 85
  python3 scripts/convert.py photo.jpg -o photo.avif --max 2048
  python3 scripts/convert.py photo.jpg -o small.jpg --target-kb 150 --max 1600
  python3 scripts/convert.py anim.gif -o anim.webp --animated
  python3 scripts/convert.py logo.png -o logo.jpg --background "#000000"
  python3 scripts/convert.py photos/ --to webp --out-dir web/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "delivery", "inputs": ["image", "directory"], "outputs": ["image"], "visual_check": False}
TARGET_SUFFIXES = {".jpg", ".jpeg", ".webp", ".avif", ".heic", ".heif", ".jxl"}
LOSSLESS_SUFFIXES = {".webp", ".avif", ".heic", ".heif", ".jxl"}


def build_parser():
    ap = C.Parser(prog="convert.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="image files and/or directories")
    ap.add_argument("-o", "--output", help="output file; its suffix picks the format (single input)")
    ap.add_argument("--to", help="output format for directory/multi-file input: jpg, webp, avif, png, jxl, gif, tif, heic")
    ap.add_argument("--out-dir", help="output directory for --to (default: next to each input)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality (defaults: jpg 82, webp 80, avif 55, jxl 80)")
    ap.add_argument("--max", type=int, help="shrink so the long edge is at most this many pixels (never enlarges)")
    ap.add_argument("--target-kb", type=int, help="largest quality (30-95) whose file fits under this many KB")
    ap.add_argument("--lossless", action="store_true", help="lossless WebP/AVIF/HEIC/JXL")
    ap.add_argument("--keep", default="icc", help="metadata to keep: none|icc|exif|xmp|iptc|other|all, ':'-joined (default icc)")
    ap.add_argument("--background", default="#ffffff", help="flatten colour for formats without alpha (JPEG)")
    ap.add_argument("--animated", action="store_true", help="keep every frame/page (GIF, WebP, multipage TIFF/PDF)")
    ap.add_argument("-r", "--recursive", action="store_true", help="recurse into directories")
    C.add_common(ap)
    return ap


def load(path, animated):
    pyvips = C.vips()
    head = pyvips.Image.new_from_file(path)
    # sequential streams the decoder, but autorot of orientation 5-8 reads out of order
    access = "random" if C.orientation_of(head) in (5, 6, 7, 8) else "sequential"
    if animated:
        try:
            return pyvips.Image.new_from_file(path, n=-1, access=access)
        except pyvips.Error:
            pass                                # loader has no n= (single-page format)
    return pyvips.Image.new_from_file(path, access=access)


def prepare(im, max_edge, animated):
    pyvips = C.vips()
    pages = im.get_n_pages() if animated else 1
    page_h = im.get_page_height() if pages > 1 else im.height
    if pages == 1:
        im = im.autorot()
        page_h = im.height
    if max_edge and max(im.width, page_h) > max_edge:
        scale = max_edge / max(im.width, page_h)
        new_page_h = round(page_h * scale)
        if pages > 1:
            # resize scales the whole strip but does NOT update page-height: resize exactly
            # to pages * new_page_h rows and set page-height ourselves, or the frames drift
            im = im.resize(scale, vscale=(new_page_h * pages) / im.height)
            im = im.copy()
            im.set_type(pyvips.GValue.gint_type, "page-height", new_page_h)
        else:
            im = im.resize(scale)
    if im.interpretation in ("b-w", "grey16"):
        im = im.colourspace("b-w")
        if im.format != "uchar":
            im = im.cast("uchar")
    else:
        im = C.to_srgb(im)
    return im


def encode(im, dst, args, bg):
    suffix = Path(dst).suffix.lower()
    extra = {}
    if args.lossless and suffix in LOSSLESS_SUFFIXES:
        extra["lossless"] = True
    if args.target_kb and suffix in TARGET_SUFFIXES:
        if args.dry_run:
            C.plan("target-size search", path=dst, target_kb=args.target_kb)
            return None
        if suffix in (".jpg", ".jpeg") and im.hasalpha():
            im = im.flatten(background=bg[:3])
        im = im.copy_memory()               # encoded several times: decode once
        lo, hi, best = 30, 95, None
        while lo <= hi:
            q = (lo + hi) // 2
            opts = dict(C.SAVE_DEFAULTS.get(suffix, {}), Q=q, keep=args.keep)
            buf = im.write_to_buffer(suffix, **opts)
            if len(buf) <= args.target_kb * 1024:
                best, lo = (q, buf), q + 1
            else:
                hi = q - 1
        if best is None:
            C.die(f"cannot reach {args.target_kb} KB even at quality 30 for {dst}",
                  hint=("lower --max" if args.max else "add --max to shrink the image") + ", or raise --target-kb")
        Path(dst).write_bytes(best[1])
        C.plan("target-size search", path=dst, target_kb=args.target_kb, chosen_quality=best[0])
        return best[0]
    C.save(im, dst, quality=args.quality, keep=args.keep, background=bg, **extra)
    return args.quality


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if args.max is not None and args.max <= 0:
        C.die("--max must be greater than 0")
    if args.target_kb is not None and args.target_kb <= 0:
        C.die("--target-kb must be greater than 0")
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    files = C.collect_inputs(args.inputs, args.recursive)
    # a folder scan must not pick up files an earlier run wrote there (<stem>_converted.<ext>)
    explicit = {str(Path(p)) for p in args.inputs}
    files = [f for f in files if str(Path(f)) in explicit or not Path(f).stem.endswith("_converted")]
    C.STATE.inputs = [i for i in C.STATE.inputs if i in files or str(Path(i)) in explicit]   # unregister skipped files
    if args.output and len(files) > 1:
        C.die("-o works with one input; use --to (and --out-dir) for many")
    if not args.output and not args.to:
        C.die("give -o OUTPUT for one file, or --to FORMAT for many")
    bg = C.parse_colour(args.background)
    pairs = []
    for f in files:
        if args.output:
            dst = args.output
        elif args.out_dir:                    # web/photo.webp
            dst = str(Path(args.out_dir) / f"{Path(f).stem}.{args.to.lstrip('.').lower()}")
        else:                                 # photo_converted.webp next to the input
            dst = C.default_output(f, "converted", args.to.lstrip(".").lower())
        pairs.append((f, C.out_path(dst)))
    C.vips()
    qualities = {}
    for src, dst in pairs:
        im = prepare(load(src, args.animated), args.max, args.animated)
        if Path(dst).suffix.lower() in C.NO_ALPHA_SUFFIXES and im.get_n_pages() > 1 and args.animated:
            C.die("JPEG cannot hold several frames", hint="drop --animated or write .webp/.gif/.tif")
        C.plan("convert", input=src, output=dst, width=im.width, height=im.get_page_height(),
               pages=im.get_n_pages() if args.animated else 1)
        q = encode(im, dst, args, bg)
        if q is not None:
            qualities[dst] = q
        C.info(f"{'would write' if args.dry_run else 'wrote'} {dst}")
    extra = {"quality": qualities} if args.target_kb and qualities else {}
    return C.emit(**extra)


if __name__ == "__main__":
    C.run(main)
