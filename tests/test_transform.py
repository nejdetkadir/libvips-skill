"""Transform tools: fit, crop, adjust, watermark, avatar. Outputs are measured, not trusted."""
import unittest
from pathlib import Path

from _fixtures import ImageTestCase, run_json


def mean(im):
    return im.avg()


class TransformFit(ImageTestCase):
    def test_cover_exact_size(self):
        doc = run_json("fit.py", self.photo, "200x200", "--mode", "cover", "-o", self.out("c.jpg"))
        self.assertEqual((doc["outputs"][0]["width"], doc["outputs"][0]["height"]), (200, 200))

    def test_cover_respects_exif_rotation(self):
        run_json("fit.py", self.rotated, "100x300", "--mode", "cover", "-o", self.out("r.jpg"))
        self.assertSize(self.out("r.jpg"), 100, 300)

    def test_contain_pads_with_colour(self):
        run_json("fit.py", self.photo, "300x300", "--mode", "contain", "--background", "#ff0000", "-o", self.out("p.png"))
        im = self.load(self.out("p.png"))
        self.assertEqual((im.width, im.height, im.bands), (300, 300, 3))
        self.assertEqual(im(150, 5)[:3], [255.0, 0.0, 0.0])        # 600x400 -> 300x200: 50 px bars top/bottom
        self.assertNotEqual(im(150, 150)[:3], [255.0, 0.0, 0.0])

    def test_contain_gravity_north(self):
        run_json("fit.py", self.photo, "300x300", "--mode", "contain", "--gravity", "north",
                 "--background", "#00ff00", "-o", self.out("n.png"))
        im = self.load(self.out("n.png"))
        self.assertNotEqual(im(150, 5)[:3], [0.0, 255.0, 0.0])
        self.assertEqual(im(150, 290)[:3], [0.0, 255.0, 0.0])

    def test_contain_transparent(self):
        run_json("fit.py", self.logo, "300x300", "--mode", "contain", "--background", "transparent", "-o", self.out("t.png"))
        im = self.load(self.out("t.png"))
        self.assertEqual(im.bands, 4)
        self.assertEqual(im(0, 0)[3], 0.0)

    def test_blur_backdrop(self):
        run_json("fit.py", self.photo, "200x400", "--mode", "blur", "-o", self.out("b.jpg"))
        im = self.load(self.out("b.jpg"))
        self.assertEqual((im.width, im.height), (200, 400))
        self.assertGreater(im.crop(0, 0, 200, 50).avg(), 10)        # backdrop, not black bars

    def test_fill_and_inside(self):
        run_json("fit.py", self.photo, "100x100", "--mode", "fill", "-o", self.out("f.jpg"))
        self.assertSize(self.out("f.jpg"), 100, 100)
        run_json("fit.py", self.photo, "300x300", "--mode", "inside", "-o", self.out("i.jpg"))
        self.assertSize(self.out("i.jpg"), 300, 200)

    def test_trim_then_contain(self):
        doc = run_json("fit.py", self.bordered, "300x300", "--trim", "--mode", "contain", "-o", self.out("t.jpg"))
        self.assertEqual(doc["trim"], {"left": 40, "top": 30, "width": 600, "height": 400})

    def test_bad_size(self):
        self.assertFailed(run_json("fit.py", self.photo, "abc", "-o", self.out("x.jpg"), check=False), "input")

    def test_bad_colour(self):
        self.assertFailed(run_json("fit.py", self.photo, "100x100", "--mode", "contain", "--background", "#zz",
                                   "-o", self.out("x.jpg"), check=False), "input")


