#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Generate responsive image variants (widths x formats) with a ready <picture> snippet and a JSON manifest.

Never upscales: requested widths larger than the (upright) source are dropped and the
source width is used instead. Files are OUT/<stem>-<width>.<format>; the manifest
OUT/<stem>.json lists every variant with its size and bytes plus the HTML. The last
format is the <img> fallback, earlier ones become <source> elements in that order.

Examples:
  python3 scripts/responsive.py hero.jpg --out-dir public/img
  python3 scripts/responsive.py hero.jpg --out-dir dist --widths 320,640,1280 --formats webp,jpg
  python3 scripts/responsive.py hero.jpg --out-dir dist --aspect 16:9 --crop attention
  python3 scripts/responsive.py hero.jpg --out-dir dist --sizes "(max-width: 768px) 100vw, 50vw" --alt "Team photo"
"""
import json
import math
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "delivery", "inputs": ["image"], "outputs": ["image", "json"], "visual_check": False}
MIME = {"avif": "image/avif", "webp": "image/webp", "jpg": "image/jpeg", "png": "image/png", "jxl": "image/jxl"}


def build_parser():
    ap = C.Parser(prog="responsive.py", description=__doc__)
    ap.add_argument("input", help="source image")
    ap.add_argument("--out-dir", required=True, help="directory for the variants and the manifest")
    ap.add_argument("--widths", default="480,768,1080,1440,1920", help="comma-separated widths (default 480,768,1080,1440,1920)")
    ap.add_argument("--formats", default="avif,webp,jpg", help="comma-separated, preferred first; last = <img> fallback")
    ap.add_argument("--aspect", help="also crop to this aspect ratio, W:H (e.g. 16:9, 1:1)")
    ap.add_argument("--crop", default="attention", choices=["attention", "entropy", "centre", "low", "high"],
                    help="crop strategy with --aspect")
    ap.add_argument("--sizes", default="100vw", help="the sizes attribute (default 100vw)")
    ap.add_argument("--alt", default="", help="alt text for <img>")
    ap.add_argument("-q", "--quality", type=int, help="override the per-format quality defaults")
    C.add_common(ap)
    return ap


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    src = C.in_path(args.input)
    try:
        req = sorted({int(x) for x in args.widths.split(",") if x.strip()})
    except ValueError:
        C.die(f"bad --widths: {args.widths}", hint="e.g. --widths 480,960,1440")
    if not req or req[0] <= 0:
        C.die("--widths must be positive integers")
    formats = [f.strip().lower().lstrip(".").replace("jpeg", "jpg") for f in args.formats.split(",") if f.strip()]
    if not formats:
        C.die("--formats is empty")
    missing = [f for f in formats if not C.can_encode(f)]
    if missing:
        explicit = any(a == "--formats" or a.startswith("--formats=") for a in sys.argv)
        if explicit:
            C.die(f"this libvips cannot write: {', '.join(missing)}", "missing_tool",
                  hint="AVIF/HEIC need libheif with an encoder plugin (Ubuntu: libheif-plugin-aomenc / "
                       "libheif-plugin-x265); check with: python3 scripts/_contract.py doctor")
        C.warn(f"skipping formats this libvips cannot write: {', '.join(missing)}")
        formats = [f for f in formats if f not in missing]
        if not formats:
            C.die("none of the default formats can be written by this libvips", "missing_tool")
    ratio = None
    if args.aspect:
        try:
            aw, ah = (float(v) for v in args.aspect.split(":"))
        except ValueError:
            C.die(f"bad --aspect: {args.aspect}", hint="use W:H, e.g. 16:9")
        if not (aw > 0 and ah > 0) or not all(map(math.isfinite, (aw, ah))):
            C.die(f"--aspect needs two positive numbers: {args.aspect}", hint="use W:H, e.g. 16:9")
        ratio = ah / aw

    pyvips = C.vips()
    head = pyvips.Image.new_from_file(src)
    o = C.orientation_of(head)
    src_w, src_h = (head.height, head.width) if o in (5, 6, 7, 8) else (head.width, head.height)
    if ratio and src_h < src_w * ratio:           # too short for the ratio: height limits the width
        src_w = int(src_h / ratio)
    widths = [w for w in req if w <= src_w]
    if len(widths) < len(req):                   # some were too big: add the largest we can make
        widths.append(src_w)
    widths = sorted(set(widths))

    out = Path(args.out_dir)
    stem = Path(src).stem
    variants = []
    for w in widths:
        for fmt in formats:
            C.out_path(str(out / f"{stem}-{w}.{fmt}"))
    manifest_path = C.out_path(str(out / f"{stem}.json"))

    for w in widths:
        if args.dry_run:                     # sizes from the header only: no resize / smart crop work
            vw, vh = (w, round(w * ratio)) if ratio else (w, max(1, round(w * src_h / src_w)))
            for fmt in formats:
                dst = str(out / f"{stem}-{w}.{fmt}")
                C.plan("save", path=dst, width=vw, height=vh)
                variants.append({"file": dst, "format": fmt, "width": vw, "height": vh, "bytes": None})
            continue
        if ratio:
            im = C.thumbnail(src, w, height=round(w * ratio), crop=args.crop, output_profile="srgb")
        else:
            im = C.thumbnail(src, w, height=10_000_000, output_profile="srgb")
        im = im.copy_memory()                # encoded once per format: decode and resize once
        for fmt in formats:
            dst = str(out / f"{stem}-{w}.{fmt}")
            C.save(im, dst, quality=args.quality, keep="icc")
            variants.append({"file": dst, "format": fmt, "width": im.width, "height": im.height,
                             "bytes": Path(dst).stat().st_size})
            C.info(f"wrote {dst} {im.width}x{im.height}")

    def srcset(fmt):
        return ", ".join(f"{Path(v['file']).name} {v['width']}w" for v in variants if v["format"] == fmt)

    biggest = [v for v in variants if v["format"] == formats[-1]][-1]
    lines = ["<picture>"]
    for fmt in formats[:-1]:
        lines.append(f'  <source type="{MIME.get(fmt, "image/" + fmt)}" srcset="{srcset(fmt)}" sizes="{escape(args.sizes)}">')
    lines.append(f'  <img src="{Path(biggest["file"]).name}" srcset="{srcset(formats[-1])}" sizes="{escape(args.sizes)}"'
                 f' width="{biggest["width"]}" height="{biggest["height"]}" alt="{escape(args.alt)}"'
                 f' loading="lazy" decoding="async">')
    lines.append("</picture>")
    html = "\n".join(lines)
    if not args.dry_run:
        Path(manifest_path).write_text(json.dumps({"source": src, "variants": variants, "html": html}, indent=2))
    if not args.json and not args.quiet:
        print(html, file=sys.stderr)
    return C.emit(html=html, widths=widths, formats=formats)


if __name__ == "__main__":
    C.run(main)
