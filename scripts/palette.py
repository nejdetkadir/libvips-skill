#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyvips>=2.2"]
# ///
"""Extract the dominant colours of an image (hex + share), its average colour, perceived luminance and the text colour that reads best on top of it.

The image is shrunk to about 100x100 with thumbnail (fast, colour managed), transparent
pixels are ignored, colours are counted in 16 levels per channel and close boxes are
merged; the result is deterministic. `text_colour` is black or white, whichever has the
higher WCAG contrast against the average colour (use it for captions over a photo,
placeholder backgrounds, theme colours).

Examples:
  python3 scripts/palette.py photo.jpg
  python3 scripts/palette.py photo.jpg --colours 8 --json
  python3 scripts/palette.py logo.png --swatch swatch.png
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

META = {"role": "analysis", "inputs": ["image"], "outputs": ["json", "image"], "visual_check": False}


def build_parser():
    ap = C.Parser(prog="palette.py", description=__doc__)
    ap.add_argument("input", help="image file")
    ap.add_argument("-k", "--colours", "--colors", type=int, default=5, help="number of dominant colours (default 5)")
    ap.add_argument("--merge", type=float, default=48.0,
                    help="merge colour boxes closer than this RGB distance (default 48)")
    ap.add_argument("--swatch", help="write a strip of the colours, widths proportional to their share")
    C.add_common(ap)
    return ap


def hexcol(rgb):
    return "#" + "".join(f"{int(round(v)):02x}" for v in rgb)


def rel_luminance(rgb):
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(l1, l2):
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def main():
    args = build_parser().parse_args()
    C.apply_common(args)
    src = C.in_path(args.input)
    if args.colours < 1 or args.colours > 64:
        C.die("--colours must be 1..64")
    if args.merge < 0:
        C.die("--merge must be >= 0")
    if args.swatch:
        C.out_path(args.swatch)
    pyvips = C.vips()
    im = C.thumbnail(src, 100, height=100, output_profile="srgb")
    im = C.to_srgb(im)
    if im.bands < 3:
        im = im.colourspace("srgb")
    C.plan("palette", input=src, colours=args.colours, sample=[im.width, im.height])
    if args.dry_run:
        return C.emit()

    nb = im.bands
    data = bytes(im.write_to_memory())        # cffi buffer -> bytes so indexing yields ints
    alpha = im.hasalpha()
    boxes = {}
    for i in range(0, len(data), nb):
        if alpha and data[i + nb - 1] < 128:
            continue
        r, g, b = data[i], data[i + 1], data[i + 2]
        key = (r >> 4, g >> 4, b >> 4)
        e = boxes.get(key)
        if e is None:
            boxes[key] = [1, r, g, b]
        else:
            e[0] += 1; e[1] += r; e[2] += g; e[3] += b
    total = sum(e[0] for e in boxes.values())
    if total == 0:
        C.die("image is fully transparent: no colours to measure")
    # boxes sorted by count (ties by key, so the order is deterministic), then greedy merge
    clusters = []
    for key, (n, r, g, b) in sorted(boxes.items(), key=lambda kv: (-kv[1][0], kv[0])):
        mean = (r / n, g / n, b / n)
        for c in clusters:
            cm = (c[1] / c[0], c[2] / c[0], c[3] / c[0])
            if sum((x - y) ** 2 for x, y in zip(mean, cm)) ** 0.5 < args.merge:
                c[0] += n; c[1] += r; c[2] += g; c[3] += b
                break
        else:
            clusters.append([n, r, g, b])
    clusters.sort(key=lambda c: -c[0])
    colours = []
    for n, r, g, b in clusters[:args.colours]:
        rgb = [r / n, g / n, b / n]
        colours.append({"hex": hexcol(rgb), "rgb": [int(round(v)) for v in rgb], "share_pct": round(n / total * 100, 2)})
    avg = [sum(e[i] for e in boxes.values()) / total for i in (1, 2, 3)]
    lum = rel_luminance(avg)
    text = "#000000" if contrast(lum, 0.0) >= contrast(lum, 1.0) else "#ffffff"
    result = {"colours": colours, "average": {"hex": hexcol(avg), "rgb": [int(round(v)) for v in avg]},
              "luminance": round(lum, 4), "is_dark": text == "#ffffff", "text_colour": text,
              "text_contrast": round(max(contrast(lum, 0.0), contrast(lum, 1.0)), 2),
              "pixels_counted": total}
    if args.swatch:
        height = 80
        width = max(600, len(colours))                 # at least 1 px per colour
        share_sum = sum(c["share_pct"] for c in colours) or 1
        # largest-remainder rounding: every colour gets 1 px, the rest is split by share and the
        # widths sum exactly to `width` (plain rounding overshot and made the last block negative)
        spare = width - len(colours)
        exact = [spare * c["share_pct"] / share_sum for c in colours]
        widths = [1 + int(e) for e in exact]
        left = width - sum(widths)
        for i in sorted(range(len(colours)), key=lambda i: (-(exact[i] - int(exact[i])), i))[:left]:
            widths[i] += 1
        blocks = [(pyvips.Image.black(w, height) + c["rgb"]).cast("uchar").copy(interpretation="srgb")
                  for w, c in zip(widths, colours)]
        strip = blocks[0]
        for blk in blocks[1:]:          # join, not arrayjoin: arrayjoin pads every cell to the widest
            strip = strip.join(blk, "horizontal")
        C.save(strip, args.swatch, keep="none")
    if not args.json:
        print("  ".join(f"{c['hex']} {c['share_pct']}%" for c in colours))
        print(f"average {result['average']['hex']}  luminance {result['luminance']}  text {text}")
    return C.emit(palette=result)


if __name__ == "__main__":
    C.run(main)
