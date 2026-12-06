"""Analysis and verification tools: compare, palette, metadata, look, check."""
import unittest
from pathlib import Path

from _fixtures import ImageTestCase, pyvips, run_json, tool


class AnalysisCompare(ImageTestCase):
    def test_identical_images(self):
        m = run_json("compare.py", self.photo, self.photo)["metrics"]
        self.assertTrue(m["identical"])
        self.assertTrue(m["similar"])
        self.assertEqual(m["de00_mean"], 0)
        self.assertIsNone(m["psnr_db"])          # infinite PSNR is reported as null

    def test_png_and_jpeg_of_same_pixels_are_similar(self):
        m = run_json("compare.py", self.png, self.photo)["metrics"]
        self.assertFalse(m["identical"])
        self.assertLess(m["de00_mean"], 1.0)
        self.assertGreater(m["psnr_db"], 35)

    def test_changed_area_share_matches_the_drawn_square(self):
        # photo2 = photo with a 50x50 red square: 2500 of 240000 pixels (1.04 %), plus JPEG noise at its edges
        m = run_json("compare.py", self.photo, self.photo2, "--threshold", "40")["metrics"]
        self.assertAlmostEqual(m["changed_pixels_pct"], 2500 / 240000 * 100, delta=0.4)
        self.assertGreater(m["de00_max"], 30)

    def test_size_mismatch_needs_resize(self):
        small = self.out("small.png")
        tool("thumbnail.py", self.photo, "-s", "300", "-o", small)
        self.assertFailed(run_json("compare.py", self.photo, small, check=False), "input")
        m = run_json("compare.py", self.photo, small, "--resize")["metrics"]
        self.assertTrue(m["resized"])
        self.assertLess(m["de00_mean"], 3)

    def test_rotated_compares_upright(self):
        up = self.out("up.png")
        self.load(self.rotated).autorot().write_to_file(up)
        self.assertLess(run_json("compare.py", self.rotated, up)["metrics"]["de00_mean"], 0.5)

    def test_fail_over_exits_1_with_metrics(self):
        doc = run_json("compare.py", self.photo, self.photo2, "--fail-over", "0.01", check=False)
        self.assertFailed(doc, "verification")
        self.assertIn("de00_mean", doc["error"]["details"])

    def test_diff_and_side_by_side_images(self):
        doc = run_json("compare.py", self.photo, self.photo2, "--diff", self.out("d.png"),
                       "--side-by-side", self.out("s.jpg"))
        self.assertSize(self.out("d.png"), 600, 400)
        self.assertSize(self.out("s.jpg"), 600 * 3 + 16, 400)
        r, g, b = self.load(self.out("d.png"))(125, 125)          # inside the square: red
        self.assertEqual((r, g, b), (255, 0, 0))
        self.assertEqual(len(doc["outputs"]), 2)


class AnalysisPalette(ImageTestCase):
    def solid(self, rgb, name="solid.png"):
        p = self.out(name)
        (pyvips.Image.black(64, 64) + rgb).cast("uchar").copy(interpretation="srgb").write_to_file(p)
        return p

    def test_solid_colour(self):
        pal = run_json("palette.py", self.solid([18, 120, 200]))["palette"]
        self.assertEqual(pal["colours"][0]["hex"], "#1278c8")
        self.assertEqual(pal["colours"][0]["share_pct"], 100.0)
        self.assertEqual(pal["average"]["rgb"], [18, 120, 200])

    def test_text_colour_choice(self):
        self.assertEqual(run_json("palette.py", self.solid([250, 250, 240], "l.png"))["palette"]["text_colour"], "#000000")
        dark = run_json("palette.py", self.solid([20, 20, 40], "d.png"))["palette"]
        self.assertEqual(dark["text_colour"], "#ffffff")
        self.assertTrue(dark["is_dark"])

    def test_transparent_pixels_ignored(self):
        pal = run_json("palette.py", self.logo)["palette"]       # white text on transparent
        self.assertEqual(pal["colours"][0]["hex"], "#ffffff")

    def test_deterministic_and_swatch(self):
        a = run_json("palette.py", self.photo, "-k", "4")["palette"]
        b = run_json("palette.py", self.photo, "-k", "4", "--swatch", self.out("sw.png"))["palette"]
        self.assertEqual(a["colours"], b["colours"])
        self.assertLessEqual(len(a["colours"]), 4)
        self.assertAlmostEqual(sum(c["share_pct"] for c in a["colours"]), 100, delta=50)
        self.assertSize(self.out("sw.png"), 600, 80)


