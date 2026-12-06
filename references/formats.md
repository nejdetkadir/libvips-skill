# Formats: what to load, what to save, and with which options

Option names below come from `vips <saver>` on libvips 8.19.0 (Homebrew build: every optional
library enabled). Your build may lack a format: run
`python3 scripts/_contract.py doctor` or `vips -l foreign`. Exact argument lists, defaults and
ranges for every loader/saver are in [operations-full.md](operations-full.md) (grep `jpegsave`).

The saver is chosen from the **output suffix**. The loader is chosen by **sniffing bytes**, not the
suffix (a PNG named `.jpg` loads as PNG; `vips-loader` metadata tells you which one ran).

## Choosing an output format

| Goal | Format | Why |
|---|---|---|
| Photos on the web, maximum compatibility | JPEG `Q≈80-85`, `optimize_coding`, `keep=icc` or `none` | universal |
| Photos on the web, smaller | WebP `Q≈75-80` or AVIF `Q≈50-60` | smaller files than JPEG in the measurement below; check browser support for your audience (e.g. caniuse.com) |
| Graphics, screenshots, transparency | PNG (lossless) or WebP `lossless=True`; PNG `palette=True` for flat colours | |
| Animation | WebP (full colour, alpha) or GIF (≤256 colours per frame) | |
| Archival / print / further editing | TIFF (`compression="deflate"` or `"lzw"`, 16-bit kept) or PNG | lossless, keeps bit depth |
| Huge images for zoomable viewers | `dzsave` (DeepZoom/IIIF/Google) or pyramidal tiled TIFF | see recipes.md#pyramids |
| Next-gen, high fidelity | JPEG XL `.jxl` | check browser support for your audience before using it on the web |
| HDR | UltraHDR JPEG (gain map), AVIF/JXL/PNG with CICP | see color.md |

Measured with `tools/bench.py` on one 800×533 image (a thumbnail of a generated perlin-noise
JPEG — smoother than a photo), libvips 8.19.0 Homebrew: JPEG Q75 35.8 KB, JPEG Q82 +
optimize_coding 38.0 KB, WebP Q80 16.8 KB, AVIF Q50 6.9 KB, HEIC Q50 10.0 KB, JXL Q75 10.3 KB,
PNG compression 9 275.3 KB, PNG palette 216.6 KB — [benchmarks/results/2026-12-08-darwin-arm64.json](../benchmarks/results/2026-12-08-darwin-arm64.json). Ratios depend heavily on content;
measure your own images (`convert.py --target-kb` searches the quality for you).

## Savers and their useful options

Common to every saver: `keep` (`none exif xmp iptc icc other all`, plus `gainmap` from 8.18;
combined with `:` on the CLI;
**default keeps everything**), `background` (used when flattening alpha), `page_height`, `profile`
(ICC profile to attach, or `none`).

| Saver (suffixes) | Options (8.19) | Notes |
|---|---|---|
| `jpegsave` (.jpg .jpeg .jpe .jfif) | `Q` (75), `optimize_coding`, `interlace`, `subsample_mode` (auto/on/off), `trellis_quant`, `overshoot_deringing`, `optimize_scans`, `quant_table` (0-8), `restart_interval` | no alpha: an RGBA image is flattened onto `background` — **black by default** (verified) — so flatten onto white yourself. Chroma subsampling turns off automatically at Q ≥ 90. `trellis_quant`/`optimize_scans`/`quant_table` need mozjpeg. Docs' "maximum compression with mozjpeg": `strip, optimize-coding, interlace, optimize-scans, trellis-quant, quant_table=3` |
| `webpsave` (.webp) | `Q` (75), `lossless`, `near_lossless`, `exact`, `preset` (default picture photo drawing icon text), `smart_subsample`, `smart_deblock`, `alpha_q`, `effort` (0-6, 4), `target_size`, `passes`, `min_size`, `kmin`, `kmax`, `mixed` | animation from `delay`/`loop` metadata; `exact` keeps RGB under transparent pixels |
| `heifsave` (.heic .heif .avif) | `Q` (50), `lossless`, `compression` (hevc avc jpeg av1), `effort`, `subsample_mode`, `encoder` (auto aom rav1e svt x265), `bitdepth`, `tune` | the `.avif` suffix selects AV1 (verified: `heif-compression: av1`); `.heic` gives HEVC |
| `jxlsave` (.jxl) | `Q`, `distance` (butteraugli; overrides Q), `effort`, `lossless`, `tier`, `bitdepth`, `interlace`, `progressive` | marked *untrusted* |
| `pngsave` (.png) | `compression` (0-9), `interlace`, `filter`, `palette`, `Q` (palette quality), `dither`, `bitdepth` (1 2 4 8 16), `effort` | `palette=True` quantises to ≤256 colours (big savings for graphics) |
| `gifsave` (.gif) | `dither`, `effort`, `bitdepth`, `interframe_maxerror`, `reuse`, `interpalette_maxerror`, `interlace`, `keep_duplicate_frames` | |
| `tiffsave` (.tif .tiff) | `compression` (none jpeg deflate packbits ccittfax4 lzw webp zstd jp2k), `Q`, `predictor`, `tile`, `tile_width`, `tile_height`, `pyramid`, `subifd`, `bigtiff`, `miniswhite`, `bitdepth`, `resunit`, `xres`, `yres`, `region_shrink`, `level`, `lossless`, `depth`, `premultiply`, `properties` | keeps 16-bit/float; `pyramid` + `tile` = pyramidal TIFF |
| `uhdrsave` | `gainmap_scale_factor`, `peak_brightness`, `max_content_boost` + the JPEG options | used automatically for JPEG output when the image has a gain map |
| `dzsave` (.dz .szi, dir) | `layout` (dz zoomify google iiif iiif3), `suffix`, `overlap`, `tile_size`, `centre`, `depth` (onepixel onetile one), `angle`, `container` (fs zip szi), `compression`, `region_shrink`, `skip_blanks`, `id`, `Q`, `keep` (default strips everything) | |
| `jp2ksave`, `fitssave`, `magicksave`, `qoisave`, `radsave`, `ppmsave`, `csvsave`, `matrixsave`, `rawsave`, `vipssave` | see operations-full.md | |

