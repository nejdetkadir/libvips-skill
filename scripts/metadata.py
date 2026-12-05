#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Show or change image metadata: EXIF/XMP/ICC/IPTC listing, strip everything or keep chosen blocks, remove GPS location, reset EXIF orientation, set DPI, copyright, artist and description.

Showing never decodes pixels. Changing metadata means re-encoding: libvips cannot edit
a file's metadata in place, so a JPEG is decoded and saved again (default Q 95 here to
keep the loss small; use exiftool when the pixels must stay bit-identical).
Verified on libvips 8.19: EXIF text fields (--copyright/--artist/--description) are
written to JPEG, PNG, WebP, AVIF, HEIC and JXL, but not to TIFF, GIF or JPEG 2000; WebP
does not store DPI. GPS removal drops every exif-ifd3 (GPS IFD) field; location can also
live in XMP, which only --strip (or --keep without xmp) removes.

Examples:
  python3 scripts/metadata.py photo.jpg
  python3 scripts/metadata.py photo.jpg --json
  python3 scripts/metadata.py photo.jpg --strip -o clean.jpg
  python3 scripts/metadata.py photo.jpg --keep icc -o web.jpg
  python3 scripts/metadata.py photo.jpg --remove-gps -o private.jpg
  python3 scripts/metadata.py photo.jpg --orientation reset -o upright.jpg
  python3 scripts/metadata.py scan.png --set-dpi 300 --copyright "ACME 2026" --artist "Jane Doe" -o tagged.png
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image", "json"], "visual_check": False}
EXIF_TEXT_OK = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".avif", ".heic", ".heif", ".jxl"}
NO_DPI = {".webp", ".gif", ".avif", ".heic", ".heif"}   # verified on 8.19: 300 dpi reads back as 25.4
KEEP_HELP = "none|exif|xmp|iptc|icc|other|all, combine with ':' e.g. icc:exif"


def build_parser():
    ap = C.Parser(prog="metadata.py", description=__doc__)
    ap.add_argument("input", help="image file")
    ap.add_argument("-o", "--output", help="output file (default <stem>_meta.<ext>); needed only when changing")
    ap.add_argument("--strip", action="store_true", help="remove all metadata (same as --keep none)")
    ap.add_argument("--keep", help=f"metadata blocks to keep when writing: {KEEP_HELP}")
    ap.add_argument("--remove-gps", action="store_true", help="drop the EXIF GPS block (exif-ifd3-*)")
    ap.add_argument("--orientation", choices=["reset"], help="reset: rotate pixels upright and drop the tag")
    ap.add_argument("--set-dpi", type=float, help="resolution in dots per inch")
    ap.add_argument("--copyright", help="EXIF Copyright")
    ap.add_argument("--artist", help="EXIF Artist")
    ap.add_argument("--description", help="EXIF ImageDescription")
    ap.add_argument("-q", "--quality", type=int, default=95, help="re-encode quality for lossy formats (default 95)")
    ap.add_argument("--xmp", action="store_true", help="show: include the raw XMP packet")
    C.add_common(ap)
    return ap


def exif_value(raw):
    # libvips formats EXIF strings as "<value> (<value>, <type>, <n> components, <bytes>)"
    s = str(raw)
    i = s.find(" (")
    return s[:i].strip() if i > 0 else s.strip()


