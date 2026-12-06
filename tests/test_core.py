"""Shared behaviour every tool promises (via probe + thumbnail), and the thumbnail tool itself."""
import json
import os
import unittest
from pathlib import Path

from _fixtures import ImageTestCase, run_json, tool


class SharedPolicy(ImageTestCase):
    def test_missing_input_is_an_input_error_with_json(self):
        doc = run_json("thumbnail.py", self.out("nope.jpg"), "-o", self.out("x.jpg"), check=False)
        self.assertFailed(doc, "input")
        self.assertEqual(doc["error"]["code"], "INPUT_INVALID")

    def test_usage_error_exits_2_with_json(self):
        doc = run_json("thumbnail.py", check=False)
        self.assertFailed(doc, "usage")
        self.assertEqual(doc["_exit"], 2)

    def test_output_equal_to_input_is_refused_even_with_overwrite(self):
        doc = run_json("thumbnail.py", self.photo, "-o", self.photo, "--overwrite", check=False)
        self.assertFailed(doc, "refused")

    def test_existing_output_needs_overwrite(self):
        out = self.out("t.jpg")
        run_json("thumbnail.py", self.photo, "-s", "50", "-o", out)
        doc = run_json("thumbnail.py", self.photo, "-s", "50", "-o", out, check=False)
        self.assertFailed(doc, "refused")
        self.assertIn("--overwrite", doc["error"]["hint"])
        doc = run_json("thumbnail.py", self.photo, "-s", "60", "-o", out, "--overwrite")
        self.assertEqual(doc["outputs"][0]["width"], 60)

    def test_dry_run_writes_nothing(self):
        out = self.out("dry.png")
        doc = run_json("thumbnail.py", self.photo, "-s", "50", "-o", out, "--dry-run")
        self.assertEqual(doc["status"], "planned")
        self.assertTrue(doc["outputs"][0]["would_write"])
        self.assertFalse(os.path.exists(out))

    def test_roots_sandbox_refuses_outside_paths(self):
        doc = run_json("thumbnail.py", self.photo, "-o", self.out("x.jpg"), check=False,
                       env={"LIBVIPS_SKILL_ROOTS": str(Path(self.out("x")).parent / "elsewhere")})
        self.assertFailed(doc, "refused")

    def test_not_an_image_is_a_vips_error(self):
        doc = run_json("thumbnail.py", self.notimage, "-o", self.out("x.jpg"), check=False)
        self.assertFailed(doc, "vips")

    def test_untrusted_mode_blocks_pdf(self):
        doc = run_json("thumbnail.py", self.pdf, "-o", self.out("x.png"), check=False,
                       env={"LIBVIPS_SKILL_UNTRUSTED": "1"})
        self.assertFailed(doc, "vips")
        self.assertIn("UNTRUSTED", doc["error"].get("hint", ""))

    def test_success_document_describes_the_decoded_output(self):
        doc = run_json("thumbnail.py", self.photo, "-s", "80", "-o", self.out("a.webp"))
        o = doc["outputs"][0]
        self.assertEqual((o["status"] if "status" in o else doc["status"]), "completed")
        self.assertEqual(o["loader"], "webpload")
        self.assertGreater(o["bytes"], 0)


class Probe(ImageTestCase):
    def test_rotated_reports_upright_size(self):
        doc = run_json("probe.py", self.rotated)
        img = doc["images"][0]
        self.assertEqual(img["orientation"], 6)
        self.assertEqual((img["upright_width"], img["upright_height"]), (400, 600))

    def test_animation_pages_and_delay(self):
        img = run_json("probe.py", self.anim)["images"][0]
        self.assertEqual(img["pages"], 4)
        self.assertEqual(img["height"], 120)
        self.assertEqual(img["delay_ms"], [100] * 4)

    def test_progressive_and_cmyk_flags(self):
        imgs = run_json("probe.py", self.progressive, self.cmyk)["images"]
        self.assertTrue(imgs[0]["interlaced"])
        self.assertEqual(imgs[1]["interpretation"], "cmyk")

    def test_field_output(self):
        p = tool("probe.py", self.photo, "--field", "width")
        self.assertEqual(p.stdout.strip(), "600")

    def test_stats(self):
        img = run_json("probe.py", self.logo, "--stats")["images"][0]
        self.assertEqual(img["stats"][-1]["max"], 255.0)     # alpha band