## Loaders and their useful options

Common to every loader: `access` (random / sequential), `memory`, `fail_on`
(none truncated error warning; default `none` = permissive), `revalidate`.

| Loader | Options | Notes |
|---|---|---|
| `jpegload` | `shrink` (1 2 4 8: decode at reduced size, very fast), `autorotate`, `unlimited` | `thumbnail` uses `shrink` for you |
| `pngload` | `page`, `n`, `unlimited` | `unlimited`: "Remove all denial of service limits" — never for untrusted files |
| `webpload` | `page`, `n`, `scale` | `scale` renders at a smaller size cheaply |
| `gifload` | `page`, `n` | libnsgif |
| `heifload` (.heic .heif .avif) | `page`, `n`, `thumbnail` (use the embedded thumbnail), `unlimited` | |
| `tiffload` | `page`, `n`, `autorotate`, `subifd`, `unlimited` | pyramid levels are pages or subifds |
| `pdfload` | `page`, `n`, `dpi` (72), `scale`, `background`, `password`, `page_box` | poppler; *untrusted* |
| `svgload` | `dpi`, `scale`, `unlimited`, `stylesheet`, `high_bitdepth` | librsvg; *untrusted* |
| `jxlload` | `page`, `n` | *untrusted* |
| `dcrawload` (RAW camera) | see `vips dcrawload` | *untrusted* |
| `openslideload` (.svs .ndpi .mrxs …) | `level`, `autocrop`, `associated`, `attach_associated`, `rgb` | whole-slide images; *untrusted* |
| `uhdrload` | | JPEG with a gain map; picked automatically |
| `magickload` | `density`, `page`, `n` | ImageMagick fallback for everything else; *untrusted*, priority -100 |

Untrusted loaders (blocked by `VIPS_BLOCK_UNTRUSTED` / `block_untrusted_set(True)`) in 8.19:
csv, raw, vips, analyze, ppm, qoi, rad, svg, jp2k, dcraw, mat, fits, openexr, magick, pdf,
openslide, jxl. Loaders not marked untrusted in 8.19 (`vips -l foreign`): jpeg, png, webp, gif,
tiff, heif (HEIC/AVIF), uhdr, matrix — so a sensible allow-list for user uploads is JPEG, PNG,
WebP, GIF, TIFF and HEIF/AVIF.

## Bit depth and colour on save

JPEG converts automatically (docs: "The image is automatically converted to RGB, Monochrome or
CMYK before saving"). WebP and GIF write 8-bit. **AVIF/HEIF keep high bit depth**: a 16-bit
`rgb16` image saved as `.avif` reloads as `ushort` with `bits-per-sample` 12 (verified below).
Cast yourself when you care how it is mapped: `colourspace("srgb")` maps `rgb16` to 8-bit
correctly; a bare `cast("uchar")` on 16-bit data clips (docs: "Out of range values are clipped",
floats truncated).

```python
import pyvips
img16 = pyvips.Image.new_from_file("in.jpg").colourspace("rgb16")
assert pyvips.Image.new_from_buffer(img16.write_to_buffer(".webp"), "").format == "uchar"
clipped = pyvips.Image.new_from_list([[1000, 300, 100]]).cast("ushort").cast("uchar")
assert clipped.tolist() == [[255, 255, 100]]
```

```python
import pyvips
# requires: encode:avif
img16 = pyvips.Image.new_from_file("in.jpg").colourspace("rgb16")
back = pyvips.Image.new_from_buffer(img16.write_to_buffer(".avif"), "")
assert back.format == "ushort" and back.get("bits-per-sample") == 12
```