class TransformCrop(ImageTestCase):
    def test_box_exact(self):
        doc = run_json("crop.py", self.photo, "--box", "10,20,100,50", "-o", self.out("b.png"))
        self.assertEqual(doc["crop"], {"left": 10, "top": 20, "width": 100, "height": 50})
        crop, src = self.load(self.out("b.png")), self.load(self.photo)
        self.assertEqual((crop.width, crop.height), (100, 50))
        self.assertEqual(crop(0, 0), src(10, 20))

    def test_box_is_in_upright_coordinates(self):
        run_json("crop.py", self.rotated, "--box", "0,0,400,600", "-o", self.out("u.png"))
        self.assertSize(self.out("u.png"), 400, 600)

    def test_box_outside_image(self):
        doc = run_json("crop.py", self.photo, "--box", "500,0,200,10", "-o", self.out("x.png"), check=False)
        self.assertFailed(doc, "input")

    def test_bad_box(self):
        self.assertFailed(run_json("crop.py", self.photo, "--box", "1,2,3", "-o", self.out("x.png"), check=False), "input")

    def test_aspect_smart(self):
        doc = run_json("crop.py", self.photo, "--aspect", "1:1", "-o", self.out("s.jpg"))
        c = doc["crop"]
        self.assertEqual((c["width"], c["height"]), (400, 400))
        self.assertTrue(0 <= c["left"] <= 200 and c["top"] == 0)

    def test_aspect_centre_gravity(self):
        doc = run_json("crop.py", self.photo, "--aspect", "1:1", "--crop", "centre", "--gravity", "east", "-o", self.out("e.jpg"))
        self.assertEqual(doc["crop"], {"left": 200, "top": 0, "width": 400, "height": 400})

    def test_aspect_wider(self):
        doc = run_json("crop.py", self.photo, "--aspect", "3:1", "-o", self.out("w.jpg"))
        self.assertEqual((doc["crop"]["width"], doc["crop"]["height"]), (600, 200))

    def test_trim(self):
        doc = run_json("crop.py", self.bordered, "--trim", "-o", self.out("t.png"))
        self.assertEqual(doc["crop"], {"left": 40, "top": 30, "width": 600, "height": 400})

    def test_bad_aspect(self):
        self.assertFailed(run_json("crop.py", self.photo, "--aspect", "0:1", "-o", self.out("x.jpg"), check=False), "input")


class TransformAdjust(ImageTestCase):
    def avg(self, path):
        return self.load(path).avg()

    def test_brightness_and_gamma_brighten(self):
        base = self.load(self.photo).avg()
        run_json("adjust.py", self.photo, "--brightness", "1.3", "-o", self.out("b.jpg"))
        run_json("adjust.py", self.photo, "--gamma", "1.8", "-o", self.out("g.jpg"))
        self.assertGreater(self.avg(self.out("b.jpg")), base + 10)
        self.assertGreater(self.avg(self.out("g.jpg")), base + 10)     # vips gamma: in ** (1/G)

    def test_grayscale_bands_equal(self):
        run_json("adjust.py", self.photo, "--grayscale", "-o", self.out("g.png"))
        im = self.load(self.out("g.png"))
        r, g, b = im(100, 100)
        self.assertEqual(r, g); self.assertEqual(g, b)

    def test_saturation_zero_is_grey(self):
        run_json("adjust.py", self.photo, "--saturation", "0", "-o", self.out("s.png"))
        r, g, b = self.load(self.out("s.png"))(100, 100)
        self.assertLessEqual(max(r, g, b) - min(r, g, b), 3)

    def test_invert(self):
        run_json("adjust.py", self.png, "--invert", "-o", self.out("i.png"))
        a, b = self.load(self.png)(5, 5), self.load(self.out("i.png"))(5, 5)
        self.assertEqual([255 - v for v in a], b)

    def test_order_matters_and_rotate_90_lossless(self):
        doc = run_json("adjust.py", self.png, "--rotate", "90", "--flip", "horizontal", "-o", self.out("r.png"))
        self.assertEqual([o["op"] for o in doc["operations"]], ["rotate", "flip"])
        self.assertSize(self.out("r.png"), 400, 600)

    def test_rotate_any_angle_keeps_alpha(self):
        run_json("adjust.py", self.logo, "--rotate", "20", "-o", self.out("a.png"))
        im = self.load(self.out("a.png"))
        self.assertEqual(im.bands, 4)
        self.assertEqual(im(0, 0)[3], 0.0)

    def test_histogram_ops_and_filters_run(self):
        for flag in (["--normalize"], ["--equalize"], ["--sepia"], ["--sharpen"], ["--blur", "2"],
                     ["--median", "3"], ["--pixelate", "10"], ["--hue", "90"], ["--contrast", "1.4"]):
            run_json("adjust.py", self.photo, *flag, "-o", self.out(f"x{flag[0]}.jpg"))
            self.assertSize(self.out(f"x{flag[0]}.jpg"), 600, 400)

    def test_equalize_on_rotated_input(self):
        run_json("adjust.py", self.rotated, "--equalize", "-o", self.out("e.jpg"))
        self.assertSize(self.out("e.jpg"), 400, 600)

    def test_no_operation_is_an_error(self):
        self.assertFailed(run_json("adjust.py", self.photo, "-o", self.out("x.jpg"), check=False), "input")

    def test_bad_values(self):
        self.assertFailed(run_json("adjust.py", self.photo, "--median", "1", "-o", self.out("x.jpg"), check=False), "input")
        self.assertFailed(run_json("adjust.py", self.photo, "--brightness", "0", "-o", self.out("y.jpg"), check=False), "input")


