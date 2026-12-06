#!/usr/bin/env python3
"""Rebuild the wordmark and the plugin icon (assets/wordmark-light.png, wordmark-dark.png, icon.png).

  python3 tools/build_brand.py

Typeface: Fraunces (SIL Open Font License 1.1, Copyright 2018 The Fraunces Project Authors).
The font is not stored in this repo: it is downloaded from the official google/fonts repository
into a cache directory and its OFL.txt is checked before use.

macOS note: Homebrew's Pango renders through CoreText, which ignores fonts it was not told about
(`fontfile` included); this script registers the downloaded files in a private fonts.conf and sets
FONTCONFIG_FILE + PANGOCAIRO_BACKEND=fc before libvips starts, so the font is really used.
"""
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _common as C  # noqa: E402

pyvips = None
BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/fraunces/"
FILES = {"Fraunces.ttf": "Fraunces%5BSOFT%2CWONK%2Copsz%2Cwght%5D.ttf",
         "Fraunces-Italic.ttf": "Fraunces-Italic%5BSOFT%2CWONK%2Copsz%2Cwght%5D.ttf",
         "OFL.txt": "OFL.txt"}
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "libvips-skill" / "fonts"

INK_LIGHT, SUB_LIGHT, ACC_LIGHT = (17, 19, 24), (110, 118, 129), (232, 89, 12)
INK_DARK, ACC_DARK = (230, 237, 243), (255, 122, 61)
DPI = 600


def fetch_fonts():
    CACHE.mkdir(parents=True, exist_ok=True)
    for local, remote in FILES.items():
        p = CACHE / local
        if not p.exists():
            urllib.request.urlretrieve(BASE + remote, p)
    if "SIL Open Font License, Version 1.1" not in (CACHE / "OFL.txt").read_text():
        sys.exit("Fraunces OFL.txt does not say SIL Open Font License 1.1: refusing to use the font")
    # register both files (roman + italic) with fontconfig so one markup call can use both:
    # a single render keeps one shared baseline
    conf = CACHE / "fonts.conf"
    includes = "".join(f'<include ignore_missing="yes">{p}</include>' for p in
                       ("/opt/homebrew/etc/fonts/fonts.conf", "/usr/local/etc/fonts/fonts.conf", "/etc/fonts/fonts.conf"))
    conf.write_text(f'<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>{includes}'
                    f'<dir>{CACHE}</dir><cachedir>{CACHE}/fc-cache</cachedir></fontconfig>')
    return conf


def hexs(rgb):
    return "#%02x%02x%02x" % rgb


def render(markup):
    return pyvips.Image.text(markup, rgba=True, dpi=DPI)


def trim(im, pad):
    left, top, w, h = im.extract_band(3).find_trim(threshold=1, background=[0])
    return im.crop(left, top, w, h).embed(pad, pad, w + 2 * pad, h + 2 * pad, background=[0, 0, 0, 0])


def wordmark(ink, accent):
    return trim(render(f'<span font_family="Fraunces" weight="600" foreground="{hexs(ink)}">libvips</span>'
                       f'<span font_family="Fraunces" weight="300" style="italic" foreground="{hexs(accent)}"> skill</span>'),
                pad=8)


def main():
    global pyvips
    conf = fetch_fonts()
    os.environ["FONTCONFIG_FILE"] = str(conf)          # must be set before libvips/Pango start
    os.environ["PANGOCAIRO_BACKEND"] = "fc"
    pyvips = C.vips()
    assets = ROOT / "assets"
    light = wordmark(INK_LIGHT, ACC_LIGHT)
    dark = wordmark(INK_DARK, ACC_DARK)
    light.thumbnail_image(1400).write_to_file(str(assets / "wordmark-light.png"), compression=9)
    dark.thumbnail_image(1400).write_to_file(str(assets / "wordmark-dark.png"), compression=9)

    # 512x512 plugin icon: serif "lv" monogram with the italic accent, on ink, rounded corners
    mark = trim(render(f'<span font_family="Fraunces" weight="600" foreground="{hexs(INK_DARK)}">l</span>'
                       f'<span font_family="Fraunces" weight="300" style="italic" foreground="{hexs(ACC_DARK)}">v</span>'),
                pad=0).thumbnail_image(300, height=300)
    bg = (pyvips.Image.black(512, 512, bands=3) + list(INK_LIGHT)).cast("uchar").copy(interpretation="srgb")
    icon = bg.composite(mark, "over", x=(512 - mark.width) // 2, y=(512 - mark.height) // 2).flatten()
    if C.has_op("sdf"):
        d = pyvips.Image.sdf(512, 512, "rounded-box", a=[-0.5, -0.5], b=[511.5, 511.5], corners=[112] * 4)
        alpha = ((0.5 - d).clamp(min=0, max=1) * 255).cast("uchar")
    else:
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512"><rect width="512" height="512" rx="112" fill="#fff"/></svg>'
        alpha = pyvips.Image.svgload_buffer(svg).extract_band(3)
    icon.bandjoin(alpha).write_to_file(str(assets / "icon.png"), compression=9)
    print("wrote assets/wordmark-light.png, assets/wordmark-dark.png, assets/icon.png")


if __name__ == "__main__":
    main()