class AnalysisMetadata(ImageTestCase):
    def gps_jpeg(self):
        p = self.out("gps.jpg")
        im = self.load(self.rotated).copy()
        for k, v in [("exif-ifd3-GPSLatitudeRef", "N"), ("exif-ifd3-GPSLatitude", "41/1 0/1 0/1"),
                     ("exif-ifd3-GPSLongitudeRef", "E"), ("exif-ifd3-GPSLongitude", "29/1 0/1 0/1")]:
            im.set_type(pyvips.GValue.gstr_type, k, v)
        im.write_to_file(p)
        return p

    def test_show(self):
        md = run_json("metadata.py", self.gps_jpeg())["metadata"]
        self.assertTrue(md["has_gps"])
        self.assertEqual(md["gps"]["GPSLatitudeRef"], "N")
        self.assertEqual(md["orientation"], 6)

    def test_strip_removes_exif(self):
        doc = run_json("metadata.py", self.gps_jpeg(), "--strip", "-o", self.out("s.jpg"))
        self.assertEqual(doc["metadata"]["exif_bytes"], 0)
        self.assertNotIn("exif-data", self.load(self.out("s.jpg")).get_fields())

    def test_remove_gps_keeps_other_exif(self):
        doc = run_json("metadata.py", self.gps_jpeg(), "--remove-gps", "-o", self.out("g.jpg"))
        self.assertFalse(doc["metadata"]["has_gps"])
        self.assertGreater(doc["metadata"]["exif_bytes"], 0)
        self.assertEqual(len(doc["removed_fields"]), 4)

    def test_orientation_reset_rotates_pixels(self):
        run_json("metadata.py", self.rotated, "--orientation", "reset", "-o", self.out("u.jpg"))
        im = self.load(self.out("u.jpg"))
        self.assertEqual((im.width, im.height), (400, 600))
        self.assertEqual(im.get("orientation") if "orientation" in im.get_fields() else 1, 1)

    def test_copyright_artist_dpi(self):
        doc = run_json("metadata.py", self.png, "--copyright", "ACME 2026", "--artist", "Jane Doe",
                       "--set-dpi", "300", "-o", self.out("t.png"))
        md = doc["metadata"]
        self.assertEqual(md["exif"]["Copyright"], "ACME 2026")
        self.assertEqual(md["exif"]["Artist"], "Jane Doe")
        self.assertEqual(md["dpi"], [300.0, 300.0])

    def test_refusals(self):
        self.assertFailed(run_json("metadata.py", self.photo, "--copyright", "x", "-o", self.out("x.tif"), check=False), "input")
        self.assertFailed(run_json("metadata.py", self.photo, "--set-dpi", "300", "-o", self.out("x.webp"), check=False), "input")
        self.assertFailed(run_json("metadata.py", self.photo, "-o", self.out("x.jpg"), check=False), "input")


class AnalysisLook(ImageTestCase):
    def test_grid_dimensions(self):
        doc = run_json("look.py", self.photo, self.logo, self.anim, self.svg, self.rotated,
                       "--size", "100", "--columns", "3", "-o", self.out("sheet.png"))
        self.assertEqual(doc["images"], 5)
        im = self.load(self.out("sheet.png"))
        self.assertEqual(im.width, 3 * 100 + 2 * 6)
        self.assertGreater(im.height, 2 * 100)               # two rows plus captions

    def test_no_labels_exact_size_and_pair(self):
        run_json("look.py", self.photo, self.photo2, "--size", "120", "--no-labels", "-o", self.out("p.jpg"))
        self.assertSize(self.out("p.jpg"), 2 * 120 + 6, 120)

    def test_broken_file_gets_an_error_cell(self):
        doc = run_json("look.py", self.photo, self.notimage, "--size", "80", "-o", self.out("e.png"))
        self.assertEqual(doc["status"], "completed")


