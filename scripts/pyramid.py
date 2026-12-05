#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Build zoomable tile pyramids (DeepZoom, Zoomify, Google/Leaflet, IIIF 2/3, zipped) or a pyramidal tiled TIFF from one large image.

Uses vips dzsave (streams, small memory even for gigapixel inputs) or tiffsave with
tile+pyramid. What gets written, for OUTPUT "out":
  --layout dz (default)        out.dzi + out_files/            (OpenSeadragon)
  --layout zoomify             out/ImageProperties.xml + out/TileGroupN/
  --layout google              out/<z>/<y>/<x>.jpg + out/blank.png   (Leaflet, sparse)
  --layout iiif | iiif3        out/info.json + region/size/rotation tiles; set --id to the public base URL
  --container zip | szi        out.zip | out.szi   (one file instead of a tree)
  --tiff                       out.tif tiled pyramidal TIFF (--subifd for the OME/SubIFD style)
libvips also writes vips-properties.xml next to directory layouts; this tool moves it
inside the pyramid so the parent folder stays clean. dz defaults: tile 254, overlap 1.

Examples:
  python3 scripts/pyramid.py huge.tif out/slide
  python3 scripts/pyramid.py huge.tif out/slide --suffix ".jpg[Q=85]" --tile-size 512 --overlap 0
  python3 scripts/pyramid.py map.png out/tiles --layout google --background "#ffffff"
  python3 scripts/pyramid.py scan.jpg out/iiif --layout iiif3 --id https://example.org/iiif
  python3 scripts/pyramid.py huge.tif out/slide --container zip
  python3 scripts/pyramid.py huge.jpg out/huge --tiff --compression jpeg --quality 85
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "delivery", "inputs": ["image"], "outputs": ["directory", "image"], "visual_check": False}
LAYOUTS = ["dz", "zoomify", "google", "iiif", "iiif3"]


def build_parser():
    ap = C.Parser(prog="pyramid.py", description=__doc__)
    ap.add_argument("input", help="source image (any size)")
    ap.add_argument("output", help="output base path without suffix, e.g. out/slide")
    ap.add_argument("--layout", default="dz", choices=LAYOUTS, help="tile layout (default dz = DeepZoom)")
    ap.add_argument("--container", default="fs", choices=["fs", "zip", "szi"], help="directory tree or one zip file")
    ap.add_argument("--tile-size", type=int, help="tile edge in px (default per layout: dz 254, others 256)")
    ap.add_argument("--overlap", type=int, help="tile overlap px (default per layout: dz 1, others 0)")
    ap.add_argument("--suffix", help="tile format and options, e.g. '.jpg[Q=85]', '.webp[Q=80]', '.png'")
    ap.add_argument("--depth", choices=["onepixel", "onetile", "one"], help="pyramid depth (one = just slice into tiles)")
    ap.add_argument("--id", help="IIIF: public base URL; info.json id becomes <id>/<output name>")
    ap.add_argument("--background", help="colour for areas outside the image (google layout, centred tiles)")
    ap.add_argument("--centre", action="store_true", help="centre the image in the lowest-resolution tile")
    ap.add_argument("--skip-blanks", type=int, help="skip tiles within this distance of the background (google)")
    ap.add_argument("--tiff", action="store_true", help="write a pyramidal tiled TIFF instead of tiles")
    ap.add_argument("--compression", default="jpeg", choices=["jpeg", "deflate", "webp", "lzw", "zstd", "none"],
                    help="TIFF tile compression (default jpeg)")
    ap.add_argument("-q", "--quality", type=int, help="TIFF jpeg/webp quality (default 85)")
    ap.add_argument("--subifd", action="store_true", help="TIFF: put lower levels in SubIFDs (OME-TIFF style)")
    C.add_common(ap)
    return ap


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if args.tile_size is not None and not 1 <= args.tile_size <= 8192:
        C.die("--tile-size must be 1..8192 (dzsave's range)")
    if args.overlap is not None and not 0 <= args.overlap <= 8192:
        C.die("--overlap must be 0..8192 (dzsave's range)")
    if args.tile_size is not None and args.overlap is not None and args.overlap >= args.tile_size:
        C.die("--overlap must be smaller than --tile-size")
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    src = C.in_path(args.input)
    base = Path(C.plain_path(args.output))
    if base.suffix.lower() in (".zip", ".szi") and args.container == "fs":
        args.container = base.suffix.lower().lstrip(".")      # out.zip / out.szi imply the container
    for s in (".dzi", ".zip", ".szi", ".tif", ".tiff"):
        if base.suffix.lower() == s:
            base = base.with_suffix("")
    pyvips = C.vips()
    im = C.open_image(src).autorot()

    if args.tiff:
        dst = C.out_path(str(base) + ".tif")
        opts = {"tile": True, "pyramid": True, "compression": args.compression,
                "tile_width": args.tile_size or 256, "tile_height": args.tile_size or 256}
        if args.compression in ("jpeg", "webp"):
            opts["Q"] = args.quality or 85
        if args.subifd:
            opts["subifd"] = True
        if im.hasalpha() and args.compression == "jpeg":
            im = im.flatten(background=[255, 255, 255])
        C.plan("tiffsave", path=dst, width=im.width, height=im.height, **opts)
        if not args.dry_run:
            im.write_to_file(dst, **opts)
        return C.emit(levels_note="read levels with [page=N] (or [subifd=N] with --subifd)")

    container = args.container
    if container == "fs":
        outs = [str(base) + ".dzi", str(base) + "_files"] if args.layout == "dz" else [str(base)]
    else:
        outs = [str(base) + "." + container]
    for o in outs:
        C.out_path(o)
    opts = {"layout": args.layout}
    if container != "fs":
        opts["container"] = container
    for k in ("tile_size", "overlap", "suffix", "depth", "id", "skip_blanks"):
        v = getattr(args, k)
        if v is not None:
            opts[k] = v
    if args.centre:
        opts["centre"] = True
    if args.background:
        opts["background"] = C.parse_colour(args.background)
    C.plan("dzsave", base=str(base), width=im.width, height=im.height, writes=outs, **opts)
    if args.dry_run:
        return C.emit()

    parent = base.parent if str(base.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{base.name}.partial-", dir=parent))
    try:
        target = stage / base.name
        im.dzsave(str(target) + ("." + container if container != "fs" else ""), **opts)
        props = stage / "vips-properties.xml"
        for o in outs:
            name = Path(o).name
            dest = Path(o)
            if dest.exists():                       # --overwrite was given (out_path checked)
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(stage / name), str(dest))
        if props.exists():
            if container == "fs" and args.layout != "dz":
                shutil.move(str(props), str(Path(outs[0]) / "vips-properties.xml"))
            else:
                props.unlink()
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    levels = None
    extra = {}
    if container == "fs" and args.layout == "dz":
        levels = sum(1 for p in Path(outs[1]).iterdir() if p.is_dir())
    return C.emit(layout=args.layout, container=container, levels=levels, **extra)


if __name__ == "__main__":
    C.run(main)
