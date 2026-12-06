"""Shared test base: synthetic images built at run time with libvips (nothing committed).

Every test module does:

    from _fixtures import ImageTestCase, tool, run_json
    class MyTests(ImageTestCase):
        def test_x(self):
            out = self.out("x.webp")
            doc = run_json("thumbnail.py", self.photo, "--size", "100", "-o", out)
            self.assertEqual(doc["outputs"][0]["width"], 100)

Tools run as real subprocesses with the same interpreter that runs the tests
(it must have pyvips). libvips missing -> the suite fails under CI=1, skips locally.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pyvips  # noqa: F401
    PYVIPS_ERROR = None
except Exception as e:  # ImportError or OSError (libvips not found)
    pyvips = None
    PYVIPS_ERROR = e

_FIX_DIR = None
_BUILT = {}


def tool(name: str, *args, check: bool = True, env: dict | None = None, timeout: int = 180):
    """Run scripts/<name> with this interpreter; returns CompletedProcess (text)."""
    cmd = [sys.executable, str(SCRIPTS / name), *map(str, args)]
    e = dict(os.environ)
    for k in ("LIBVIPS_SKILL_ROOTS", "LIBVIPS_SKILL_UNTRUSTED", "VIPS_BLOCK_UNTRUSTED"):
        e.pop(k, None)
    if env:
        e.update(env)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=e)
    if check and p.returncode != 0:
        raise AssertionError(f"{name} {' '.join(map(str, args))} exited {p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")
    return p


def run_json(name: str, *args, check: bool = True, env: dict | None = None):
    p = tool(name, *args, "--json", check=check, env=env)
    try:
        doc = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"{name}: stdout is not one JSON document:\n{p.stdout}\nstderr:\n{p.stderr}")
    doc["_exit"] = p.returncode
    doc["_stderr"] = p.stderr
    return doc


def _build_fixtures(d: Path) -> dict:
    """Small but realistic inputs. Sizes kept small so the whole suite stays fast."""
    V = pyvips.Image
    f = {}
    # colourful 600x400 "photo": perlin + worley bands, sRGB
    p = (V.perlin(600, 400, cell_size=64, seed=1) * 127 + 128).cast("uchar")
    w = (V.worley(600, 400, cell_size=50, seed=2) * 1.2).cast("uchar")
    rgb = p.bandjoin([w, p.invert()]).copy(interpretation="srgb")
    f["photo"] = str(d / "photo.jpg"); rgb.write_to_file(f["photo"], Q=90)
    rot = rgb.copy(); rot.set_type(pyvips.GValue.gint_type, "orientation", 6)
    f["rotated"] = str(d / "rotated.jpg"); rot.write_to_file(f["rotated"], Q=90)   # upright = 400x600
    f["png"] = str(d / "photo.png"); rgb.write_to_file(f["png"])
    f["progressive"] = str(d / "progressive.jpg"); rgb.write_to_file(f["progressive"], interlace=True)
    # RGBA logo: white text on transparent
    t = V.text("ACME", dpi=150, font="sans bold")
    logo = (t.new_from_image([255, 255, 255]).copy(interpretation="srgb")).bandjoin(t)
    f["logo"] = str(d / "logo.png"); logo.write_to_file(f["logo"])
    # CMYK JPEG
    f["cmyk"] = str(d / "cmyk.jpg"); rgb.icc_transform("cmyk").write_to_file(f["cmyk"])
    # 16-bit TIFF
    f["rgb16"] = str(d / "rgb16.tif"); rgb.colourspace("rgb16").write_to_file(f["rgb16"])
    # white border around the photo (for trim)
    f["bordered"] = str(d / "bordered.png")
    rgb.embed(40, 30, 680, 460, extend="white").write_to_file(f["bordered"])
    # 4-frame animated GIF 120x120
    frames = [(V.black(120, 120) + [i * 60, 255 - i * 60, 128]).cast("uchar").copy(interpretation="srgb")
              .draw_rect([255, 255, 255], 10 + i * 20, 40, 30, 30, fill=True) for i in range(4)]
    anim = frames[0].pagejoin(frames[1:])
    anim.set_type(pyvips.GValue.array_int_type, "delay", [100] * 4)
    anim.set_type(pyvips.GValue.gint_type, "loop", 0)
    f["anim"] = str(d / "anim.gif"); anim.write_to_file(f["anim"])
    # SVG
    f["svg"] = str(d / "icon.svg")
    Path(f["svg"]).write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                              '<circle cx="50" cy="50" r="45" fill="#e74c3c"/></svg>')
    # 3-page PDF (A4 at 72 dpi = 595x842)
    import make_pdf
    f["pdf"] = str(d / "doc.pdf"); make_pdf.make(f["pdf"], 3)
    # plain grey and a slightly different photo for compare
    f["photo2"] = str(d / "photo2.jpg"); rgb.draw_rect([255, 0, 0], 100, 100, 50, 50, fill=True).write_to_file(f["photo2"], Q=90)
    # corrupt / non-image
    f["notimage"] = str(d / "notimage.jpg"); Path(f["notimage"]).write_text("this is not an image")
    f["truncated"] = str(d / "truncated.jpg")
    Path(f["truncated"]).write_bytes(Path(f["photo"]).read_bytes()[:4000])
    return f


def can_encode(suffix: str) -> bool:
    try:
        img = (pyvips.Image.black(16, 16, bands=3) + [40, 80, 120]).cast("uchar").copy(interpretation="srgb")
        return len(img.write_to_buffer("." + suffix.lstrip("."))) > 0
    except Exception:
        return False


class ImageTestCase(unittest.TestCase):
    """Builds fixtures once per process; gives each test its own temp output dir."""

    @classmethod
    def setUpClass(cls):
        global _FIX_DIR
        if pyvips is None:
            if os.environ.get("CI"):
                raise AssertionError(f"pyvips/libvips unavailable in CI: {PYVIPS_ERROR}")
            raise unittest.SkipTest(f"pyvips/libvips unavailable: {PYVIPS_ERROR}")
        if not _BUILT:
            _FIX_DIR = Path(tempfile.mkdtemp(prefix="libvips-skill-fixtures-"))
            _BUILT.update(_build_fixtures(_FIX_DIR))
        for k, v in _BUILT.items():
            setattr(cls, k, v)

    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix=f"lvs-{self._testMethodName[:40]}-"))

    def tearDown(self):
        failed = any(err for _, err in getattr(self._outcome, "errors", []) if err) if hasattr(self, "_outcome") else False
        if not failed and not os.environ.get("KEEP_TEST_OUTPUT"):
            shutil.rmtree(self._tmp, ignore_errors=True)

    def out(self, name: str) -> str:
        return str(self._tmp / name)

    def load(self, path: str, **kw):
        return pyvips.Image.new_from_file(path, **kw)

    def assertSize(self, path: str, w: int, h: int):
        im = self.load(path)
        self.assertEqual((im.width, im.height), (w, h), path)

    def assertFailed(self, doc: dict, kind: str):
        self.assertEqual(doc["status"], "failed", doc)
        self.assertNotEqual(doc["_exit"], 0)
        self.assertEqual(doc["error"]["kind"], kind, doc)
