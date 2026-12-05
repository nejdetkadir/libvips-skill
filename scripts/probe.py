#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Inspect images without decoding pixels: size, bands, format, colour space, pages, EXIF orientation, ICC/EXIF/XMP, progressive flag, memory cost.

Run this first on any image you are about to process: it tells you whether the
file is rotated by EXIF (orientation 5-8 means width/height swap after autorot),
animated or multi-page, CMYK or 16-bit, progressive (slow, memory hungry), and how
big it is once decoded. Header-only unless --stats.

Examples:
  python3 scripts/probe.py photo.jpg
  python3 scripts/probe.py a.heic b.png anim.gif --compact
  python3 scripts/probe.py scan.tif --all
  python3 scripts/probe.py photo.jpg --stats
  python3 scripts/probe.py photo.jpg --field width
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "analysis", "inputs": ["image"], "outputs": ["json"], "visual_check": False}

FORMAT_BYTES = {"uchar": 1, "char": 1, "ushort": 2, "short": 2, "uint": 4, "int": 4,
                "float": 4, "double": 8, "complex": 8, "dpcomplex": 16}


def build_parser():
    ap = C.Parser(prog="probe.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="image files")
    ap.add_argument("--all", action="store_true", help="include every metadata field (blobs shown as sizes)")
    ap.add_argument("--stats", action="store_true", help="decode pixels and add per-band min/max/mean/stddev")
    ap.add_argument("--compact", action="store_true", help="one JSON line per file")
    ap.add_argument("--field", help="print only this top-level field (e.g. width, orientation, pages)")
    C.add_common(ap)
    return ap


def describe(pyvips, path, show_all=False, stats=False):
    try:
        im = pyvips.Image.new_from_file(path, n=-1)     # n=-1 exposes page-height, n-pages, delay, loop
    except pyvips.Error:
        im = pyvips.Image.new_from_file(path)           # loader without n= (png, jpeg, ...)
    fields = im.get_fields()

    def opt(name):
        return im.get(name) if name in fields else None

    pages = im.get_n_pages()
    page_h = im.get_page_height()
    orientation = opt("orientation") or 1
    upright = (page_h, im.width) if orientation in (5, 6, 7, 8) else (im.width, page_h)
    d = {
        "path": path,
        "bytes": Path(path).stat().st_size,
        "loader": opt("vips-loader"),
        "width": im.width,
        "height": page_h,
        "upright_width": upright[0],
        "upright_height": upright[1],
        "bands": im.bands,
        "format": im.format,
        "interpretation": im.interpretation,
        "has_alpha": bool(im.hasalpha()),
        "pages": pages,
        "orientation": orientation,
        "dpi": [round(im.xres * 25.4, 2), round(im.yres * 25.4, 2)],
        "icc_profile": "icc-profile-data" in fields,
        "exif": "exif-data" in fields,
        "xmp": "xmp-data" in fields,
        "iptc": "iptc-data" in fields,
        "gainmap": "gainmap-data" in fields,
        "interlaced": bool(opt("interlaced")),
        "decoded_bytes": im.width * im.height * im.bands * FORMAT_BYTES.get(im.format, 1),
    }
    if pages > 1:
        d["delay_ms"] = opt("delay")
        d["loop"] = opt("loop")
    notes = []
    if orientation in (5, 6, 7, 8):
        notes.append("EXIF orientation rotates 90/270: width and height swap once auto-rotated")
    if d["interlaced"]:
        notes.append("progressive/interlaced: cannot stream, whole image is decoded into memory")
    if im.interpretation == "cmyk":
        notes.append("CMYK: convert to sRGB (thumbnail/convert do it via the ICC profile) before web delivery")
    if im.format not in ("uchar",):
        notes.append(f"{im.format} samples: savers like JPEG/WebP need 8-bit (convert/thumbnail cast for you)")
    if notes:
        d["notes"] = notes
    if show_all:
        meta = {}
        for f in fields:
            t = im.get_typeof(f)
            if t == pyvips.GValue.blob_type:
                meta[f] = f"<{len(im.get(f))} bytes>"
            elif t == pyvips.GValue.image_type:
                meta[f] = "<image>"
            else:
                v = im.get(f)
                meta[f] = v if isinstance(v, (int, float, str, list, bool)) or v is None else str(v)
        d["metadata"] = meta
    if stats:
        s = im.stats()      # row 0 = all bands, row n = band n-1; columns min max sum sum2 mean stddev ...
        d["stats"] = [{"band": "all" if y == 0 else y - 1, "min": s(0, y)[0], "max": s(1, y)[0],
                       "mean": round(s(4, y)[0], 3), "stddev": round(s(5, y)[0], 3)} for y in range(s.height)]
    return d


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    files = [C.in_path(p) for p in args.inputs]
    pyvips = C.vips()
    results = [describe(pyvips, p, args.all, args.stats) for p in files]
    if args.field:
        for r in results:
            if args.field not in r:
                C.die(f"no field '{args.field}'", hint="fields: " + ", ".join(r))
            print(r[args.field] if not isinstance(r[args.field], (list, dict)) else C.json.dumps(r[args.field]))
        return 0
    if args.json:
        C.print_json({"status": "completed", "tool": "probe", "dry_run": args.dry_run, "images": results})
    elif args.compact:
        for r in results:
            print(C.json.dumps(r, default=str))
    else:
        for r in results:
            C.print_json(r)
    return 0


if __name__ == "__main__":
    C.run(main)