class AnalysisCheck(ImageTestCase):
    def test_all_pass(self):
        doc = run_json("check.py", self.photo, "--max-pixels", "1M", "--formats", "jpg,png",
                       "--require-srgb", "--no-alpha", "--no-progressive", "--decode")
        self.assertTrue(doc["ok"])
        self.assertTrue(all(c["ok"] for c in doc["files"][0]["checks"].values()))

    def test_max_pixels_bomb_guard_skips_decode(self):
        doc = run_json("check.py", self.photo, "--max-pixels", "100k", "--decode", check=False)
        self.assertFailed(doc, "input")
        checks = doc["error"]["details"][0]["checks"]
        self.assertFalse(checks["max_pixels"]["ok"])
        self.assertEqual(checks["max_pixels"]["value"], 240000)
        self.assertIn("skipped", checks["decodes"]["value"])

    def test_truncated_detected_only_with_decode(self):
        self.assertTrue(run_json("check.py", self.truncated)["ok"])         # header is fine
        doc = run_json("check.py", self.truncated, "--decode", check=False)
        self.assertFailed(doc, "input")
        self.assertFalse(doc["error"]["details"][0]["checks"]["decodes"]["ok"])

    def test_not_an_image(self):
        doc = run_json("check.py", self.notimage, check=False)
        self.assertFalse(doc["error"]["details"][0]["checks"]["readable"]["ok"])

    def test_flags(self):
        doc = run_json("check.py", self.progressive, self.logo, self.anim, self.cmyk,
                       "--no-progressive", "--no-alpha", "--no-animation", "--require-srgb", check=False)
        by = {Path(r["path"]).name: r for r in doc["error"]["details"]}
        self.assertFalse(by["progressive.jpg"]["checks"]["not_progressive"]["ok"])
        self.assertFalse(by["logo.png"]["checks"]["no_alpha"]["ok"])
        self.assertFalse(by["anim.gif"]["checks"]["single_frame"]["ok"])
        self.assertFalse(by["cmyk.jpg"]["checks"]["srgb"]["ok"])

    def test_formats_and_bytes(self):
        doc = run_json("check.py", self.photo, self.png, "--formats", "jpeg", "--max-bytes", "1k", check=False)
        by = {Path(r["path"]).name: r for r in doc["error"]["details"]}
        self.assertTrue(by["photo.jpg"]["checks"]["format"]["ok"])
        self.assertFalse(by["photo.png"]["checks"]["format"]["ok"])
        self.assertFalse(by["photo.jpg"]["checks"]["max_bytes"]["ok"])

    def test_untrusted_loader(self):
        doc = run_json("check.py", self.pdf, self.photo, "--untrusted", check=False)
        by = {Path(r["path"]).name: r for r in doc["error"]["details"]}
        self.assertFalse(by["doc.pdf"]["checks"]["trusted_loader"]["ok"])
        self.assertTrue(by["photo.jpg"]["checks"]["trusted_loader"]["ok"])

    def test_rotated_limits_use_upright_size(self):
        doc = run_json("check.py", self.rotated, "--max-width", "450", "--max-height", "650")
        self.assertEqual((doc["files"][0]["width"], doc["files"][0]["height"]), (400, 600))



def _solid(path, w, h, rgb, bands=3):
    im = (pyvips.Image.black(w, h, bands=bands) + rgb).cast("uchar").copy(interpretation="srgb")
    im.write_to_file(path)
    return path


class AnalysisCompareOptions(ImageTestCase):
    def test_max_de_decides_similar(self):
        loose = run_json("compare.py", self.photo, self.photo2, "--max-de", "100")
        strict = run_json("compare.py", self.photo, self.photo2, "--max-de", "0")
        self.assertTrue(loose["metrics"]["similar"]); self.assertFalse(strict["metrics"]["similar"])

    def test_negative_thresholds_refused(self):
        for args in (["--max-de", "-1"], ["--fail-over", "-1"], ["--threshold", "-1"]):
            self.assertFailed(run_json("compare.py", self.photo, self.photo2, *args, check=False), "input")

    def test_fail_over_help_names_the_real_kind(self):
        self.assertIn("kind verification", tool("compare.py", "--help").stdout)


class AnalysisPaletteOptions(ImageTestCase):
    def test_swatch_widths_sum_exactly_with_many_colours(self):
        doc = run_json("palette.py", self.photo, "-k", "64", "--merge", "0", "--swatch", self.out("sw.png"))
        o = doc["outputs"][0]
        self.assertEqual(o["width"], max(600, len(doc["palette"]["colours"])))
        self.assertEqual(o["height"], 80)

    def test_merge_reduces_colours_and_is_validated(self):
        many = run_json("palette.py", self.photo, "-k", "20", "--merge", "0")["palette"]["colours"]
        few = run_json("palette.py", self.photo, "-k", "20", "--merge", "200")["palette"]["colours"]
        self.assertLess(len(few), len(many))
        self.assertFailed(run_json("palette.py", self.photo, "--merge", "-1", check=False), "input")


