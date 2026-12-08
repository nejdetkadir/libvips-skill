# libvips gotchas — each one reproduced on a real machine

The long form of SKILL.md's "Gotchas". Every item below was reproduced with libvips 8.19.0
(Homebrew, macOS arm64) and pyvips 3.2.0 unless it quotes the official docs
(https://www.libvips.org/API/current/). Anchors are stable: SKILL.md links to them.

## version-differences

What differs between the libvips versions this skill is tested on. Observed directly on
8.15.1 (Ubuntu 24.04 package), 8.18.0 (Ubuntu 26.04 package) and 8.19.0 (Homebrew) with
`vips -l`, `vips <operation>` and `vipsthumbnail --help`, on 2026-12-08:

| Thing | 8.15.1 | 8.18.0 | 8.19.0 |
|---|---|---|---|
| `thumbnail` profile args | `import_profile`, `export_profile` | `input_profile`, `output_profile` | `input_profile`, `output_profile` |
| `vipsthumbnail` flags | `-o/--output`, `-e/--export-profile`, `-i/--import-profile` | `--path`, `--output-profile`, `--input-profile`; `-o` and `--export-profile` still work | same as 8.18 |
| `sdf`, `maxpair`, `minpair`, `clamp`, Oklab conversions | absent | present | present |
| `percent_lum`, `CICP2scRGB` / `scRGB2CICP`, `qoiload` / `qoisave` | absent | absent | present |
| UltraHDR → scRGB | absent | `uhdr2scRGB` | `UHDR2scRGB` (renamed in 8.19.0, ChangeLog) |
| blend modes `hue`, `saturation`, `colour`, `luminosity` | absent | absent | present |
| smartcrop / thumbnail crop `specific` (+ `interesting_x/y`) | absent | absent | present |
| saver `keep` flag `gainmap` | absent | present | present |
| `vipsthumbnail --size N@` (area) | not tested | "bad geometry spec" | works |
| `tile-width` on a tiled TIFF after load | not reported | reported | reported |

Build-dependent, not version-dependent: `uhdrload`/`uhdrsave` (needs libuhdr) and `dcrawload`
(needs libraw) exist since 8.18.0 according to the libvips ChangeLog, but the Ubuntu 26.04
package is built without them; Homebrew's 8.19.0 has both. Run `doctor` to see your build.

Write code that asks libvips instead of comparing version numbers:
`"output_profile" in pyvips.Introspect.get("thumbnail").optional_input`,
`pyvips.type_find("VipsOperation", "sdf") != 0`, `pyvips.at_least_libvips(8, 18)`.
The tools do this for you (`_common.thumbnail()`, `_common.has_op()`).

## avif-encoder

A saver can exist while its codec is missing. On Ubuntu 24.04 and 26.04, `libvips-dev` pulls in
only the AV1 *decoder* plugin of libheif: reading AVIF works, writing fails with
`heifsave: Unsupported compression`. Install `libheif-plugin-aomenc` (AVIF) and
`libheif-plugin-x265` (HEIC) to encode. Test for real: `doctor` tries a tiny encode per format
(`can_encode`), and `responsive.py` drops formats it cannot write from its defaults.

## pip-pep668

**`pip install pyvips` fails with `error: externally-managed-environment`** on Ubuntu/Debian
system Python (verified on a fresh Ubuntu 26.04 container) and on Homebrew's Python (verified on
macOS: `pip3 install --dry-run pyvips` → `externally-managed-environment`). Use a virtualenv
(`python3 -m venv …`; on Debian/Ubuntu `python3 -m venv` itself fails until you
`apt install python3-venv`), `uv run --with pyvips`, or `pipx`-style isolation. Ubuntu 26.04 has
no `python3-pyvips` apt package (`apt-cache policy python3-pyvips` shows nothing).

## pip-build-headers