class TransformWatermark(ImageTestCase):
    def test_text_corner_changes_only_that_corner(self):
        doc = run_json("watermark.py", self.png, "--text", "© TEST", "--opacity", "1", "-o", self.out("w.png"))
        p = doc["watermark"]
        self.assertFalse(p["tile"])
        self.assertGreater(p["left"], 300); self.assertGreater(p["top"], 300)       # south-east
        src, out = self.load(self.png), self.load(self.out("w.png"))
        self.assertEqual(src.crop(0, 0, 200, 200).avg(), out.crop(0, 0, 200, 200).avg())
        region = (out - src).abs().crop(p["left"], p["top"], p["width"], p["height"])
        self.assertGreater(region.max(), 50)

    def test_text_on_rotated_input(self):
        run_json("watermark.py", self.rotated, "--text", "x", "-o", self.out("r.jpg"))
        self.assertSize(self.out("r.jpg"), 400, 600)

    def test_tile(self):
        doc = run_json("watermark.py", self.photo, "--text", "DRAFT", "--tile", "--angle", "-30", "-o", self.out("t.jpg"))
        self.assertTrue(doc["watermark"]["tile"])
        self.assertEqual(doc["outputs"][0]["bands"], 3)

    def test_logo(self):
        doc = run_json("watermark.py", self.photo, "--logo", self.logo, "--width", "0.25", "--gravity", "north-west",
                       "-o", self.out("l.png"))
        p = doc["watermark"]
        self.assertEqual(p["width"], 150)
        self.assertEqual((p["left"], p["top"]), (12, 12))                 # 3% of 400

    def test_logo_with_alpha_base_keeps_alpha(self):
        doc = run_json("watermark.py", self.logo, "--text", "x", "--size", "0.2", "-o", self.out("a.png"))
        self.assertTrue(doc["outputs"][0]["has_alpha"])

    def test_bad_opacity_and_missing_logo(self):
        self.assertFailed(run_json("watermark.py", self.photo, "--text", "x", "--opacity", "2", "-o", self.out("x.jpg"),
                                   check=False), "input")
        self.assertFailed(run_json("watermark.py", self.photo, "--logo", self.out("none.png"), "-o", self.out("y.jpg"),
                                   check=False), "input")