class Thumbnail(ImageTestCase):
    def test_fit_inside_box(self):
        doc = run_json("thumbnail.py", self.photo, "-s", "300", "-o", self.out("t.jpg"))
        self.assertEqual((doc["outputs"][0]["width"], doc["outputs"][0]["height"]), (300, 200))

    def test_exif_rotation_applied(self):
        self.assertEqual(run_json("thumbnail.py", self.rotated, "-s", "300", "-o", self.out("t.jpg"))
                         ["outputs"][0]["height"], 300)
        self.assertSize(self.out("t.jpg"), 200, 300)

    def test_crop_fills_box(self):
        run_json("thumbnail.py", self.photo, "-s", "150x150", "--crop", "attention", "-o", self.out("c.webp"))
        self.assertSize(self.out("c.webp"), 150, 150)

    def test_width_only_and_height_only(self):
        run_json("thumbnail.py", self.photo, "-s", "120x", "-o", self.out("w.png"))
        self.assertSize(self.out("w.png"), 120, 80)
        run_json("thumbnail.py", self.photo, "-s", "x50", "-o", self.out("h.png"))
        self.assertSize(self.out("h.png"), 75, 50)

    def test_no_upscale(self):
        run_json("thumbnail.py", self.logo, "-s", "5000", "--no-upscale", "-o", self.out("l.png"))
        logo = self.load(self.logo)
        self.assertSize(self.out("l.png"), logo.width, logo.height)

    def test_force_size(self):
        run_json("thumbnail.py", self.photo, "-s", "100x100", "--force-size", "-o", self.out("f.jpg"))
        self.assertSize(self.out("f.jpg"), 100, 100)

    def test_cmyk_becomes_srgb(self):
        doc = run_json("thumbnail.py", self.cmyk, "-s", "100", "-o", self.out("c.jpg"))
        self.assertEqual(doc["outputs"][0]["interpretation"], "srgb")

    def test_jpeg_flattens_alpha_on_background(self):
        run_json("thumbnail.py", self.logo, "-s", "200", "--background", "#ff0000", "-o", self.out("l.jpg"))
        im = self.load(self.out("l.jpg"))
        self.assertEqual(im.bands, 3)
        r, g, b = im(0, 0)
        self.assertGreater(r, 200); self.assertLess(g, 60)

    def test_animated_keeps_frames(self):
        doc = run_json("thumbnail.py", self.anim, "-s", "60", "--animated", "-o", self.out("a.webp"))
        self.assertEqual(doc["outputs"][0]["pages"], 4)
        self.assertEqual(doc["outputs"][0]["height"], 60)

    def test_directory_batch_and_name_collisions(self):
        import shutil
        src = Path(self.out("src")); src.mkdir()
        for f in (self.photo, self.png, self.logo, self.cmyk, self.anim):   # photo.jpg + photo.png collide
            shutil.copy(f, src)
        d = self.out("many")
        doc = run_json("thumbnail.py", str(src), "-s", "40", "--out-dir", d, "--jobs", "2")
        names = sorted(Path(o["path"]).name for o in doc["outputs"])
        self.assertEqual(len(names), 5)
        self.assertIn("photo-jpg_thumb.jpg", names); self.assertIn("photo-png_thumb.jpg", names)
        self.assertTrue(all(o["width"] <= 40 and o["height"] <= 40 for o in doc["outputs"]))

    def test_batch_reports_failures(self):
        import shutil
        src = Path(self.out("src")); src.mkdir()
        shutil.copy(self.photo, src); shutil.copy(self.notimage, src)
        doc = run_json("thumbnail.py", str(src), "-s", "40", "--out-dir", self.out("o"), "--jobs", "2", check=False)
        self.assertFailed(doc, "vips")
        self.assertEqual(len(doc["error"]["details"]), 1)

    def test_metadata_stripped_by_default(self):
        run_json("thumbnail.py", self.rotated, "-s", "50", "-o", self.out("s.jpg"))
        self.assertNotIn("exif-data", self.load(self.out("s.jpg")).get_fields())


class UntrustedEnvironment(ImageTestCase):
    def test_check_untrusted_keeps_the_environment_block(self):
        # check.py --untrusted used to call block_untrusted_set(False) afterwards, so a PDF
        # blocked by LIBVIPS_SKILL_UNTRUSTED was then opened and decoded by poppler anyway
        for var in ("LIBVIPS_SKILL_UNTRUSTED", "VIPS_BLOCK_UNTRUSTED"):
            with self.subTest(env=var):
                doc = run_json("check.py", self.pdf, "--untrusted", "--decode", check=False, env={var: "1"})
                self.assertFailed(doc, "input")
                files = doc["error"]["details"]
                checks = files[0]["checks"]
                self.assertFalse(checks["trusted_loader"]["ok"])
                self.assertFalse(checks.get("readable", {"ok": False})["ok"], checks)


if __name__ == "__main__":
    unittest.main()