def show(pyvips, im, path, with_xmp):
    fields = im.get_fields()
    exif, gps = {}, {}
    for f in fields:
        if f.startswith("exif-ifd"):
            name = f.split("-", 2)[2]
            (gps if f.startswith("exif-ifd3-") else exif)[name] = exif_value(im.get(f))
    d = {
        "path": path, "loader": im.get("vips-loader") if "vips-loader" in fields else None,
        "width": im.width, "height": im.height,
        "orientation": im.get("orientation") if "orientation" in fields else 1,
        "dpi": [round(im.xres * 25.4, 2), round(im.yres * 25.4, 2)],
        "icc_profile_bytes": len(im.get("icc-profile-data")) if "icc-profile-data" in fields else 0,
        "exif_bytes": len(im.get("exif-data")) if "exif-data" in fields else 0,
        "xmp_bytes": len(im.get("xmp-data")) if "xmp-data" in fields else 0,
        "iptc_bytes": len(im.get("iptc-data")) if "iptc-data" in fields else 0,
        "has_gps": bool(gps), "gps": gps, "exif": exif,
    }
    if with_xmp and d["xmp_bytes"]:
        d["xmp"] = bytes(im.get("xmp-data")).decode("utf-8", "replace")
    return d


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    src = C.in_path(args.input)
    changing = any([args.strip, args.keep, args.remove_gps, args.orientation, args.set_dpi is not None,
                    args.copyright, args.artist, args.description])
    pyvips = C.vips()
    if not changing:
        if args.output:
            C.die("nothing to change: give --strip, --keep, --remove-gps, --orientation, --set-dpi, "
                  "--copyright, --artist or --description")
        im = pyvips.Image.new_from_file(src)
        d = show(pyvips, im, src, args.xmp)
        if args.json:
            C.print_json({"status": "completed", "tool": "metadata", "dry_run": args.dry_run, "metadata": d})
        else:
            C.print_json(d)
        return 0

    if args.strip and args.keep:
        C.die("--strip and --keep conflict: --strip means --keep none")
    out = args.output or C.default_output(src, "meta")
    suffix = Path(C.plain_path(out)).suffix.lower()
    if (args.copyright or args.artist or args.description) and suffix not in EXIF_TEXT_OK:
        C.die(f"libvips does not write EXIF text fields to {suffix} files",
              hint="write .jpg, .png, .webp, .avif, .heic or .jxl")
    if args.set_dpi is not None:
        if args.set_dpi <= 0:
            C.die("--set-dpi must be positive")
        if suffix in NO_DPI:
            C.die(f"{suffix} files do not store a resolution (libvips reads them back as 25.4 dpi, its 1 pixel/mm default)",
                  hint="use .png, .jpg, .tif or .jxl for --set-dpi")
    if args.keep:
        try:
            allowed = set(pyvips.values_for_flag(pyvips.type_from_name("VipsForeignKeep")))
        except Exception:
            allowed = {"none", "exif", "xmp", "iptc", "icc", "other", "all"}
        bad = [t for t in args.keep.split(":") if t not in allowed]
        if bad:
            C.die(f"unknown --keep value(s): {', '.join(bad)}", hint="choose from " + ":".join(sorted(allowed)))
    keep = "none" if args.strip else (args.keep or "all")
    if (args.copyright or args.artist or args.description) and keep != "all" and "exif" not in keep.split(":"):
        C.die("EXIF text fields need EXIF to be kept", hint="add exif to --keep, or drop --strip")
    C.out_path(out)

    im = pyvips.Image.new_from_file(src, access="random")
    if args.orientation == "reset":
        im = im.autorot()                      # rotates pixels and removes the orientation tag
    im = im.copy()                             # private copy before changing metadata
    removed = []
    if args.remove_gps:
        for f in im.get_fields():
            if f.startswith("exif-ifd3-"):
                im.remove(f)
                removed.append(f)
    if args.set_dpi is not None:
        im = im.copy(xres=args.set_dpi / 25.4, yres=args.set_dpi / 25.4)
    for field, value in (("exif-ifd0-Copyright", args.copyright), ("exif-ifd0-Artist", args.artist),
                         ("exif-ifd0-ImageDescription", args.description)):
        if value:
            im.set_type(pyvips.GValue.gstr_type, field, value)
    C.plan("metadata", input=src, output=out, keep=keep, removed_fields=removed,
           orientation_reset=args.orientation == "reset", dpi=args.set_dpi)
    C.save(im, out, quality=args.quality, keep=keep)
    if args.dry_run:
        return C.emit()
    if args.set_dpi is not None:
        # Savers differ by format AND libvips version (JXL stores DPI in 8.19, not in 8.15.1):
        # read it back instead of trusting a list.
        got = pyvips.Image.new_from_file(C.plain_path(out)).xres * 25.4
        if abs(got - args.set_dpi) > 0.5:
            Path(C.plain_path(out)).unlink(missing_ok=True)
            C.STATE.outputs = [o for o in C.STATE.outputs if o != C.plain_path(out)]
            C.die(f"this libvips did not store the resolution in {suffix} (wrote {args.set_dpi:g} dpi, "
                  f"read back {got:.1f}); the output was removed", "verification",
                  hint="use .png, .jpg or .tif for --set-dpi")
    after = show(pyvips, pyvips.Image.new_from_file(out), out, False)
    if args.remove_gps and after["has_gps"]:
        C.die("GPS fields are still present after writing", "output", details=after["gps"])
    return C.emit(metadata=after, removed_fields=removed)


if __name__ == "__main__":
    C.run(main)
