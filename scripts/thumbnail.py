#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Make thumbnails fast and correctly: shrink-on-load, EXIF auto-rotate, CMYK/ICC to sRGB, alpha-aware, one or many files.

Uses vips_thumbnail, which the libvips docs recommend over resize when starting from a file
(tools/bench.py, 8000x6000 JPEG to 800 px, median of 5 on an Apple M2: 0.09 s / 42 MB peak vs
0.14 s / 96 MB for resize; benchmarks/results/2026-12-08-darwin-arm64.json). Size: N (box NxN),
WxH, Wx (width only), xH (height only). Without --crop the image fits inside the box;
with --crop it fills the box and the excess is cut away by the chosen strategy.

Examples:
  python3 scripts/thumbnail.py photo.jpg --size 400
  python3 scripts/thumbnail.py photo.jpg --size 300x300 --crop attention -o thumb.webp
  python3 scripts/thumbnail.py photos/ --recursive --size 800x --format webp --out-dir thumbs/
  python3 scripts/thumbnail.py logo.png --size 2000 --no-upscale --format png
  python3 scripts/thumbnail.py anim.gif --size 200 --animated --format webp
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image", "directory"], "outputs": ["image"], "visual_check": True}
CROPS = ["none", "centre", "attention", "entropy", "low", "high", "all"]


def build_parser():
    ap = C.Parser(prog="thumbnail.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="image files and/or directories")
    ap.add_argument("-s", "--size", default="400", help="N | WxH | Wx | xH (default 400)")
    ap.add_argument("--crop", default="none", choices=CROPS, help="fill the box and crop with this strategy")
    ap.add_argument("--force-size", action="store_true", help="exactly WxH, aspect ratio broken")
    ap.add_argument("--no-upscale", action="store_true", help="never enlarge (size=down)")
    ap.add_argument("--format", default=None, help="jpg|webp|avif|png|jxl|gif|heic (default: jpg, or -o's suffix)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality (defaults: jpg 82, webp 80, avif 55)")
    ap.add_argument("--keep", default="none", help="metadata to keep: none|icc|exif|xmp|iptc|other|all (default none)")
    ap.add_argument("--background", default="#ffffff", help="flatten colour for formats without alpha (JPEG)")
    ap.add_argument("--linear", action="store_true", help="shrink in linear light (better, much slower)")
    ap.add_argument("--animated", action="store_true", help="keep every frame/page of GIF/WebP/multipage input")
    ap.add_argument("-o", "--output", help="output file (single input only)")
    ap.add_argument("--out-dir", help="output directory (default: next to each input)")
    ap.add_argument("--suffix", default="thumb", help="output name: <stem>_<suffix>.<format> (default thumb)")
    ap.add_argument("-r", "--recursive", action="store_true", help="recurse into directories")
    ap.add_argument("-j", "--jobs", type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)),
                    help="parallel processes for many files")
    C.add_common(ap)
    return ap


def _init_worker():
    pyvips = C.vips()
    pyvips.concurrency_set(1)        # parallelism comes from processes


def make(src, dst, w, h, crop, size_mode, animated, quality, keep, linear, background):
    pyvips = C.vips()
    kw = {"height": h, "size": size_mode, "output_profile": "srgb"}
    if crop != "none":
        kw["crop"] = crop
    if linear:
        kw["linear"] = True
    try:
        im = C.thumbnail(f"{src}[n=-1]" if animated else src, w, **kw)
    except pyvips.Error:
        if not animated:
            raise
        im = C.thumbnail(src, w, **kw)      # loader has no n=, single page
    C.save(im, dst, quality=quality, keep=keep, background=background)
    return dst


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    w, h = C.parse_size(args.size)
    files = C.collect_inputs(args.inputs, args.recursive)
    if args.output and len(files) > 1:
        C.die("-o works with one input; use --out-dir for many")
    size_mode = "force" if args.force_size else ("down" if args.no_upscale else "both")
    bg = C.parse_colour(args.background)
    pyvips = C.vips()

    fmt = (args.format or "jpg").lstrip(".").lower()
    stems = {}
    for f in files:
        key = (str(Path(args.out_dir)) if args.out_dir else str(Path(f).parent), Path(f).stem)
        stems[key] = stems.get(key, 0) + 1
    jobs = []
    for f in files:
        if args.output:
            dst = args.output
        else:
            p = Path(f)
            key = (str(Path(args.out_dir)) if args.out_dir else str(p.parent), p.stem)
            # photo.jpg and photo.png in one folder must not both become photo_thumb.jpg
            stem_src = f if stems[key] == 1 else str(p.with_name(f"{p.stem}-{p.suffix.lstrip('.').lower()}{p.suffix}"))
            dst = C.default_output(stem_src, args.suffix, fmt, args.out_dir)
        jobs.append((f, C.out_path(dst)))
    for f, dst in jobs:
        C.plan("thumbnail", input=f, output=dst, width=w if w < 10_000_000 else None,
               height=h if h < 10_000_000 else None, crop=args.crop, size=size_mode)
    if args.dry_run:
        return C.emit()

    common = (w, h, args.crop, size_mode, args.animated, args.quality, args.keep, args.linear, bg)
    if len(jobs) == 1 or args.jobs == 1:
        for f, dst in jobs:
            make(f, dst, *common)
            C.info(f"wrote {dst}")
    else:
        failed = []
        with ProcessPoolExecutor(max_workers=args.jobs, initializer=_init_worker) as ex:
            futs = {ex.submit(make, f, dst, *common): f for f, dst in jobs}
            for fu in as_completed(futs):
                try:
                    C.info(f"wrote {fu.result()}")
                except Exception as e:  # noqa: BLE001
                    failed.append({"input": futs[fu], "error": " | ".join(str(e).strip().splitlines())})
        if failed:
            done = {d for f, d in jobs if f not in {x["input"] for x in failed}}
            C.STATE.outputs = [o for o in C.STATE.outputs if o in done]
            C.die(f"{len(failed)} of {len(jobs)} thumbnails failed", "vips", details=failed)
    return C.emit()


if __name__ == "__main__":
    C.run(main)
