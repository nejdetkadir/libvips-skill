#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Validate images against rules before you process or accept them: dimensions and pixel count (decompression-bomb guard), file size, allowed formats, colour space, alpha, animation, progressive encoding, trusted loaders and a full corruption-detecting decode.

Header rules never decode pixels, so they are cheap enough to run on every upload
before anything else touches it. --decode reads every pixel with fail_on=truncated:
libvips' default is permissive and silently renders a truncated JPEG as grey (verified),
so use --decode when integrity matters. --untrusted re-opens each file with libvips'
untrusted loaders blocked (pdf, svg, jxl, imagemagick, ... see `vips -l`), the same
policy as VIPS_BLOCK_UNTRUSTED. Any failed rule -> exit 1, error kind "input", with
every file's per-rule results in error.details; all passing -> exit 0.

Examples:
  python3 scripts/check.py upload.jpg --max-pixels 40M --max-bytes 15M --formats jpeg,png,webp,heic
  python3 scripts/check.py upload.bin --untrusted --decode --max-width 8000 --max-height 8000 --json
  python3 scripts/check.py out/ --require-srgb --no-alpha --no-progressive --max-bytes 200k
  python3 scripts/check.py banner.gif --no-animation
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "verification", "inputs": ["image", "directory"], "outputs": ["json"], "visual_check": False}
UNITS = {"k": 1_000, "m": 1_000_000, "g": 1_000_000_000}
BYTE_UNITS = {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}
ALIASES = {"jpg": "jpeg", "jpe": "jpeg", "tif": "tiff", "heif": "heic", "svgz": "svg", "jp2": "jpeg2000",
           "j2k": "jpeg2000", "jp2k": "jpeg2000"}


def number(text, units, what):
    s = str(text).strip().lower().rstrip("b")
    mult = 1
    if s and s[-1] in units:
        mult, s = units[s[-1]], s[:-1]
    try:
        v = float(s) * mult
    except ValueError:
        C.die(f"bad {what}: {text}", hint="use a number with an optional k/m/g suffix, e.g. 40M")
    if v <= 0:
        C.die(f"{what} must be positive: {text}")
    return int(v)


