"""Delivery tools: convert, responsive, animate, pdf, pyramid. Every assertion measures the written file."""
import json
import os
import unittest
import zipfile
from pathlib import Path

from _fixtures import ImageTestCase, can_encode, run_json, tool

import hashlib
import struct

# ---- an RC4-encrypted PDF (Standard Security handler, revision 2), stdlib only, for --password

PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")

def rc4(key, data):
    S = list(range(256)); j = 0; out = bytearray()
    for i in range(256):
        j = (j + S[i] + key[i % len(key)]) % 256; S[i], S[j] = S[j], S[i]
    i = j = 0
    for b in data:
        i = (i + 1) % 256; j = (j + S[i]) % 256; S[i], S[j] = S[j], S[i]
        out.append(b ^ S[(S[i] + S[j]) % 256])
    return bytes(out)

def encrypted_pdf(path, user_pw, owner_pw="owner"):
    pad = lambda pw: (pw.encode("latin-1") + PAD)[:32]
    P = -44
    file_id = hashlib.md5(b"libvips-skill-test").digest()
    O = rc4(hashlib.md5(pad(owner_pw)).digest()[:5], pad(user_pw))
    key = hashlib.md5(pad(user_pw) + O + struct.pack("<i", P) + file_id).digest()[:5]
    U = rc4(key, PAD)
    objkey = lambda n: hashlib.md5(key + struct.pack("<I", n)[:3] + b"\0\0").digest()[:10]
    content = b"BT /F1 48 Tf 72 700 Td (Secret) Tj ET 0.2 0.4 0.9 rg 72 300 300 200 re f"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Filter /Standard /V 1 /R 2 /O <" + O.hex().encode() + b"> /U <" + U.hex().encode() + b"> /P " + str(P).encode() + b" >>"]
    enc = rc4(objkey(4), content)
    objs[3] = b"<< /Length " + str(len(enc)).encode() + b" >>\nstream\n" + enc + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n"); offs = []
    for n, body in enumerate(objs, 1):
        offs.append(len(out)); out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += (f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R /Encrypt 6 0 R /ID [<{file_id.hex()}><{file_id.hex()}>] >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    open(path, "wb").write(bytes(out))


def _solid(path, w, h, rgb, bands=3):
    from _fixtures import pyvips
    im = (pyvips.Image.black(w, h, bands=bands) + rgb).cast("uchar").copy(interpretation="srgb")
    im.write_to_file(path)
    return path


class DeliveryConvert(ImageTestCase):
    def test_heic_like_rotation_and_format(self):
        doc = run_json("convert.py", self.rotated, "-o", self.out("r.webp"))
        o = doc["outputs"][0]
        self.assertEqual((o["width"], o["height"], o["loader"]), (400, 600, "webpload"))

    def test_cmyk_and_16bit_become_8bit_srgb(self):
        for src, name in ((self.cmyk, "c.jpg"), (self.rgb16, "h.png")):
            o = run_json("convert.py", src, "-o", self.out(name))["outputs"][0]
            self.assertEqual((o["interpretation"], o["format"]), ("srgb", "uchar"), src)

    def test_max_shrinks_long_edge_never_enlarges(self):
        self.assertEqual(run_json("convert.py", self.photo, "-o", self.out("m.jpg"), "--max", "300")
                         ["outputs"][0]["width"], 300)
        self.assertEqual(run_json("convert.py", self.photo, "-o", self.out("n.jpg"), "--max", "5000")
                         ["outputs"][0]["width"], 600)

    def test_target_kb_fits_and_reports_quality(self):
        out = self.out("t.jpg")
        doc = run_json("convert.py", self.photo, "-o", out, "--target-kb", "20")
        self.assertLessEqual(os.path.getsize(out), 20 * 1024)
        q = doc["quality"][out]
        self.assertTrue(30 <= q <= 95)

    def test_target_kb_impossible_is_an_input_error(self):
        doc = run_json("convert.py", self.photo, "-o", self.out("t.jpg"), "--target-kb", "1", check=False)
        self.assertFailed(doc, "input")
        self.assertIn("--max", doc["error"]["hint"])

    def test_alpha_flattened_for_jpeg(self):
        run_json("convert.py", self.logo, "-o", self.out("l.jpg"), "--background", "#0000ff")
        im = self.load(self.out("l.jpg"))
        self.assertEqual(im.bands, 3)
        self.assertGreater(im(0, 0)[2], 200)

    def test_keep_default_icc_strips_exif(self):
        run_json("convert.py", self.rotated, "-o", self.out("k.jpg"))
        self.assertNotIn("exif-data", self.load(self.out("k.jpg")).get_fields())
        run_json("convert.py", self.rotated, "-o", self.out("a.jpg"), "--keep", "all")
        self.assertIn("exif-data", self.load(self.out("a.jpg")).get_fields())

    def test_animated_resize_keeps_frames_aligned(self):
        o = run_json("convert.py", self.anim, "-o", self.out("a.webp"), "--animated", "--max", "60")["outputs"][0]
        self.assertEqual((o["pages"], o["width"], o["height"]), (4, 60, 60))
        im = self.load(self.out("a.webp"), n=-1)
        self.assertEqual(im.height, 4 * im.get_page_height())

    def test_animated_to_jpeg_refused(self):
        doc = run_json("convert.py", self.anim, "-o", self.out("a.jpg"), "--animated", check=False)
        self.assertFailed(doc, "input")

    def test_lossless_webp_is_exact(self):
        run_json("convert.py", self.png, "-o", self.out("l.webp"), "--lossless")
        a, b = self.load(self.png), self.load(self.out("l.webp"))
        self.assertEqual((a - b).abs().max(), 0)

    def test_batch_to_format(self):
        import shutil
        src = Path(self.out("src")); src.mkdir()
        for f in (self.photo, self.logo, self.cmyk):
            shutil.copy(f, src)
        fmt = "avif" if can_encode("avif") else "webp"     # Ubuntu without libheif-plugin-aomenc can't write AVIF
        doc = run_json("convert.py", str(src), "--to", fmt, "--out-dir", self.out("web"))
        self.assertEqual(sorted(Path(o["path"]).name for o in doc["outputs"]), [f"cmyk.{fmt}", f"logo.{fmt}", f"photo.{fmt}"])
        self.assertTrue(all(o["loader"] == ("heifload" if fmt == "avif" else "webpload") for o in doc["outputs"]))

    def test_needs_output_or_to(self):
        self.assertFailed(run_json("convert.py", self.photo, check=False), "input")

    def test_dry_run_target_kb_writes_nothing(self):
        out = self.out("d.jpg")
        doc = run_json("convert.py", self.photo, "-o", out, "--target-kb", "20", "--dry-run")
        self.assertEqual(doc["status"], "planned")
        self.assertFalse(os.path.exists(out))


class DeliveryResponsive(ImageTestCase):
    def test_variants_manifest_and_html(self):
        d = self.out("r")
        doc = run_json("responsive.py", self.photo, "--out-dir", d, "--widths", "200,400,1000", "--formats", "webp,jpg")
        self.assertEqual(doc["widths"], [200, 400, 600])           # 1000 > source: replaced by 600
        names = sorted(Path(o["path"]).name for o in doc["outputs"])
        self.assertIn("photo-600.jpg", names); self.assertIn("photo.json", names)
        self.assertEqual(len(names), 7)
        manifest = json.loads(Path(d, "photo.json").read_text())
        self.assertEqual(len(manifest["variants"]), 6)
        self.assertIn('type="image/webp"', doc["html"])
        self.assertIn('width="600" height="400"', doc["html"])
        self.assertSize(str(Path(d, "photo-200.webp")), 200, 133)

    def test_upright_source_width_used(self):
        doc = run_json("responsive.py", self.rotated, "--out-dir", self.out("r"), "--widths", "1000", "--formats", "jpg")
        self.assertEqual(doc["widths"], [400])
        self.assertSize(self.out("r/rotated-400.jpg"), 400, 600)

    def test_aspect_crop(self):
        run_json("responsive.py", self.photo, "--out-dir", self.out("a"), "--widths", "300", "--formats", "png",
                 "--aspect", "1:1")
        self.assertSize(self.out("a/photo-300.png"), 300, 300)

    def test_bad_widths(self):
        self.assertFailed(run_json("responsive.py", self.photo, "--out-dir", self.out("x"), "--widths", "a,b",
                                   check=False), "input")


class DeliveryAnimate(ImageTestCase):
    def test_assemble_frames(self):
        out = self.out("a.gif")
        doc = run_json("animate.py", self.photo, self.logo, self.svg, "-o", out, "--delay", "200", "--fit", "100x80")
        o = doc["outputs"][0]
        self.assertEqual((o["pages"], o["width"], o["height"]), (3, 100, 80))
        im = self.load(out, n=-1)
        self.assertEqual(im.get("delay"), [200] * 3)
        self.assertEqual(im.get("loop"), 0)

    def test_assemble_per_frame_delays(self):
        run_json("animate.py", self.photo, self.photo2, "-o", self.out("d.webp"), "--delay", "100,700")
        self.assertEqual(self.load(self.out("d.webp"), n=-1).get("delay"), [100, 700])

    def test_speed_reverse_loop(self):
        doc = run_json("animate.py", self.anim, "-o", self.out("f.gif"), "--speed", "2", "--reverse", "--loop", "3")
        im = self.load(self.out("f.gif"), n=-1)
        self.assertEqual(im.get("delay"), [50] * 4)
        self.assertEqual(im.get("loop"), 3)
        src = self.load(self.anim, n=-1).pagesplit()
        out = im.pagesplit()
        self.assertLess((out[0] - src[3].addalpha() if src[3].bands == 3 else out[0] - src[3]).abs().avg(), 8)

    def test_gif_to_webp_keeps_timing(self):
        run_json("animate.py", self.anim, "-o", self.out("a.webp"))
        im = self.load(self.out("a.webp"), n=-1)
        self.assertEqual((im.get_n_pages(), im.get("delay")), (4, [100] * 4))

    def test_fit_resizes_frames(self):
        o = run_json("animate.py", self.anim, "-o", self.out("s.gif"), "--fit", "50x50")["outputs"][0]
        self.assertEqual((o["width"], o["height"], o["pages"]), (50, 50, 4))

    def test_extract(self):
        doc = run_json("animate.py", self.anim, "--extract", "--out-dir", self.out("fr"))
        self.assertEqual(doc["frames"], 4)
        self.assertEqual([Path(o["path"]).name for o in doc["outputs"]],
                         [f"anim_f00{i}.png" for i in range(1, 5)])
        self.assertSize(self.out("fr/anim_f001.png"), 120, 120)

    def test_refuses_non_animation_formats_and_single_frame(self):
        self.assertFailed(run_json("animate.py", self.anim, "-o", self.out("a.png"), check=False), "input")
        self.assertFailed(run_json("animate.py", self.photo, "-o", self.out("a.gif"), check=False), "input")

    def test_bad_delay_count(self):
        self.assertFailed(run_json("animate.py", self.photo, self.photo2, "-o", self.out("a.gif"),
                                   "--delay", "1,2,3", check=False), "input")


class DeliveryPdf(ImageTestCase):
    def test_all_pages_at_150_dpi(self):
        doc = run_json("pdf.py", self.pdf, "--out-dir", self.out("p"))
        self.assertEqual(doc["document_pages"], 3)
        self.assertEqual([Path(o["path"]).name for o in doc["outputs"]], ["doc_p1.png", "doc_p2.png", "doc_p3.png"])
        self.assertTrue(all((o["width"], o["height"]) == (1240, 1754) for o in doc["outputs"]))

    def test_page_selection_dpi_and_jpeg(self):
        doc = run_json("pdf.py", self.pdf, "--pages", "2-3", "--dpi", "72", "--format", "jpg", "--out-dir", self.out("j"))
        self.assertEqual(doc["rendered"], [2, 3])
        o = doc["outputs"][0]
        self.assertEqual((o["width"], o["height"], o["bands"]), (595, 842, 3))

    def test_single_page_to_output(self):
        run_json("pdf.py", self.pdf, "--pages", "1", "--dpi", "36", "-o", self.out("c.webp"))
        self.assertSize(self.out("c.webp"), 298, 421)

    def test_out_of_range_and_multi_with_o(self):
        self.assertFailed(run_json("pdf.py", self.pdf, "--pages", "4", check=False), "input")
        self.assertFailed(run_json("pdf.py", self.pdf, "-o", self.out("x.png"), check=False), "input")

    def test_huge_render_refused_before_writing(self):
        d = self.out("h")
        doc = run_json("pdf.py", self.pdf, "--dpi", "2000", "--out-dir", d, check=False)
        self.assertFailed(doc, "refused")
        self.assertFalse(any(Path(d).glob("*")) if Path(d).exists() else False)

    def test_svg_width(self):
        run_json("pdf.py", self.svg, "--width", "400", "-o", self.out("i.png"))
        self.assertSize(self.out("i.png"), 400, 400)

    def test_not_pdf(self):
        self.assertFailed(run_json("pdf.py", self.photo, check=False), "input")

    def test_untrusted_blocks_pdf(self):
        doc = run_json("pdf.py", self.pdf, "--out-dir", self.out("u"), check=False,
                       env={"LIBVIPS_SKILL_UNTRUSTED": "1"})
        self.assertFailed(doc, "vips")


class DeliveryPyramid(ImageTestCase):
    def test_deepzoom(self):
        base = self.out("dz/slide")
        doc = run_json("pyramid.py", self.photo, base)
        self.assertTrue(Path(base + ".dzi").exists())
        self.assertIn('TileSize="254"', Path(base + ".dzi").read_text())
        self.assertIn('Overlap="1"', Path(base + ".dzi").read_text())
        self.assertEqual(doc["levels"], 11)            # ceil(log2(600)) + 1
        self.assertFalse(Path(self.out("dz/vips-properties.xml")).exists())

    def test_google_keeps_parent_clean(self):
        base = self.out("g/tiles")
        run_json("pyramid.py", self.photo, base, "--layout", "google")
        self.assertTrue(Path(base, "0", "0", "0.jpg").exists())
        self.assertTrue(Path(base, "vips-properties.xml").exists())
        self.assertEqual(sorted(p.name for p in Path(self.out("g")).iterdir()), ["tiles"])

    def test_iiif3_id(self):
        base = self.out("i/scan")
        run_json("pyramid.py", self.photo, base, "--layout", "iiif3", "--id", "https://ex.org/iiif")
        info = json.loads(Path(base, "info.json").read_text())
        self.assertEqual(info["id"], "https://ex.org/iiif/scan")
        self.assertEqual((info["width"], info["height"]), (600, 400))

    def test_zip_container_from_suffix(self):
        doc = run_json("pyramid.py", self.photo, self.out("z/slide.zip"))
        self.assertTrue(zipfile.is_zipfile(self.out("z/slide.zip")))
        self.assertGreater(doc["outputs"][0]["entries"], 10)
        self.assertEqual(doc["outputs"][0]["kind"], "archive")

    def test_tiled_pyramidal_tiff(self):
        out = self.out("t/big.tif")
        doc = run_json("pyramid.py", self.photo, self.out("t/big"), "--tiff")
        self.assertEqual(doc["outputs"][0]["width"], 600)
        im = self.load(out)
        self.assertEqual(im.get("n-pages"), 3)
        if im.get_typeof("tile-width"):          # libvips 8.15 does not report tile-width on load
            self.assertEqual(im.get("tile-width"), 256)
        self.assertEqual(self.load(out, page=1).width, 300)

    def test_existing_refused_then_overwrite(self):
        base = self.out("e/x")
        run_json("pyramid.py", self.photo, base)
        self.assertFailed(run_json("pyramid.py", self.photo, base, check=False), "refused")
        run_json("pyramid.py", self.photo, base, "--overwrite")

    def test_dry_run_lists_outputs(self):
        doc = run_json("pyramid.py", self.photo, self.out("d/x"), "--layout", "zoomify", "--dry-run")
        self.assertEqual([o["path"] for o in doc["outputs"]], [self.out("d/x")])
        self.assertFalse(Path(self.out("d/x")).exists())


class DeliveryPdfOptions(ImageTestCase):
    def test_bad_page_ranges_are_input_errors(self):
        for pages in ("3-1", "0", "4", ",", "a"):
            self.assertFailed(run_json("pdf.py", self.pdf, "--pages", pages, "--out-dir", self.out("p"), check=False), "input")

    def test_non_positive_numbers_refused(self):
        for args in (["--dpi", "0"], ["--dpi", "-10"], ["--scale", "0"], ["--width", "0"], ["-q", "500"]):
            self.assertFailed(run_json("pdf.py", self.svg, *args, "-o", self.out("x.png"), check=False), "input")

    def test_svg_keeps_alpha_unless_background_given(self):
        a = run_json("pdf.py", self.svg, "-o", self.out("a.png"))["outputs"][0]
        self.assertTrue(a["has_alpha"])
        b = run_json("pdf.py", self.svg, "--background", "#00ff00", "-o", self.out("b.png"))["outputs"][0]
        self.assertFalse(b["has_alpha"])
        r, g, bl = self.load(self.out("b.png"))(0, 0)[:3]
        self.assertEqual((r, g, bl), (0, 255, 0))

    def test_svg_scale(self):
        o = run_json("pdf.py", self.svg, "--scale", "3", "-o", self.out("s.png"))["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (300, 300))

    def test_custom_megapixel_limit_and_allow_large(self):
        self.assertFailed(run_json("pdf.py", self.pdf, "--pages", "1", "--max-megapixels", "0.5",
                                   "-o", self.out("m.png"), check=False), "refused")
        o = run_json("pdf.py", self.pdf, "--pages", "1", "--max-megapixels", "0.5", "--allow-large",
                     "-o", self.out("m.png"))["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (1240, 1754))

    def test_password(self):
        locked = self.out("locked.pdf")
        encrypted_pdf(locked, "s3cret")
        missing = run_json("pdf.py", locked, "-o", self.out("x.png"), check=False)
        self.assertFailed(missing, "vips")
        self.assertIn("encrypted", missing["error"]["message"])
        self.assertFailed(run_json("pdf.py", locked, "--password", "wrong", "-o", self.out("y.png"), check=False), "vips")
        o = run_json("pdf.py", locked, "--password", "s3cret", "--dpi", "72", "-o", self.out("z.png"))["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (595, 842))
        self.assertLess(self.load(self.out("z.png")).avg(), 254)      # the page content was drawn


class DeliveryAnimateOptions(ImageTestCase):
    def test_bad_speed_and_loop(self):
        for args in (["--speed", "0"], ["--speed", "-2"], ["--loop", "-1"], ["-q", "0"]):
            self.assertFailed(run_json("animate.py", self.anim, *args, "-o", self.out("x.gif"), check=False), "input")

    def test_extract_default_dir_and_format(self):
        import shutil
        src = self.out("a.gif"); shutil.copy(self.anim, src)
        doc = run_json("animate.py", src, "--extract", "--format", "webp")
        paths = [o["path"] for o in doc["outputs"]]
        self.assertEqual(len(paths), 4)
        self.assertTrue(all(Path(p).parent.name == "a_frames" and p.endswith(".webp") for p in paths))
        self.assertTrue(all(o["loader"] == "webpload" for o in doc["outputs"]))

    def test_background_pads_frames_of_different_shape(self):
        a = _solid(self.out("wide.png"), 100, 50, [255, 0, 0])
        b = _solid(self.out("tall.png"), 50, 100, [0, 0, 255])
        # frames are fitted into the first frame's size; the tall blue one is padded left and right
        run_json("animate.py", a, b, "--background", "#00ff00", "-o", self.out("pad.gif"))
        frame1 = self.load(self.out("pad.gif"), page=1)
        self.assertEqual((frame1.width, frame1.height), (100, 50))
        r, g, bl = frame1(5, 25)[:3]
        self.assertGreater(g, 200); self.assertLess(r, 60); self.assertLess(bl, 60)
        r, g, bl = frame1(50, 25)[:3]
        self.assertGreater(bl, 200)

    def test_bracketed_output_name_is_literal(self):
        out = self.out("scan [2].gif")
        doc = run_json("animate.py", self.anim, "--speed", "2", "-o", out)
        self.assertEqual(doc["outputs"][0]["path"], out)
        self.assertEqual(self.load(out, n=-1).get_n_pages(), 4)

    def test_lossless_webp(self):
        run_json("animate.py", self.anim, "--lossless", "-o", self.out("l.webp"))
        a = self.load(self.anim, n=-1)
        b = self.load(self.out("l.webp"), n=-1)
        self.assertEqual((a.extract_band(0, n=3).cast("float") - b.extract_band(0, n=3)).abs().max(), 0)


class DeliveryConvertOptions(ImageTestCase):
    def test_bad_numbers(self):
        for args in (["--max", "0"], ["--max", "-5"], ["-q", "500"], ["--target-kb", "0"]):
            self.assertFailed(run_json("convert.py", self.photo, *args, "-o", self.out("x.jpg"), check=False), "input")

    def test_recursive_and_default_out_dir(self):
        import shutil
        src = Path(self.out("src")); (src / "sub").mkdir(parents=True)
        shutil.copy(self.photo, src / "a.jpg"); shutil.copy(self.png, src / "sub" / "b.png")
        flat = run_json("convert.py", str(src), "--to", "webp")
        self.assertEqual([Path(o["path"]).name for o in flat["outputs"]], ["a_converted.webp"])   # next to the input
        out_dirs = {str(Path(o["path"]).parent) for o in flat["outputs"]}
        self.assertEqual(len(out_dirs), 1)
        again = run_json("convert.py", str(src), "--to", "webp", "--overwrite")    # rerun: own output not re-converted
        self.assertEqual([Path(o["path"]).name for o in again["outputs"]], ["a_converted.webp"])
        deep = run_json("convert.py", str(src), "--to", "webp", "-r", "--out-dir", self.out("deep"))
        self.assertEqual(sorted(Path(o["path"]).name for o in deep["outputs"]), ["a.webp", "b.webp"])

    def test_grey_stays_grey(self):
        g = self.out("g.png")
        self.load(self.photo).colourspace("b-w").write_to_file(g)
        o = run_json("convert.py", g, "-o", self.out("g.jpg"))["outputs"][0]
        self.assertEqual((o["bands"], o["interpretation"]), (1, "b-w"))

    def test_jxl_and_avif_outputs(self):
        for ext, loader in (("jxl", "jxlload"), ("avif", "heifload")):
            if not can_encode(ext):
                continue
            o = run_json("convert.py", self.photo, "-o", self.out(f"x.{ext}"))["outputs"][0]
            self.assertEqual((o["loader"], o["width"]), (loader, 600))

    def test_quality_changes_size(self):
        lo = run_json("convert.py", self.photo, "-q", "20", "-o", self.out("lo.webp"))["outputs"][0]["bytes"]
        hi = run_json("convert.py", self.photo, "-q", "95", "-o", self.out("hi.webp"))["outputs"][0]["bytes"]
        self.assertLess(lo, hi)


class DeliveryResponsiveOptions(ImageTestCase):
    def test_bad_aspect(self):
        for a in ("0:1", "1:0", "-1:2", "x:y"):
            self.assertFailed(run_json("responsive.py", self.photo, "--out-dir", self.out("r"), f"--aspect={a}", check=False), "input")

    def test_alt_is_escaped_and_sizes_used(self):
        doc = run_json("responsive.py", self.photo, "--out-dir", self.out("r"), "--widths", "300", "--formats", "jpg",
                       "--alt", 'Fish & "chips" <b>', "--sizes", "(max-width: 600px) 100vw, 50vw")
        html = doc["html"]
        self.assertIn('alt="Fish &amp; &quot;chips&quot; &lt;b&gt;"', html)
        self.assertIn('sizes="(max-width: 600px) 100vw, 50vw"', html)

    def test_crop_strategy_with_aspect(self):
        for strat in ("centre", "entropy"):
            doc = run_json("responsive.py", self.photo, "--out-dir", self.out(strat), "--widths", "200", "--formats", "png",
                           "--aspect", "1:1", "--crop", strat)
            self.assertEqual((doc["outputs"][0]["width"], doc["outputs"][0]["height"]), (200, 200))

    def test_dry_run_reports_sizes_without_writing(self):
        doc = run_json("responsive.py", self.photo, "--out-dir", self.out("d"), "--widths", "300", "--formats", "jpg", "--dry-run")
        self.assertEqual(doc["status"], "planned")
        self.assertFalse(Path(self.out("d")).exists() and any(Path(self.out("d")).iterdir()))

    def test_default_formats_are_all_writable(self):
        doc = run_json("responsive.py", self.photo, "--out-dir", self.out("f"), "--widths", "200")
        fmts = {Path(o["path"]).suffix.lstrip(".") for o in doc["outputs"] if not o["path"].endswith(".json")}
        self.assertTrue(fmts <= {"avif", "webp", "jpg"})
        self.assertTrue(all(can_encode(f) for f in fmts))
        self.assertEqual("avif" in fmts, can_encode("avif"))


class DeliveryPyramidOptions(ImageTestCase):
    def test_tile_validation(self):
        for args in (["--tile-size", "0"], ["--tile-size", "100000"], ["--overlap", "-1"],
                     ["--tile-size", "64", "--overlap", "64"], ["--tiff", "-q", "0"]):
            self.assertFailed(run_json("pyramid.py", self.photo, self.out("v/x"), *args, check=False), "input")

    def test_iiif2_info(self):
        run_json("pyramid.py", self.photo, self.out("i/scan"), "--layout", "iiif", "--id", "https://ex.org/iiif")
        info = json.loads(Path(self.out("i/scan/info.json")).read_text())
        self.assertEqual(info["@context"], "http://iiif.io/api/image/2/context.json")
        self.assertEqual(info["@id"], "https://ex.org/iiif/scan")

    def test_zoomify_writes_image_properties(self):
        run_json("pyramid.py", self.photo, self.out("z/zoom"), "--layout", "zoomify")
        props = Path(self.out("z/zoom/ImageProperties.xml")).read_text()
        self.assertIn('WIDTH="600"', props); self.assertIn('HEIGHT="400"', props)

    def test_szi_container(self):
        doc = run_json("pyramid.py", self.photo, self.out("s/slide"), "--container", "szi")
        o = doc["outputs"][0]
        self.assertTrue(o["path"].endswith(".szi")); self.assertEqual(o["kind"], "archive")
        self.assertTrue(zipfile.is_zipfile(o["path"]))

    def test_tile_size_overlap_suffix_in_dzi(self):
        run_json("pyramid.py", self.photo, self.out("t/slide"), "--tile-size", "128", "--overlap", "2", "--suffix", ".webp[Q=70]")
        dzi = Path(self.out("t/slide.dzi")).read_text()
        self.assertIn('TileSize="128"', dzi); self.assertIn('Overlap="2"', dzi); self.assertIn('Format="webp"', dzi)
        tiles = list(Path(self.out("t/slide_files")).rglob("*.webp"))
        self.assertTrue(tiles)

    def test_depth_one_is_a_single_level(self):
        run_json("pyramid.py", self.photo, self.out("o/slide"), "--depth", "one", "--tile-size", "256", "--overlap", "0")
        levels = [p for p in Path(self.out("o/slide_files")).iterdir() if p.is_dir()]
        self.assertEqual(len(levels), 1)

    def test_tiff_subifd_and_compression(self):
        run_json("pyramid.py", self.photo, self.out("f/big"), "--tiff", "--subifd", "--compression", "deflate")
        im = self.load(self.out("f/big.tif"))
        self.assertGreaterEqual(im.get("n-subifds"), 1)
        self.assertEqual(self.load(self.out("f/big.tif"), subifd=0).width, 300)

    def test_no_partial_dirs_left(self):
        run_json("pyramid.py", self.photo, self.out("c/slide"))
        leftovers = [p.name for p in Path(self.out("c")).iterdir() if ".partial-" in p.name]
        self.assertEqual(leftovers, [])


class DeliveryThumbnailOptions(ImageTestCase):
    def test_format_suffix_and_quality(self):
        lo = run_json("thumbnail.py", self.photo, "-s", "300", "--format", "webp", "--suffix", "small", "-q", "20",
                      "--out-dir", self.out("a"))["outputs"][0]
        self.assertTrue(lo["path"].endswith("photo_small.webp")); self.assertEqual(lo["loader"], "webpload")
        hi = run_json("thumbnail.py", self.photo, "-s", "300", "--format", "webp", "--suffix", "big", "-q", "95",
                      "--out-dir", self.out("a"))["outputs"][0]
        self.assertLess(lo["bytes"], hi["bytes"])

    def test_linear_differs_from_srgb_shrink(self):
        run_json("thumbnail.py", self.photo, "-s", "60", "--format", "png", "--suffix", "s", "--out-dir", self.out("l"))
        run_json("thumbnail.py", self.photo, "-s", "60", "--format", "png", "--suffix", "lin", "--linear", "--out-dir", self.out("l"))
        a, b = self.load(self.out("l/photo_s.png")), self.load(self.out("l/photo_lin.png"))
        self.assertGreater((a.cast("float") - b).abs().max(), 0)

    def test_recursive(self):
        import shutil
        src = Path(self.out("src")); (src / "sub").mkdir(parents=True)
        shutil.copy(self.photo, src / "top.jpg"); shutil.copy(self.png, src / "sub" / "deep.png")
        flat = run_json("thumbnail.py", str(src), "-s", "40", "--out-dir", self.out("f"))
        self.assertEqual(len(flat["outputs"]), 1)
        deep = run_json("thumbnail.py", str(src), "-s", "40", "-r", "--out-dir", self.out("d"))
        self.assertEqual(len(deep["outputs"]), 2)

    def test_keep_exif(self):
        run_json("thumbnail.py", self.rotated, "-s", "50", "--keep", "exif", "-o", self.out("k.jpg"))
        self.assertIn("exif-data", self.load(self.out("k.jpg")).get_fields())

    def test_bad_quality(self):
        self.assertFailed(run_json("thumbnail.py", self.photo, "-q", "101", "-o", self.out("x.jpg"), check=False), "input")


if __name__ == "__main__":
    unittest.main()
