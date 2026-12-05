#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Rasterize PDF pages (or an SVG) to images at a chosen resolution: one file per page.

PDF size is in points (1/72 inch), so an A4 page (595x842 pt) is 1240x1754 px at
150 dpi. --pages is 1-based ("1,3-5"); libvips itself counts pages from 0. Pages may
differ in size, so each is rendered on its own. SVG is rendered at --dpi, --scale or
--width. pdfload and svgload are marked untrusted by libvips: with
LIBVIPS_SKILL_UNTRUSTED=1 (or VIPS_BLOCK_UNTRUSTED) they are blocked. Renders over
--max-megapixels are refused unless --allow-large (a hostile PDF can declare a huge page).

Examples:
  python3 scripts/pdf.py report.pdf
  python3 scripts/pdf.py report.pdf --dpi 300 --pages 1,3-5 --format jpg --out-dir pages/
  python3 scripts/pdf.py report.pdf --pages 1 --dpi 72 --format webp -o cover.webp
  python3 scripts/pdf.py locked.pdf --password secret
  python3 scripts/pdf.py icon.svg --width 1024 -o icon.png
  python3 scripts/pdf.py icon.svg --scale 4 --format webp
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["pdf", "svg"], "outputs": ["image"], "visual_check": True,
        "requires": ["pdfload (poppler) for PDF", "svgload (librsvg) for SVG"]}


def build_parser():
    ap = C.Parser(prog="pdf.py", description=__doc__)
    ap.add_argument("input", help="a .pdf or .svg file")
    ap.add_argument("--dpi", type=float, default=150, help="render resolution (default 150)")
    ap.add_argument("--pages", help="1-based pages, e.g. 1,3-5 (default: all)")
    ap.add_argument("--scale", type=float, help="SVG: scale factor instead of --dpi")
    ap.add_argument("--width", type=int, help="SVG: render to this width (height follows)")
    ap.add_argument("--format", default="png", help="png|jpg|webp|avif|tif (default png, or -o's suffix)")
    ap.add_argument("-q", "--quality", type=int, help="encoder quality for jpg/webp/avif")
    ap.add_argument("--background", default=None,
                    help="page background colour (PDF default white); for SVG transparency is kept unless given; "
                         "JPEG output is always flattened onto it")
    ap.add_argument("--password", help="password for an encrypted PDF")
    ap.add_argument("-o", "--output", help="output file (only when exactly one page is rendered)")
    ap.add_argument("--out-dir", help="directory for <stem>_p<N>.<format> (default: next to the input)")
    ap.add_argument("--max-megapixels", type=float, default=100, help="refuse bigger pages (default 100)")
    ap.add_argument("--allow-large", action="store_true", help="render pages over --max-megapixels")
    C.add_common(ap)
    return ap


def parse_pages(text, n):
    if not text:
        return list(range(1, n + 1))
    out = []
    for part in text.split(","):
        part = part.strip()
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                a, b = int(a), int(b) if b else n
                if a > b:
                    C.die(f"bad --pages range {part}: start is after end", hint="e.g. 1,3-5")
                out += list(range(a, b + 1))
            elif part:
                out.append(int(part))
        except ValueError:
            C.die(f"bad --pages: {text}", hint="1-based list, e.g. 1,3-5")
    bad = [p for p in out if p < 1 or p > n]
    if bad:
        C.die(f"page(s) {bad} out of range: the document has {n} page(s)")
    if not out:
        C.die(f"--pages selects no page: {text}", hint="1-based list, e.g. 1,3-5")
    return list(dict.fromkeys(out))


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    for name in ("dpi", "scale", "width", "max_megapixels"):
        v = getattr(args, name)
        if v is not None and v <= 0:
            C.die(f"--{name.replace('_', '-')} must be greater than 0")
    if args.quality is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    src = C.in_path(args.input)
    pyvips = C.vips()
    head = pyvips.Image.new_from_file(src, **({"password": args.password} if args.password else {}))
    loader = head.get("vips-loader") if "vips-loader" in head.get_fields() else ""
    fmt = (Path(args.output).suffix.lstrip(".") if args.output else args.format).lower()
    bg = C.parse_colour(args.background) if args.background else None
    limit = args.max_megapixels * 1e6
    renders = []

    if loader.startswith("svgload"):
        if args.width:
            kw = {"scale": args.width / head.width}
        elif args.scale:
            kw = {"scale": args.scale}
        else:
            kw = {"dpi": args.dpi}
        renders.append((1, kw))
        n = 1
    elif loader.startswith("pdfload"):
        n = head.get("n-pages") if "n-pages" in head.get_fields() else 1
        for p in parse_pages(args.pages, n):
            pbg = bg or [255, 255, 255]
            kw = {"page": p - 1, "dpi": args.dpi, "background": (pbg + [255])[:4] if len(pbg) == 3 else pbg}
            if args.password:
                kw["password"] = args.password
            renders.append((p, kw))
    else:
        C.die(f"{src} is not a PDF or SVG (loader: {loader or 'unknown'})",
              hint="for other formats use convert.py; multipage TIFF/GIF frames: animate.py --extract")

    if args.output and len(renders) != 1:
        C.die(f"-o needs exactly one page, {len(renders)} selected", hint="use --pages N or --out-dir")
    stem = Path(src).stem
    jobs = []
    for p, kw in renders:
        if args.output:
            dst = args.output
        else:
            d = Path(args.out_dir) if args.out_dir else Path(src).parent
            dst = str(d / (f"{stem}.{fmt}" if loader.startswith("svgload") else f"{stem}_p{p}.{fmt}"))
        jobs.append((p, kw, C.out_path(dst)))

    pages = []
    for p, kw, dst in jobs:                              # check every page before writing any
        page = pyvips.Image.new_from_file(src, **kw)     # header only until saved
        mp = page.width * page.height
        if mp > limit and not args.allow_large:
            C.die(f"page {p} would be {page.width}x{page.height} ({mp / 1e6:.0f} MP), over --max-megapixels",
                  "refused", hint="lower --dpi, or pass --allow-large")
        pages.append((p, page, dst))
    for p, page, dst in pages:
        C.plan("render", page=p, output=dst, width=page.width, height=page.height)
        if bg is not None and loader.startswith("svgload") and page.hasalpha():
            page = page.flatten(background=bg[:3])          # explicit --background applies to SVG too
        C.save(page, dst, quality=args.quality, keep="none", background=bg[:3] if bg else [255, 255, 255])
        C.info(f"{'would write' if args.dry_run else 'wrote'} {dst} ({page.width}x{page.height})")
    return C.emit(document_pages=n, rendered=[p for p, _, _ in jobs])


if __name__ == "__main__":
    C.run(main)