def build_parser():
    ap = C.Parser(prog="check.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="files and/or directories")
    ap.add_argument("--max-width", type=int, help="largest allowed width (upright, after EXIF rotation)")
    ap.add_argument("--max-height", type=int, help="largest allowed height (upright)")
    ap.add_argument("--max-pixels", help="largest width*height*pages, e.g. 40M (decompression-bomb guard)")
    ap.add_argument("--max-bytes", help="largest file size, e.g. 500k, 15M (k/m/g = 1024 based)")
    ap.add_argument("--formats", help="allowed formats by decoder: jpeg,png,webp,gif,heic,avif,tiff,jxl,svg,pdf,...")
    ap.add_argument("--require-srgb", action="store_true", help="8-bit sRGB or greyscale only (web-safe)")
    ap.add_argument("--no-alpha", action="store_true", help="refuse an alpha channel")
    ap.add_argument("--no-animation", action="store_true", help="refuse more than one frame/page")
    ap.add_argument("--no-progressive", action="store_true", help="refuse progressive/interlaced files")
    ap.add_argument("--untrusted", action="store_true", help="fail files that need a libvips loader marked untrusted")
    ap.add_argument("--decode", action="store_true", help="decode every pixel, fail on truncated/corrupt data")
    ap.add_argument("-r", "--recursive", action="store_true", help="recurse into directories")
    C.add_common(ap)
    return ap


def format_name(im):
    fields = im.get_fields()
    loader = im.get("vips-loader") if "vips-loader" in fields else ""
    name = loader.replace("_buffer", "").replace("_source", "")
    name = name[:-4] if name.endswith("load") else name
    if name == "heif":
        comp = im.get("heif-compression") if "heif-compression" in fields else ""
        return "avif" if comp == "av1" else "heic"
    return {"uhdr": "jpeg", "jp2k": "jpeg2000", "magick7": "magick", "openslide": "openslide"}.get(name, name)


def check_file(pyvips, path, a, limits):
    res = {"path": path, "bytes": Path(path).stat().st_size, "checks": {}}
    chk = res["checks"]

    def rule(name, ok, value=None, limit=None):
        chk[name] = {"ok": bool(ok), "value": value, "limit": limit}

    if limits["bytes"]:
        rule("max_bytes", res["bytes"] <= limits["bytes"], res["bytes"], limits["bytes"])
    if a.untrusted:
        pyvips.block_untrusted_set(True)
        try:
            pyvips.Image.new_from_file(path)
            rule("trusted_loader", True)
        except pyvips.Error as e:
            rule("trusted_loader", False, str(e).strip().splitlines()[-1].strip())
        finally:
            # restore the previous state: never lift a block the environment asked for
            env_block = bool(os.environ.get("LIBVIPS_SKILL_UNTRUSTED") or os.environ.get("VIPS_BLOCK_UNTRUSTED"))
            pyvips.block_untrusted_set(env_block)
    try:
        try:
            im = pyvips.Image.new_from_file(path, n=-1)
        except pyvips.Error:
            im = pyvips.Image.new_from_file(path)
    except pyvips.Error as e:
        rule("readable", False, " | ".join(x.strip() for x in str(e).strip().splitlines()))
        res["ok"] = False
        return res
    rule("readable", True)
    fields = im.get_fields()
    pages = im.get_n_pages()
    ph = im.get_page_height()
    o = im.get("orientation") if "orientation" in fields else 1
    w, h = (ph, im.width) if o in (5, 6, 7, 8) else (im.width, ph)
    fmt = format_name(im)
    res.update({"format": fmt, "loader": im.get("vips-loader") if "vips-loader" in fields else None,
                "width": w, "height": h, "pages": pages, "bands": im.bands, "band_format": im.format,
                "interpretation": im.interpretation})
    if a.max_width:
        rule("max_width", w <= a.max_width, w, a.max_width)
    if a.max_height:
        rule("max_height", h <= a.max_height, h, a.max_height)
    if limits["pixels"]:
        px = im.width * ph * pages
        rule("max_pixels", px <= limits["pixels"], px, limits["pixels"])
    if limits["formats"]:
        rule("format", fmt in limits["formats"], fmt, sorted(limits["formats"]))
    if a.require_srgb:
        rule("srgb", im.interpretation in ("srgb", "b-w") and im.format == "uchar",
             f"{im.interpretation}/{im.format}", "srgb|b-w uchar")
    if a.no_alpha:
        rule("no_alpha", not im.hasalpha(), bool(im.hasalpha()))
    if a.no_animation:
        rule("single_frame", pages <= 1, pages, 1)
    if a.no_progressive:
        inter = bool(im.get("interlaced")) if "interlaced" in fields else False
        rule("not_progressive", not inter, inter)
    if a.decode:
        bomb = any(not c["ok"] for k, c in chk.items() if k in ("max_pixels", "max_width", "max_height"))
        if bomb:
            rule("decodes", False, "skipped: size limits failed, refusing to decode")
        else:
            try:
                kw = {"n": -1} if pages > 1 else {}
                pyvips.Image.new_from_file(path, fail_on="truncated", access="sequential", **kw).avg()
                rule("decodes", True)
            except pyvips.Error as e:
                rule("decodes", False, " | ".join(x.strip() for x in str(e).strip().splitlines()))
    res["ok"] = all(c["ok"] for c in chk.values())
    return res


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    files = C.collect_inputs(args.inputs, args.recursive)
    limits = {
        "pixels": number(args.max_pixels, UNITS, "--max-pixels") if args.max_pixels else None,
        "bytes": number(args.max_bytes, BYTE_UNITS, "--max-bytes") if args.max_bytes else None,
        "formats": {ALIASES.get(f.strip().lower(), f.strip().lower()) for f in args.formats.split(",") if f.strip()}
        if args.formats else None,
    }
    C.plan("check", files=len(files), limits={k: (sorted(v) if isinstance(v, set) else v) for k, v in limits.items()})
    if args.dry_run:
        return C.emit()
    pyvips = C.vips()
    results = [check_file(pyvips, f, args, limits) for f in files]
    failed = [r for r in results if not r["ok"]]
    if not args.json:
        for r in results:
            bad = [f"{k}={c['value']}" + (f" (limit {c['limit']})" if c["limit"] is not None else "")
                   for k, c in r["checks"].items() if not c["ok"]]
            print(("ok    " if r["ok"] else "FAIL  ") + r["path"] + ("  " + "; ".join(bad) if bad else ""))
    if failed:
        C.die(f"{len(failed)} of {len(results)} file(s) failed checks", "input", details=results)
    return C.emit(files=results, ok=True)


if __name__ == "__main__":
    C.run(main)