class TransformAvatar(ImageTestCase):
    def test_circle_alpha(self):
        doc = run_json("avatar.py", self.photo, "--size", "100", "-o", self.out("a.png"))
        import pyvips
        self.assertEqual(doc["mask"], "sdf" if pyvips.type_find("VipsOperation", "sdf") else "svg")
        im = self.load(self.out("a.png"))
        self.assertEqual((im.width, im.height, im.bands), (100, 100, 4))
        self.assertEqual(im(0, 0)[3], 0.0)
        self.assertEqual(im(50, 50)[3], 255.0)
        self.assertEqual(im(50, 1)[3], 255.0)            # top edge of the circle is inside

    def test_rounded_rect(self):
        run_json("avatar.py", self.photo, "--shape", "rounded", "--size", "200x100", "--radius", "20", "-o", self.out("r.png"))
        im = self.load(self.out("r.png"))
        self.assertEqual((im.width, im.height), (200, 100))
        self.assertEqual(im(0, 0)[3], 0.0)
        self.assertEqual(im(100, 0)[3], 255.0)           # straight edge fully opaque

    def test_square_has_no_alpha(self):
        doc = run_json("avatar.py", self.photo, "--shape", "square", "--size", "64", "-o", self.out("s.png"))
        self.assertFalse(doc["outputs"][0]["has_alpha"])

    def test_jpeg_corners_get_background(self):
        run_json("avatar.py", self.photo, "--size", "100", "--background", "#00ff00", "-o", self.out("a.jpg"))
        r, g, b = self.load(self.out("a.jpg"))(1, 1)
        self.assertGreater(g, 200); self.assertLess(r, 60)

    def test_bad_size(self):
        self.assertFailed(run_json("avatar.py", self.photo, "--size", "0", "-o", self.out("x.png"), check=False), "input")
        self.assertFailed(run_json("avatar.py", self.photo, "--size", "100x", "-o", self.out("y.png"), check=False), "input")

    def test_svg_mask_fallback_matches(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import importlib.util
        spec = importlib.util.spec_from_file_location("avatar_mod", Path(__file__).resolve().parent.parent / "scripts" / "avatar.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        import pyvips
        if pyvips.type_find("VipsOperation", "sdf") == 0:
            self.skipTest("this libvips has no sdf operation (absent in 8.15)")
        a = mod.mask_sdf(pyvips, 64, 64, "circle", 0)
        b = mod.mask_svg(pyvips, 64, 64, "circle", 0)
        self.assertLess((a.cast("float") - b).abs().avg(), 3)


class TransformWatermarkFontfile(ImageTestCase):
    """--fontfile must really change the font (macOS CoreText used to ignore it)."""

    # Needs a monospace font file the OS does NOT already know (a system font is found by name
    # even when fontfile is ignored, so it proves nothing). CI's macOS workflow downloads
    # JetBrains Mono (OFL) and passes it here; locally: LIBVIPS_SKILL_TEST_MONO_FONT=/path/to/X.ttf
    # LIBVIPS_SKILL_TEST_MONO_FAMILY="JetBrains Mono".

    def ink_width(self, text, font, fontfile):
        import pyvips
        white = self.out("white.png")
        if not Path(white).exists():
            (pyvips.Image.black(2000, 400, bands=3) + 255).cast("uchar").copy(interpretation="srgb").write_to_file(white)
        out = self.out(f"wm-{text}.png")
        run_json("watermark.py", white, "--text", text, "--font", font, "--fontfile", fontfile,
                 "--colour", "#000000", "--opacity", "1", "--size", "0.15", "--gravity", "centre", "-o", out)
        left, top, w, h = self.load(out).find_trim(threshold=40, background=[255, 255, 255])
        return w

    def test_monospace_fontfile_is_used(self):
        import os
        path = os.environ.get("LIBVIPS_SKILL_TEST_MONO_FONT")
        family = os.environ.get("LIBVIPS_SKILL_TEST_MONO_FAMILY", "JetBrains Mono")
        if not path or not Path(path).exists():
            self.skipTest("set LIBVIPS_SKILL_TEST_MONO_FONT to a monospace .ttf not installed on this system")
        # capitals share one height, so watermark's height-based scaling treats both strings alike;
        # the H at each end pins the ink box. Monospace: I and M have the same advance.
        wi = self.ink_width("H" + "I" * 8 + "H", family, path)
        wm = self.ink_width("H" + "M" * 8 + "H", family, path)
        self.assertLess(abs(wi - wm) / wm, 0.05, f"HIIIIIIIIH {wi}px vs HMMMMMMMMH {wm}px: the font file was not used")


def _img(path, w, h, rgb, bands=3):
    import pyvips
    im = (pyvips.Image.black(w, h, bands=bands) + rgb).cast("uchar").copy(interpretation="srgb")
    im.write_to_file(path)
    return path


class TransformFitOptions(ImageTestCase):
    def test_cover_no_upscale_keeps_target_aspect(self):
        doc = run_json("fit.py", self.photo, "1200x630", "--mode", "cover", "--no-upscale", "-o", self.out("a.png"))
        o = doc["outputs"][0]
        self.assertLessEqual(o["width"], 600); self.assertLessEqual(o["height"], 400)
        self.assertAlmostEqual(o["width"] / o["height"], 1200 / 630, delta=0.01)

    def test_cover_no_upscale_one_pixel(self):
        px = _img(self.out("px.png"), 1, 1, [10, 20, 30])
        o = run_json("fit.py", px, "300x200", "--mode", "cover", "--no-upscale", "-o", self.out("b.png"))["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (1, 1))

    def test_cover_no_upscale_big_source_is_exact(self):
        o = run_json("fit.py", self.photo, "300x150", "--mode", "cover", "--no-upscale", "-o", self.out("c.png"))["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (300, 150))

    def test_validation(self):
        for args in (["--padding", "0.47"], ["-q", "500"], ["--trim-threshold", "-1"]):
            self.assertFailed(run_json("fit.py", self.photo, "100x100", *args, "-o", self.out("x.jpg"), check=False), "input")
        self.assertFailed(run_json("fit.py", self.photo, "40000x40000", "-o", self.out("y.jpg"), check=False), "input")

    def test_dry_run_with_trim_writes_nothing(self):
        doc = run_json("fit.py", self.bordered, "500x500", "--trim", "--dry-run", "-o", self.out("d.jpg"))
        self.assertEqual(doc["status"], "planned"); self.assertFalse(Path(self.out("d.jpg")).exists())

    def test_trim_colour_and_threshold(self):
        # border is white: trimming with a black "border" colour removes nothing -> contain sees 680x460
        a = run_json("fit.py", self.bordered, "680x460", "--trim", "--trim-colour", "#000000", "--mode", "inside", "-o", self.out("t1.png"))
        self.assertEqual(a["trim"], {"left": 0, "top": 0, "width": 680, "height": 460})
        b = run_json("fit.py", self.bordered, "680x460", "--trim", "--mode", "inside", "-o", self.out("t2.png"))
        self.assertEqual((b["trim"]["width"], b["trim"]["height"]), (600, 400))

    def test_quality_changes_size(self):
        lo = run_json("fit.py", self.photo, "400x400", "-q", "20", "-o", self.out("lo.jpg"))["outputs"][0]["bytes"]
        hi = run_json("fit.py", self.photo, "400x400", "-q", "95", "-o", self.out("hi.jpg"))["outputs"][0]["bytes"]
        self.assertLess(lo, hi)


class TransformCropOptions(ImageTestCase):
    def test_centre_strategy_is_centred(self):
        c = run_json("crop.py", self.photo, "--aspect", "1:1", "--crop", "centre", "-o", self.out("c.jpg"))["crop"]
        self.assertEqual((c["left"], c["top"], c["width"], c["height"]), (100, 0, 400, 400))

    def test_strategies_all_give_the_aspect(self):
        for strat in ("entropy", "low", "high", "attention"):
            c = run_json("crop.py", self.photo, "--aspect", "1:1", "--crop", strat, "-o", self.out(f"{strat}.jpg"))["crop"]
            self.assertEqual((c["width"], c["height"]), (400, 400), strat)

    def test_trim_colour_that_is_not_the_border_keeps_everything(self):
        c = run_json("crop.py", self.bordered, "--trim", "--trim-colour", "#000000", "-o", self.out("t.png"))["crop"]
        self.assertEqual((c["width"], c["height"]), (680, 460))

    def test_quality_changes_size(self):
        lo = run_json("crop.py", self.photo, "--box", "0,0,300,300", "-q", "20", "-o", self.out("lo.jpg"))["outputs"][0]["bytes"]
        hi = run_json("crop.py", self.photo, "--box", "0,0,300,300", "-q", "95", "-o", self.out("hi.jpg"))["outputs"][0]["bytes"]
        self.assertLess(lo, hi)


class TransformAdjustMeasured(ImageTestCase):
    def run_adj(self, src, *args, name="o.png"):
        out = self.out(name)
        run_json("adjust.py", src, *args, "-o", out)
        return self.load(out)

    def test_alpha_untouched_by_every_colour_op_and_filter(self):
        ref = self.load(self.logo).extract_band(3)
        for args in (["--brightness", "1.3"], ["--contrast", "1.5"], ["--saturation", "0"], ["--hue", "90"],
                     ["--gamma", "1.5"], ["--normalize"], ["--equalize"], ["--grayscale"], ["--sepia"],
                     ["--invert"], ["--sharpen", "1"], ["--blur", "3"], ["--median", "5"], ["--pixelate", "7"]):
            out = self.run_adj(self.logo, *args, name=f"a{args[0]}.png")
            self.assertEqual(out.bands, 4, args)
            self.assertEqual((out.extract_band(3).cast("float") - ref).abs().max(), 0, f"alpha changed by {args}")

    def test_contrast_increases_spread(self):
        before = self.load(self.photo).colourspace("b-w").deviate()
        self.assertGreater(self.run_adj(self.photo, "--contrast", "1.5").colourspace("b-w").deviate(), before)

    def test_hue_rotates_lch_hue(self):
        # a low-chroma colour stays inside sRGB after the rotation (vivid ones get gamut-clipped)
        c = _img(self.out("c.png"), 20, 20, [150, 110, 110])
        h0 = self.load(c).colourspace("lch")(5, 5)[2]
        h1 = self.run_adj(c, "--hue", "120").colourspace("lch")(5, 5)[2]
        self.assertAlmostEqual(((h1 - h0) % 360), 120, delta=4)

    def test_sepia_tints_grey(self):
        grey = _img(self.out("grey.png"), 10, 10, [128, 128, 128])
        r, g, b = self.run_adj(grey, "--sepia")(5, 5)[:3]
        self.assertGreater(r, g); self.assertGreater(g, b)

    def test_flip_mirrors(self):
        im = self.load(self.png)
        out = self.run_adj(self.png, "--flip", "horizontal")
        self.assertEqual(out(0, 7), im(im.width - 1, 7))

    def test_normalize_and_equalize_stretch_a_flat_image(self):
        import pyvips
        flat = (self.load(self.png).colourspace("b-w") * 0.2 + 100).cast("uchar").colourspace("srgb")
        flat.write_to_file(self.out("flat.png"))
        before = flat.colourspace("b-w").deviate()
        for op in ("--normalize", "--equalize"):
            self.assertGreater(self.run_adj(self.out("flat.png"), op, name=f"n{op}.png").colourspace("b-w").deviate(), before * 2, op)

    def test_sharpen_overshoots_and_blur_widens_an_edge(self):
        import pyvips
        edge = (pyvips.Image.black(100, 100, bands=3) + 40).cast("uchar").copy(interpretation="srgb") \
            .draw_rect([220, 220, 220], 30, 30, 40, 40, fill=True)
        edge.write_to_file(self.out("edge.png"))
        row = lambda im: [im(x, 50)[0] for x in range(20, 40)]
        sharp = row(self.run_adj(self.out("edge.png"), "--sharpen", "1", name="s.png"))
        self.assertTrue(max(sharp) > 220 or min(sharp) < 40, f"no overshoot: {sharp}")
        soft = row(self.run_adj(self.out("edge.png"), "--blur", "2", name="b.png"))
        self.assertGreaterEqual(sum(1 for v in soft if 50 < v < 210), 3, f"edge not softened: {soft}")

    def test_median_removes_a_speck(self):
        import pyvips
        im = (pyvips.Image.black(21, 21, bands=3) + 0).cast("uchar").copy(interpretation="srgb").draw_rect([255, 255, 255], 10, 10, 1, 1)
        im.write_to_file(self.out("speck.png"))
        self.assertEqual(self.run_adj(self.out("speck.png"), "--median", "3")(10, 10)[0], 0)

    def test_pixelate_makes_flat_blocks_and_keeps_size(self):
        out = self.run_adj(self.png, "--pixelate", "16")
        self.assertEqual((out.width, out.height), (600, 400))
        block = out.crop(16, 16, 16, 16)
        self.assertEqual(max(block.extract_band(i).deviate() for i in range(3)), 0)   # flat per band

    def test_rotate_fills_corners_with_background(self):
        out = self.run_adj(self.photo, "--rotate", "10", "--background", "#ff0000")
        r, g, b = out(0, 0)[:3]
        self.assertGreater(r, 200); self.assertLess(g, 60)

    def test_quality_changes_size(self):
        lo = self.run_adj(self.photo, "--brightness", "1.1", "-q", "20", name="lo.jpg")
        Path(self.out("lo.jpg")).stat()
        self.run_adj(self.photo, "--brightness", "1.1", "-q", "95", name="hi.jpg")
        self.assertLess(Path(self.out("lo.jpg")).stat().st_size, Path(self.out("hi.jpg")).stat().st_size)


class TransformWatermarkOptions(ImageTestCase):
    def black(self, w=800, h=600):
        return _img(self.out("black.png"), w, h, [0, 0, 0])

    def test_validation(self):
        for args in (["--text", ""], ["--text", "   "], ["--text", "x", "--margin", "-5"],
                     ["--text", "x", "-q", "0"], ["--text", "x", "--margin", "100000"]):
            self.assertFailed(run_json("watermark.py", self.photo, *args, "-o", self.out("x.jpg"), check=False), "input")

    def test_tile_draws_in_every_quadrant(self):
        src = self.black()
        run_json("watermark.py", src, "--text", "TILE", "--tile", "--opacity", "1", "--size", "0.08", "-o", self.out("t.png"))
        im = self.load(self.out("t.png")).colourspace("b-w")
        for qx, qy in ((0, 0), (400, 0), (0, 300), (400, 300)):
            self.assertGreater(im.crop(qx, qy, 400, 300).max(), 200, f"no ink in quadrant {qx},{qy}")

    def test_opacity_scales_blend(self):
        src = self.black()
        full = run_json("watermark.py", src, "--text", "OPACITY", "--opacity", "1", "--size", "0.2", "-o", self.out("f.png"))
        half = run_json("watermark.py", src, "--text", "OPACITY", "--opacity", "0.5", "--size", "0.2", "-o", self.out("h.png"))
        self.assertGreater(self.load(self.out("f.png")).max(), 250)
        self.assertAlmostEqual(self.load(self.out("h.png")).max(), 128, delta=12)

    def test_margin_and_gravity_placement(self):
        w = run_json("watermark.py", self.black(), "--text", "M", "--gravity", "north-west", "--margin", "50", "-o", self.out("m.png"))["watermark"]
        self.assertEqual((w["left"], w["top"]), (50, 50))

    def test_angle_turns_the_mark(self):
        a0 = run_json("watermark.py", self.black(), "--text", "WIDE TEXT", "-o", self.out("a0.png"))["watermark"]
        a90 = run_json("watermark.py", self.black(), "--text", "WIDE TEXT", "--angle", "90", "-o", self.out("a90.png"))["watermark"]
        self.assertGreater(a0["width"], a0["height"]); self.assertGreater(a90["height"], a90["width"])

    def test_colour(self):
        run_json("watermark.py", self.black(), "--text", "RED", "--colour", "#ff0000", "--opacity", "1", "--size", "0.2", "-o", self.out("r.png"))
        im = self.load(self.out("r.png"))
        self.assertGreater(im.extract_band(0).max(), 240); self.assertLess(im.extract_band(1).max(), 30)


class TransformAvatarOptions(ImageTestCase):
    def test_crop_strategies(self):
        for strat in ("centre", "entropy", "attention"):
            o = run_json("avatar.py", self.photo, "--size", "100", "--crop", strat, "-o", self.out(f"{strat}.png"))["outputs"][0]
            self.assertEqual((o["width"], o["height"], o["bands"]), (100, 100, 4), strat)

    def test_dry_run_is_header_only_and_size_capped(self):
        doc = run_json("avatar.py", self.photo, "--size", "9000", "--dry-run", "-o", self.out("d.png"))
        self.assertEqual(doc["status"], "planned"); self.assertFalse(Path(self.out("d.png")).exists())
        self.assertFailed(run_json("avatar.py", self.photo, "--size", "20000", "-o", self.out("e.png"), check=False), "input")

    def test_quality_changes_size(self):
        lo = run_json("avatar.py", self.photo, "--size", "300", "-q", "20", "-o", self.out("lo.jpg"))["outputs"][0]["bytes"]
        hi = run_json("avatar.py", self.photo, "--size", "300", "-q", "95", "-o", self.out("hi.jpg"))["outputs"][0]["bytes"]
        self.assertLess(lo, hi)


if __name__ == "__main__":
    unittest.main()
