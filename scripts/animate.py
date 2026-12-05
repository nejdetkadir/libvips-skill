#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Build, edit and take apart animations: frames to GIF/WebP, extract frames, retime, speed up, reverse, resize, GIF<->WebP.

Modes, chosen by the arguments:
  several inputs              assemble them as frames (in the order given) into one animation
  one animated input          rewrite it (--delay, --speed, --reverse, --fit, --loop, format from -o)
  one input with --extract    write every frame as its own file into --out-dir

libvips holds an animation as a tall strip of frames with page-height, n-pages, delay
(ms per frame) and loop (0 = forever) metadata; this tool keeps them consistent.
Measured with libvips 8.19: GIF stores delays in 10 ms steps (55 -> 60, 5 -> 0); WebP
keeps milliseconds but a 5 ms delay read back as 100. Keep delays >= 20 ms.

Examples:
  python3 scripts/animate.py f1.png f2.png f3.png -o anim.gif --delay 200
  python3 scripts/animate.py shots/*.jpg -o slideshow.webp --delay 1500 --fit 800x600 --background "#000000"
  python3 scripts/animate.py anim.gif -o anim.webp
  python3 scripts/animate.py anim.gif -o fast.gif --speed 2
  python3 scripts/animate.py anim.gif -o back.gif --reverse --loop 3
  python3 scripts/animate.py anim.webp -o small.webp --fit 200x200
  python3 scripts/animate.py anim.gif --extract --out-dir frames/ --format png
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "transform", "inputs": ["image"], "outputs": ["image"], "visual_check": True}
ANIM_SUFFIXES = {".gif", ".webp"}


def build_parser():
    ap = C.Parser(prog="animate.py", description=__doc__)
    ap.add_argument("inputs", nargs="+", help="frames to assemble, or one animated image")
    ap.add_argument("-o", "--output", help="output .gif or .webp (assemble / rewrite modes)")
    ap.add_argument("--extract", action="store_true", help="write each frame to --out-dir")
    ap.add_argument("--out-dir", help="directory for --extract (default: <stem>_frames next to the input)")
    ap.add_argument("--format", default="png", help="frame file format for --extract (default png)")
    ap.add_argument("--delay", help="ms per frame: one value for all, or a comma list (one per frame)")
    ap.add_argument("--speed", type=float, help="divide every delay by this (2 = twice as fast)")
    ap.add_argument("--reverse", action="store_true", help="play the frames backwards")
    ap.add_argument("--loop", type=int, help="times to play, 0 = forever (default: keep, or 0 when assembling)")
    ap.add_argument("--fit", help="WxH: fit every frame inside this box (assemble: canvas size, default first frame)")
    ap.add_argument("--background", default="#00000000", help="padding colour when frames differ in shape (default transparent)")
    ap.add_argument("-q", "--quality", type=int, help="WebP quality (default 80)")
    ap.add_argument("--lossless", action="store_true", help="lossless WebP")
    C.add_common(ap)
    return ap


def parse_delays(text, n):
    try:
        vals = [int(v) for v in str(text).split(",") if v.strip()]
    except ValueError:
        C.die(f"bad --delay: {text}", hint="milliseconds, e.g. --delay 100 or --delay 100,100,500")
    if len(vals) == 1:
        vals = vals * n
    if len(vals) != n:
        C.die(f"--delay has {len(vals)} values for {n} frames")
    if any(v < 0 for v in vals):
        C.die("--delay values must be >= 0")
    return vals


def load_all(path):
    pyvips = C.vips()
    try:
        return pyvips.Image.new_from_file(path, n=-1)
    except pyvips.Error:
        return pyvips.Image.new_from_file(path)          # loader without n= (jpeg, png): one frame


def rgba(im):
    im = C.to_srgb(im)
    return im if im.hasalpha() else im.addalpha()


def fit_frame(im, w, h, bg):
    pyvips = C.vips()
    im = rgba(im).thumbnail_image(w, height=h)
    if (im.width, im.height) == (w, h):
        return im
    colour = (bg + [255])[:4] if len(bg) == 3 else bg[:4]
    canvas = (pyvips.Image.black(w, h, bands=4) + colour).cast("uchar").copy(interpretation="srgb")
    x, y = (w - im.width) // 2, (h - im.height) // 2
    return canvas.composite(im, "over", x=x, y=y)


def check_delays(delays, suffix):
    if suffix == ".gif" and any(d % 10 for d in delays):
        C.warn("GIF stores delays in 10 ms steps: they will be rounded")
    if any(d < 20 for d in delays):
        C.warn("delays under 20 ms are unreliable (GIF rounds 5 ms to 0, WebP read a 5 ms delay back as 100)")


def write_anim(frames, delays, loop, dst, args):
    pyvips = C.vips()
    suffix = Path(dst).suffix.lower()
    strip = frames[0].pagejoin(frames[1:]) if len(frames) > 1 else frames[0].copy()
    strip = strip.copy()
    strip.set_type(pyvips.GValue.gint_type, "page-height", frames[0].height)
    strip.set_type(pyvips.GValue.gint_type, "n-pages", len(frames))
    strip.set_type(pyvips.GValue.array_int_type, "delay", delays)
    strip.set_type(pyvips.GValue.gint_type, "loop", loop)
    check_delays(delays, suffix)
    C.plan("write animation", path=dst, frames=len(frames), width=frames[0].width,
           height=frames[0].height, delay=delays, loop=loop)
    extra = {}
    if suffix == ".webp" and args.lossless:
        extra["lossless"] = True
    C.save(strip, dst, quality=args.quality, keep="none", **extra)


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    if args.speed is not None and not args.speed > 0:
        C.die("--speed must be greater than 0")
    if args.loop is not None and args.loop < 0:
        C.die("--loop must be >= 0 (0 = forever)")
    if getattr(args, "quality", None) is not None and not 1 <= args.quality <= 100:
        C.die("-q/--quality must be between 1 and 100")
    files = [C.in_path(p) for p in args.inputs]
    pyvips = C.vips()
    bg = C.parse_colour(args.background)

    if args.extract:
        if len(files) != 1:
            C.die("--extract takes one animated input")
        src = files[0]
        im = load_all(src)
        frames = im.pagesplit() if im.get_n_pages() > 1 else [im]
        outdir = Path(args.out_dir or Path(src).parent / f"{Path(src).stem}_frames")
        fmt = args.format.lstrip(".").lower()
        width = max(3, len(str(len(frames))))
        paths = [C.out_path(str(outdir / f"{Path(src).stem}_f{i + 1:0{width}d}.{fmt}")) for i in range(len(frames))]
        for fr, dst in zip(frames, paths):
            C.save(fr, dst, quality=args.quality, keep="none")
        delays = im.get("delay") if "delay" in im.get_fields() else None
        return C.emit(frames=len(frames), delay=delays)

    if not args.output:
        C.die("give -o OUTPUT.gif|.webp (or --extract)")
    dst = args.output
    if Path(C.plain_path(dst)).suffix.lower() not in ANIM_SUFFIXES:
        C.die(f"animations are written as .gif or .webp, not {Path(dst).suffix or 'no suffix'}")

    if len(files) > 1:                                       # assemble
        stills = [pyvips.Image.new_from_file(f).autorot() for f in files]
        if args.fit:
            w, h = C.parse_size(args.fit)
        else:
            w, h = stills[0].width, stills[0].height
        frames = [fit_frame(s, w, h, bg) for s in stills]
        delays = parse_delays(args.delay or "100", len(frames))
        loop = 0 if args.loop is None else args.loop
    else:                                                    # rewrite one animation
        im = load_all(files[0])
        n = im.get_n_pages()
        if n < 2:
            C.die(f"{files[0]} has one frame", hint="give several frames to assemble, or a GIF/WebP animation")
        frames = [rgba(f) for f in im.pagesplit()]
        fields = im.get_fields()
        delays = list(im.get("delay")) if "delay" in fields else [100] * n
        loop = im.get("loop") if "loop" in fields else 0
        if args.delay:
            delays = parse_delays(args.delay, n)
        if args.loop is not None:
            loop = args.loop
        if args.fit:
            w, h = C.parse_size(args.fit)
            frames = [f.thumbnail_image(w, height=h) for f in frames]
            fw, fh = frames[0].width, frames[0].height
            frames = [f if (f.width, f.height) == (fw, fh) else fit_frame(f, fw, fh, bg) for f in frames]
    if args.speed:
        if args.speed <= 0:
            C.die("--speed must be > 0")
        delays = [max(10, round(d / args.speed)) for d in delays]
    if args.reverse:
        frames, delays = frames[::-1], delays[::-1]
    write_anim(frames, delays, loop, C.out_path(dst), args)
    return C.emit(frames=len(frames), delay=delays, loop=loop)


if __name__ == "__main__":
    C.run(main)