class AnalysisMetadataOptions(ImageTestCase):
    def test_keep_values_validated(self):
        self.assertFailed(run_json("metadata.py", self.rotated, "--keep", "bogus", "-o", self.out("x.jpg"), check=False), "input")
        self.assertFailed(run_json("metadata.py", self.rotated, "--keep", "icc:nope", "-o", self.out("y.jpg"), check=False), "input")

    def test_keep_icc_drops_exif(self):
        run_json("metadata.py", self.rotated, "--keep", "icc", "-o", self.out("k.jpg"))
        self.assertNotIn("exif-data", self.load(self.out("k.jpg")).get_fields())

    def test_description_written(self):
        run_json("metadata.py", self.photo, "--description", "A test photo", "-o", self.out("d.jpg"))
        self.assertIn("A test photo", self.load(self.out("d.jpg")).get("exif-ifd0-ImageDescription"))

    def test_xmp_is_printed(self):
        xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/></x:xmpmeta>'
        im = self.load(self.photo).copy()
        im.set_type(pyvips.GValue.blob_type, "xmp-data", xmp)
        im.write_to_file(self.out("x.jpg"))
        doc = run_json("metadata.py", self.out("x.jpg"), "--xmp")
        self.assertIn("xmpmeta", doc["metadata"]["xmp"])

    def test_conflicts_and_unsupported_targets(self):
        self.assertFailed(run_json("metadata.py", self.photo, "--strip", "--keep", "icc", "-o", self.out("a.jpg"), check=False), "input")
        self.assertFailed(run_json("metadata.py", self.photo, "--keep", "icc", "--artist", "X", "-o", self.out("b.jpg"), check=False), "input")
        for ext in ("gif", "webp", "avif"):
            self.assertFailed(run_json("metadata.py", self.photo, "--set-dpi", "300", "-o", self.out(f"c.{ext}"), check=False), "input")

    def test_set_dpi_on_jxl_is_stored(self):
        from _fixtures import can_encode
        if not can_encode("jxl"):
            self.skipTest("no JXL encoder")
        # never silently wrong: either the DPI is really stored (libvips 8.19) or the tool fails
        # with kind verification and leaves no file (libvips 8.15.1 does not store DPI in JXL)
        doc = run_json("metadata.py", self.photo, "--set-dpi", "300", "-o", self.out("d.jxl"), check=False)
        if doc["status"] == "completed":
            self.assertAlmostEqual(self.load(self.out("d.jxl")).xres * 25.4, 300, delta=0.5)
        else:
            self.assertFailed(doc, "verification")
            self.assertFalse(Path(self.out("d.jxl")).exists())

    def test_bracketed_filename_is_literal(self):
        import shutil
        src = self.out("scan [2].jpg"); shutil.copy(self.rotated, src)
        out = self.out("clean [2].jpg")
        doc = run_json("metadata.py", src, "--strip", "-o", out)
        self.assertEqual(doc["outputs"][0]["path"], out)
        self.assertTrue(Path(out).exists())
        self.assertNotIn("exif-data", self.load(out).get_fields())
        self.assertIn("exif-data", self.load(src).get_fields())          # input untouched


class AnalysisLookOptions(ImageTestCase):
    def test_columns_and_limit_validated(self):
        self.assertFailed(run_json("look.py", self.photo, "--columns", "0", "-o", self.out("a.png"), check=False), "input")
        self.assertFailed(run_json("look.py", self.photo, self.png, "--limit", "1", "-o", self.out("b.png"), check=False), "input")

    def test_recursive(self):
        import shutil
        d = Path(self.out("d")); (d / "sub").mkdir(parents=True)
        shutil.copy(self.photo, d / "a.jpg"); shutil.copy(self.png, d / "sub" / "b.png")
        self.assertEqual(run_json("look.py", str(d), "-o", self.out("f.png"))["images"], 1)
        self.assertEqual(run_json("look.py", str(d), "-r", "-o", self.out("r.png"))["images"], 2)

    def test_rerun_on_a_folder_ignores_its_own_sheet(self):
        import shutil
        d = Path(self.out("d")); d.mkdir()
        shutil.copy(self.photo, d / "a.jpg"); shutil.copy(self.png, d / "b.png")
        first = run_json("look.py", str(d))
        self.assertTrue(Path(first["outputs"][0]["path"]).parent == d)
        second = run_json("look.py", str(d), "--overwrite")
        self.assertEqual((first["images"], second["images"]), (2, 2))

    def test_no_checker_uses_background(self):
        run_json("look.py", self.logo, "--no-checker", "--background", "#ff00ff", "--no-labels", "-o", self.out("c.png"))
        r, g, b = self.load(self.out("c.png"))(0, 0)[:3]
        self.assertEqual((r, g, b), (255, 0, 255))


class AnalysisProbeOptions(ImageTestCase):
    def test_all_lists_metadata(self):
        img = run_json("probe.py", self.rotated, "--all")["images"][0]
        self.assertEqual(img["metadata"]["orientation"], 6)
        self.assertTrue(img["metadata"]["exif-data"].endswith("bytes>"))

    def test_compact_is_one_line_per_file(self):
        lines = [l for l in tool("probe.py", self.photo, self.png, "--compact").stdout.splitlines() if l.strip()]
        self.assertEqual(len(lines), 2)
        import json
        self.assertEqual(json.loads(lines[1])["width"], 600)

    def test_unknown_field(self):
        p = tool("probe.py", self.photo, "--field", "nope", "--json", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("no field", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
