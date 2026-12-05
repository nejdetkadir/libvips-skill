#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Build one labelled contact sheet of many images (or a before/after pair) so an agent or a person can look at results in a single picture.

Each cell is an upright, colour-managed thumbnail centred in a square of --size pixels,
transparent areas shown over a checkerboard, with a caption of the file name, the real
pixel size and the page count. Open the sheet with your image viewer / Read tool to
check crops, colours, watermarks and transparency after a batch.

Examples:
  python3 scripts/look.py out/*.webp -o sheet.png
  python3 scripts/look.py before.jpg after.jpg -o pair.jpg --size 600
  python3 scripts/look.py thumbs/ --columns 6 --size 200 -o sheet.jpg
  python3 scripts/look.py logo.png --no-checker --background "#202020" -o dark.png
"""
import math
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "verification", "inputs": ["image", "directory"], "outputs": ["image"], "visual_check": True}


def build_parser():
    ap = C.Parser(prog="look.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="image files and/or directories")
    ap.add_argument("-o", "--output", help="sheet file (default <first input>_look.png)")
    ap.add_argument("--size", type=int, default=256, help="cell size in pixels (default 256)")
    ap.add_argument("--columns", type=int, help="cells per row (default: up to 6, roughly square)")
    ap.add_argument("--no-labels", action="store_true", help="no captions")
    ap.add_argument("--no-checker", action="store_true", help="show alpha over --background instead of a checkerboard")
    ap.add_argument("--background", default="#ffffff", help="sheet / cell background colour")
    ap.add_argument("-r", "--recursive", action="store_true", help="recurse into directories")
    ap.add_argument("--limit", type=int, default=200, help="refuse more than this many images (default 200)")
    C.add_common(ap)
    return ap


def checkerboard(pyvips, w, h, square=8):
    xy = pyvips.Image.xyz(w, h)
    cells = ((xy[0] / square).floor() + (xy[1] / square).floor()) % 2
    grey = (cells * 51 + 204).cast("uchar")             # 204 / 255 squares
    return grey.bandjoin([grey, grey]).copy(interpretation="srgb")


def cell(pyvips, path, size, labels, checker, bg):
    try:
        th = C.thumbnail(path, size, height=size, output_profile="srgb")
        head = pyvips.Image.new_from_file(path)
        fields = head.get_fields()
        pages = head.get("n-pages") if "n-pages" in fields else 1
        o = head.get("orientation") if "orientation" in fields else 1
        w, h = (head.height, head.width) if o in (5, 6, 7, 8) else (head.width, head.height)
        caption = f"{Path(path).name}\n{w}x{h}" + (f"  {pages} pages" if pages > 1 else "")
        th = C.to_srgb(th)
        if th.bands < 3:
            th = th.colourspace("srgb")
    except pyvips.Error as e:
        th = None
        caption = f"{Path(path).name}\nERROR: {str(e).strip().splitlines()[-1][:60]}"
    base = checkerboard(pyvips, size, size) if checker else (pyvips.Image.black(size, size) + bg[:3]).cast("uchar").copy(interpretation="srgb")
    if th is not None:
        x, y = (size - th.width) // 2, (size - th.height) // 2
        if th.hasalpha():
            base = base.composite(th, "over", x=x, y=y).flatten()
        else:
            base = base.insert(th, x, y)
    if not labels:
        return base
    mask = pyvips.Image.text(escape(caption), font="sans 11", dpi=72, width=size - 8, wrap="char")
    if mask.width > size - 8:
        mask = mask.crop(0, 0, size - 8, mask.height)
    ink = (255 - mask).cast("uchar")                      # black text on white, 1 band
    label = (pyvips.Image.black(size, mask.height + 8) + 255).cast("uchar").insert(ink, 4, 4)
    label = label.bandjoin([label, label]).copy(interpretation="srgb")
    return base.join(label, "vertical")


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if args.columns is not None and args.columns < 1:
        C.die("--columns must be at least 1")
    if args.limit < 1:
        C.die("--limit must be at least 1")
    files = C.collect_inputs(args.inputs, args.recursive)
    # a folder scan must not pick up a sheet this tool wrote there earlier (<stem>_look.png)
    explicit = {str(Path(p)) for p in args.inputs}
    files = [f for f in files if str(Path(f)) in explicit or not Path(f).stem.endswith("_look")]
    C.STATE.inputs = [i for i in C.STATE.inputs if i in files or str(Path(i)) in explicit]   # unregister skipped files
    if not files:
        C.die("no input images (only earlier *_look sheets found)")
    if len(files) > args.limit:
        C.die(f"{len(files)} images exceed --limit {args.limit}", hint="raise --limit or split the folder")
    if args.size < 32:
        C.die("--size must be at least 32")
    out = C.out_path(args.output or C.default_output(files[0], "look", "png"))
    cols = args.columns or min(6, max(1, math.ceil(math.sqrt(len(files)))))
    C.plan("look", images=len(files), columns=cols, cell=args.size, output=out)
    if args.dry_run:
        return C.emit()
    pyvips = C.vips()
    bg = C.parse_colour(args.background)
    cells = [cell(pyvips, f, args.size, not args.no_labels, not args.no_checker, bg) for f in files]
    tallest = max(c.height for c in cells)
    cells = [c if c.height == tallest else c.embed(0, 0, c.width, tallest, extend="background", background=bg[:3])
             for c in cells]
    sheet = pyvips.Image.arrayjoin(cells, across=cols, shim=6, background=bg[:3])
    C.save(sheet, out, keep="none")
    return C.emit(images=len(files), columns=cols, cell=args.size)


if __name__ == "__main__":
    C.run(main)