With `libvips-dev` installed, `pip install pyvips` compiles the faster API-mode extension and
needs the Python headers: without `python3-dev` it fails with `fatal error: pyconfig.h: No such
file or directory` (verified on Ubuntu 24.04). Install `python3-dev`, or use the distro's
runtime package only (`libvips42t64` on Ubuntu 24.04+ and Debian 13, `libvips42` on Debian 12)
so pyvips uses ABI mode.

## sequential-autorot

**`access="sequential"` + `autorot()` on an orientation 5–8 image fails at save time** — for all
but small images. Measured on 8.19 with orientation-6 JPEGs: 600×400 passed; 1200×800, 2000×1333
and 3000×2000 failed with `VipsJpeg: out of order read at line <height>` (small images fit in the
sequential line cache, so don't rely on a test with a tiny file). A 90°/270° rotation reads the source
column-wise, which a top-to-bottom stream cannot serve. The error appears when the pipeline
runs (on save), not on load.

Fix: peek the header first and only use sequential when no rotation is needed
(`_common.open_image()` does this), or use `thumbnail()` which handles it internally.

```py
head = pyvips.Image.new_from_file(path)                       # header only, cheap
orient = head.get("orientation") if "orientation" in head.get_fields() else 1
im = pyvips.Image.new_from_file(path, access="random" if orient in (5, 6, 7, 8) else "sequential")
```

Other cases that need random access: `flip(vertical)` (the docs' own example, "Opening files"),
90°/270° rotation (reproduced above via `autorot`), and reading one image more than once
(see single-pass below). Large `rotate`/`affine` and `mapim` read pixels out of order too; test
them on full-size images before using sequential mode.

## single-pass

**An image read sequentially can be saved only once.** `thumbnail()` results and
`new_from_file(..., access="sequential")` pipelines stream the decoder top-to-bottom. A second
`write_to_file()` re-runs the pipeline and fails:
`unable to call VipsForeignSavePngFile / VipsJpeg: out of order read at line 500`.
Statistics like `avg()` only work twice because the operation cache returns the first
result; with `pyvips.cache_set_max(0)` they fail the same way.

Fix: render once into memory when you need the pixels more than once.

```py
t = pyvips.Image.thumbnail("in.jpg", 800).copy_memory()
t.write_to_file("a.webp"); t.write_to_file("a.avif")     # both fine
```

## animated-resize

**`resize()` on an animated/multipage strip does not update `page-height`.** A 4-frame
300×300 GIF loaded with `n=-1` is a 300×1200 strip with `page-height=300`; `resize(0.5)`
gives a 150×600 strip whose `page-height` is **still 300**, so savers slice the frames wrongly.
`thumbnail("anim.gif[n=-1]", 100)` gives `page-height=100` (correct).

```py
small = anim.resize(scale).copy()
small.set_type(pyvips.GValue.gint_type, "page-height", round(anim.get_page_height() * scale))
```

## first-page-only

Loaders read **only the first page/frame** by default. Pass `n=-1` (all) or `page=`/`n=`
(`"x.gif[n=-1]"`, `"doc.pdf[page=2,n=1]"`). Pages must share one size to load as a strip;
PDFs/TIFFs with mixed page sizes must be read page by page.

## macos-pyvips-dylib

**pyvips (ABI mode) cannot find Homebrew's libvips on macOS:**
`OSError: cannot load library 'libvips.42.dylib'`. pyvips dlopen()s the leaf name and macOS
does not search `/opt/homebrew/lib`. What was tried:

| Attempt | Result |
|---|---|
| `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib python …` | works |
| `ctypes.CDLL('/opt/homebrew/lib/libvips.42.dylib')` before `import pyvips` | still fails |
| `pip install --no-binary pyvips pyvips` | still ABI mode, still fails |
| `pip install "pyvips[binary]"` | works (bundled libvips 8.18.8, API mode; fewer formats than Homebrew's build) |

The skill's tools re-exec themselves with `DYLD_FALLBACK_LIBRARY_PATH` set when this happens.
ruby-vips 2.3.0 finds Homebrew's libvips without help.

## macos-pkg-config

**Compiling C against Homebrew's libvips fails in pkg-config:**
`Package 'libarchive', required by 'vips', not found`. Homebrew's libarchive is keg-only.
Fix (verified, compiles and runs):

```sh
export PKG_CONFIG_PATH="$(brew --prefix libarchive)/lib/pkgconfig"
cc demo.c $(pkg-config vips --cflags --libs) -o demo
```

## zsh-brackets

**zsh treats `file.jpg[Q=85]` as a glob:** `zsh: no matches found: out.jpg[Q=85]`.
Quote every filename that carries options: `vips copy in.png 'out.jpg[Q=85,strip]'`.
bash prints nothing odd but quoting is still correct.

## filename-options

libvips reads saver/loader options only from a **trailing** `.ext[...]`: `out.jpg[Q=50]` writes
`out.jpg` at Q50, while `scan [2].jpg` and `a[b].png` are written as those literal names
(verified on 8.19, block below). The tools follow the same rule and refuse to treat an existing
literal file as options. Options written in an output filename override the tools' defaults.

```bash
vips copy in.jpg 'scan [2].jpg' && test -f 'scan [2].jpg'
vips copy in.jpg 'a[b].png' && test -f 'a[b].png'
vips copy in.jpg 'o.jpg[Q=50]' && test -f o.jpg && test ! -e 'o.jpg[Q=50]'
```

## gamma-direction

`gamma(exponent=e)` computes `in ** (1/e)` (docs: "Calculate in ** (1 / exponent)").
So **e > 1 brightens** mid-tones: on a 64/128/192 ramp, `exponent=2` gave 127/180/221 and
`exponent=0.5` gave 16/64/144. The default (1/2.2) darkens.

## format-promotion

Arithmetic widens the band format: `uchar + uchar → ushort`, `uchar * 1.5 → float`
(`vips_add()` promotion table). Savers cast common cases, but for exact 8-bit results
clip and cast yourself: `(im * 1.2).cast("uchar")` (cast clips to the range), or use
`im.linear(a, b, uchar=True)`.

## composite-adds-alpha

`base.composite(overlay, "over")` on an RGB base returns **RGBA**. Flatten it again before
saving to a format that should stay opaque, or compare band counts. `arrayjoin` of mixed
3-band and 4-band images fails: `arrayjoin: not one band or 4 bands`; make bands equal first
(`addalpha()` or `flatten()`).

## smartcrop-offsets

`smartcrop()` reports where it cut through the **origin** fields: `out.xoffset == -left`,
`out.yoffset == -top` (verified: offsets -31/-187 ↔ pixel at 31,187). Ask for the attention
centre with `im.smartcrop(w, h, interesting="attention", attention_x=True, attention_y=True)`
→ returns `(image, {"attention_x": …, "attention_y": …})`.

## progressive-memory

Progressive (interlaced) JPEG/PNG cannot stream: the whole image is decoded first. Measured with
`tools/bench.py` (8000×6000 JPEG → 800 px, median of 5 runs, Apple M2, libvips 8.19.0):
`vipsthumbnail` 0.09 s / 42.6 MB peak RSS from a baseline JPEG vs **0.20 s / 179.6 MB** from the
same image saved progressive — [benchmarks/results/2026-12-08-darwin-arm64.json](../benchmarks/results/2026-12-08-darwin-arm64.json). The docs' checklist reports 72 MB vs 3.7 GB on a bigger file. Detect with the `interlaced` metadata
field (present and 1 on progressive files, absent on baseline) and route such uploads separately.

## thumbnail-vs-resize

Prefer `thumbnail(filename, …)` over `new_from_file().resize()`. From the docs: it "combines load
and resize into one step" to use "format library features, such as shrink on load", "will
automatically premultiply and can render vector images directly at the correct size" (checklist),
and exploits "JPEG and TIFF shrink-on-load" (resample section). It also auto-rotates and can
convert to sRGB (`output_profile`). Measured with `tools/bench.py` (8000×6000 JPEG → 800 px,
median of 5, Apple M2, 8.19.0): `vips resize` 0.14 s / 95.5 MB, `vips thumbnail` 0.09 s /
42.4 MB, `vipsthumbnail --linear` 0.27 s / 254.2 MB — [benchmarks/results/2026-12-08-darwin-arm64.json](../benchmarks/results/2026-12-08-darwin-arm64.json).
`thumbnail_image()` has none of the load tricks: the docs call it "just there for emergencies".

## cmyk

CMYK JPEGs load as 4-band `cmyk`. `thumbnail()` returns sRGB automatically; with
`new_from_file` call `icc_transform("srgb", embedded=True)` (docs: uses the embedded profile,
else `input_profile`, else "a compatible profile from the set of built-in profiles") or
`colourspace("srgb")`. Never save CMYK to WebP/PNG.

## keep-metadata

Savers take `keep=` (`none`, `exif`, `xmp`, `iptc`, `icc`, `other`, `all`, and `gainmap` from
8.18 — see version-differences; combine with `:`
on the CLI, e.g. `'out.jpg[keep=icc:exif]'` — verified: EXIF kept, `keep=none` drops it). `strip=True` is still accepted by 8.19 but `keep` is the
current option. After `autorot()` the orientation tag is removed (verified: `orientation`
not in fields), so stripped or not, the result displays upright.

## cache-stale-file

libvips caches operations: if a file is replaced on disk inside one process, a second
`new_from_file` may return the old image. Use `revalidate=True` on load, or
`pyvips.cache_set_max(0)` in services processing many different files (docs checklist).

## untrusted-loaders

`VIPS_BLOCK_UNTRUSTED=1` (or `pyvips.block_untrusted_set(True)`) blocks loaders marked
*untrusted* in `vips -l`. In 8.19 the untrusted loaders are csvload, rawload, vipsload,
analyzeload, ppmload, qoiload, radload, svgload, jp2kload, dcrawload, matload, fitsload,
openexrload, magickload, pdfload, openslideload, jxlload (and the savers qoisave, jp2ksave,
fitssave, magicksave, jxlsave). Loaders *not* marked untrusted in 8.19 (so still available):
jpegload, pngload, webpload, gifload, tiffload, heifload (HEIC/AVIF), uhdrload, matrixload
(from `vips -l foreign`). The 8.18.0 Ubuntu build marks the same loaders untrusted (it has no
qoi/dcraw loaders). Verified: PDF then fails with
`VipsForeignLoad: "doc.pdf" is not a known file format`, JPEG still loads. Finer control:
`pyvips.operation_block_set("VipsForeignLoad", True)` then
`operation_block_set("VipsForeignLoadJpeg", False)` → only JPEG loads.

## decompression-bomb

Opening is header-only and fast, so check `width * height` (and `n-pages`) **before** any
pixel work. `VIPS_MAX_COORD` / `--vips-max-coord` caps any coordinate globally. `check.py
--max-pixels` does this per file.

## text-fonts

`Image.text()` needs Pango + fontconfig. `font="sans 12"` at `dpi=72` is ~12 px high; bigger
text: raise `dpi` or the size. Load a file with `fontfile=` *and* name it in `font`.
**macOS (Homebrew): `fontfile` is silently ignored** — Pango renders through CoreText there.
Measured with JetBrains Mono: "iiii" 127 px vs "mmmm" 536 px (wrong font); with
`PANGOCAIRO_BACKEND=fc` set before the first text call: 379 vs 378 px (correct). Set it in the
environment, or `os.environ.setdefault("PANGOCAIRO_BACKEND", "fc")` before the first `text()`
(`watermark.py --fontfile` does this). For several font files at once, list them in a private
`fonts.conf` and point `FONTCONFIG_FILE` at it (see `tools/build_brand.py`).
`rgba=True` renders colour emoji and `<span foreground="red">` markup; otherwise the result is
a 1-band 0–255 mask you colour yourself. Text is Pango markup: escape `& < >`.

## draw-mutates

`draw_*` operations modify the image in place. pyvips copies the image to memory first and
returns the drawn copy, but never draw on one image from two threads (docs: Threads).

## pdf-dpi

`pdfload` renders at 72 dpi by default: an A4 page is 595×842. `dpi=150` gives 1240×1754.
`n=-1` stacks pages: three A4 pages = 595×2526. pdfload is *untrusted*.

## jemalloc

Long-running multithreaded services on glibc Linux should preload jemalloc; glibc malloc
fragments under libvips' allocation pattern (docs checklist). musl/Alpine, macOS, Windows
are unaffected.

## frame-delays

Frame delays are not stored exactly. GIF stores 10 ms steps: 55 → 60, 123 → 120, 5 → 0.
WebP keeps 55, 123 and 1000 exactly but a 5 ms delay read back as 100. Use multiples of 10 ms
of at least 20 ms for predictable playback (`animate.py` warns about both cases).

## truncated-files

With the default `fail_on="none"` a truncated JPEG loads and decodes **without any error**; the
missing part is filled with mid-grey (verified on 8.19 with a JPEG cut after 4000 bytes: no
error, the decoded average stays near mid-grey). Pass `fail_on="truncated"` (or `"error"`,
`"warning"`) to get `premature end of JPEG image`. `check.py --decode` does this.

## n-on-stills

`jpegload` rejects page options: `vips copy 'photo.jpg[n=-1]' x.png` fails with
``jpegload: no property named `n'`` (pngload, webpload, gifload, heifload, tiffload and pdfload
accept `n`/`page`). Code that takes any input should try `n=-1` and fall back to a plain load.

## exif-strings

Setting string fields such as `exif-ifd0-Copyright`, `exif-ifd0-Artist`,
`exif-ifd0-ImageDescription` on a copy **is** written by the JPEG, PNG, WebP, AVIF, HEIC and JXL
savers, but **not** by TIFF, GIF or JPEG 2000 (verified, 8.19). GPS lives in `exif-ifd3-*`;
`image.remove()` on each field drops it on save while the rest of EXIF stays. WebP, GIF, AVIF and HEIC store no DPI
(300 reads back as 25.4); JPEG, PNG and TIFF do; JXL does in 8.19.0 but not in 8.15.1 (both verified — `metadata.py --set-dpi` reads the value back and fails instead of writing a wrong file). `keep="icc"` drops EXIF *and* orientation.

## heif-avif

AVIF and HEIC both load through `heifload`; tell them apart with the `heif-compression` field
(`av1` vs `hevc`). The output suffix picks the codec: `.avif` → AV1, `.heic` → HEVC (heifsave's
own default `compression` is `hevc`).

## dzsave-quirks

`dzsave` writes `vips-properties.xml` next to the output directory for the google, zoomify and
iiif layouts (inside `<name>_files/` for dz). With `container="zip"` and an output name without
a suffix it writes a file with **no extension** — always give `.zip`/`.szi`. DeepZoom of a
600×400 image has 11 levels (tile 254, overlap 1); an 8000×6000 image has 14 (directories
`0`–`13` in `<name>_files/`; don't count the `vips-properties.xml` file next to them).

## write-to-memory

`image.write_to_memory()` returns a cffi buffer; wrap it in `bytes()` before hashing or
comparing byte by byte.

## arrayjoin-cells

`arrayjoin` pads every cell to the largest cell, so a strip of different widths gets gaps; use
`hjoin`-style chains (`a.join(b, "horizontal")`) for tight strips, or `gravity` each cell to a
common size first.
