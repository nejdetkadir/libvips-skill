#!/usr/bin/env python3
"""Rebuild assets/demo.jpg with the skill's own tools.

  python3 tools/build_demo.py

demo.jpg is made from assets/demo-source.jpg, a CC0 photo (see assets/CREDITS.md for the source,
author, license and how it was checked). The wordmark and icon come from tools/build_brand.py.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _common as C  # noqa: E402

pyvips = C.vips()


def tool(name, *args):
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / f"{name}.py"), *map(str, args), "--json", "--overwrite"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"{name} failed: {p.stdout}{p.stderr}")
    return json.loads(p.stdout)


SOURCE = ROOT / "assets" / "demo-source.jpg"

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    photo = d / "cat.jpg"
    photo.write_bytes(SOURCE.read_bytes())
    tool("thumbnail", photo, "--size", "400x400", "--crop", "attention", "-o", d / "1-thumbnail-attention.jpg")
    tool("crop", photo, "--aspect", "16:9", "-o", d / "2-crop-16x9.jpg")
    tool("avatar", photo, "--size", "400", "-o", d / "3-avatar.png")
    tool("fit", photo, "1200x630", "--mode", "blur", "-o", d / "4-fit-og-1200x630.jpg")
    tool("watermark", photo, "--text", "© libvips-skill", "-o", d / "5-watermark.jpg")
    tool("adjust", photo, "--grayscale", "--contrast", "1.15", "-o", d / "6-black-white.jpg")
    tool("palette", photo, "--colours", "6", "--swatch", d / "7-palette.png")
    files = sorted(str(p) for p in d.iterdir() if p.name[0].isdigit())
    tool("look", photo, *files, "-o", ROOT / "assets" / "demo.jpg", "--size", "300", "--columns", "4",
         "--no-checker", "--background", "#f4f4f4")
print("wrote assets/demo.jpg")
