---
name: libvips-skill
description: 'Process images with local libvips: thumbnails and resizing, format conversion (HEIC, WebP, AVIF, JPEG, PNG, GIF, TIFF, JXL), smart crop, fit and pad, watermarks, avatars, responsive srcset sets, animated GIF/WebP, PDF/SVG pages to images, deep-zoom tile pyramids, image comparison, colour palettes, EXIF/metadata, upload validation, and writing pyvips, ruby-vips, C or vips CLI code. Use whenever the user mentions an image file (jpg, png, webp, heic, avif, gif, tiff, svg, a PDF page) or image work such as resize, compress, crop, convert or strip EXIF, even without saying libvips. Needs libvips and Python 3.9+; no cloud.'
---

# libvips skill

Local image processing with [libvips](https://www.libvips.org): fast, low-memory, streaming.
Ready tools for the common jobs, a machine-readable contract, and verified reference material
for writing your own pyvips / ruby-vips / C / CLI code.

## Quick start

Run tools as `python3 <skill-dir>/scripts/<name>.py …` (`<skill-dir>` = the folder holding this
file). They need libvips and the `pyvips` package; if pyvips is missing they re-run themselves
through `uv` when it is installed, and on macOS they fix the Homebrew library path themselves.
Every tool shares:

- `--dry-run` reads headers and validates, writes nothing, prints the plan
- `--json` one JSON document on stdout: `{"status":"completed","outputs":[{path,width,height,bands,format,interpretation,has_alpha,pages,loader,bytes}]}` or `{"status":"failed","exit_code":N,"error":{"kind","code","message","hint"}}`
- `--overwrite` needed to replace an existing file; an output that is the same file as an input (case-insensitive aliases and hard links included) is always refused
- `--quiet`, `--help` (with examples)

Default output name when `-o` is omitted: `<input dir>/<stem>_<suffix>.<ext>`. Exit codes: 0 ok,
1 failure, 2 usage, 127 libvips/pyvips missing. `python3 scripts/_contract.py doctor` shows what
this machine supports (formats, text rendering); `python3 scripts/_contract.py --json --tool NAME`
gives a tool's full argument schema.

## Workflow

1. **Probe first**: `probe.py FILE` — size, upright size after EXIF rotation, pages/frames, CMYK,
   16-bit, progressive, alpha, ICC. Decide from facts, not the file extension.
2. **Pick the tool** from the table below. One ordinary request is usually one call.
3. Unsure about arguments or output names? Add `--dry-run --json` first.
4. **Run** with `--json` and read `outputs` (the tool already re-opened every file to prove it decodes).
5. **Check what matters** for the request: `probe.py`, `check.py` (rules), `compare.py` (quality vs original).
6. **Look** when the result is visual (crop, watermark, fit, avatar, adjust): `look.py OUT… -o sheet.png`,
   then open the sheet image. Never claim a visual result you have not seen.
7. Keep originals: never write over the input; use a new name or `--out-dir`.

Ask before acting only when the answer changes the output and cannot be inferred: target size
when none is given for a resize, lossy vs lossless when converting archival material, crop
strategy when a crop could cut off the subject. Otherwise use the defaults and say which ones.

## What each request maps to

| User says | Run |
|---|---|
| "what is this image / why won't it open" | `probe.py img` (`--all` metadata, `--stats` pixels); `check.py img --decode` for corruption |
| "make thumbnails / resize to 800 wide / shrink this folder" | `thumbnail.py in --size 800x` · folder: `thumbnail.py dir/ -r --size 400 --format webp --out-dir thumbs/` |
| "square thumbnail / crop to 16:9 / remove the white border" | `thumbnail.py in --size 300x300 --crop attention` · `crop.py in --aspect 16:9` · `crop.py in --trim` · exact box: `crop.py in --box X,Y,W,H` |
| "convert HEIC/PNG to JPEG/WebP/AVIF", "compress", "under 200 KB" | `convert.py in -o out.webp` · `--max 2048` · `--target-kb 200` · folder: `convert.py dir/ --to webp --out-dir web/` |
| "OG image 1200×630 / Instagram 1080×1080 / story 1080×1920 / product on white" | `fit.py in 1200x630 --mode cover` · `--mode contain --background "#fff"` · `--mode blur` · `--trim --mode contain --padding 0.08` |
| "srcset / responsive images / <picture>" | `responsive.py in --out-dir public/img` (`--widths`, `--formats avif,webp,jpg`, `--aspect`) |
| "add a watermark / copyright / logo" | `watermark.py in --text "© Name"` · `--logo logo.png --width 0.2` · `--tile --angle -30 --opacity 0.15` |
| "profile picture / circle avatar / rounded corners" | `avatar.py face.jpg --size 512 -o a.png` · `--shape rounded --radius 32 --size 800x450` |
| "brighter / more contrast / B&W / sepia / sharpen / blur / straighten" | `adjust.py in --brightness 1.1 --contrast 1.2` · `--normalize --sharpen` · `--grayscale` · `--rotate 2.5` (ops apply in the order given) |
| "make a GIF / GIF to WebP / speed up / extract frames" | `animate.py f1.png f2.png -o a.gif --delay 200` · `animate.py a.gif -o a.webp` · `--speed 2` · `--extract --out-dir frames/` |
| "PDF pages to PNG / SVG to PNG at 1024" | `pdf.py doc.pdf --dpi 150 --pages 1,3-5 --out-dir pages/` · `pdf.py icon.svg --width 1024 -o icon.png` (SVG stays transparent unless `--background`) |
| "zoomable image / deep zoom / IIIF / map tiles / pyramidal TIFF" | `pyramid.py big.tif out/slide` · `--layout iiif3 --id URL` · `--layout google` · `--tiff` |
| "did the export change it / diff these / how much quality lost" | `compare.py a b --diff diff.png --side-by-side pair.jpg` (`--fail-over DE` makes it a gate) |
| "dominant colours / brand palette / text colour for this background" | `palette.py img --colours 6 --swatch sw.png` |
| "strip EXIF / remove GPS / fix orientation / set 300 dpi / copyright" | `metadata.py in --strip -o out` · `--remove-gps` · `--orientation reset` · `--set-dpi 300 --copyright "…"` |
| "is this upload safe / validate before processing" | `check.py up --untrusted --decode --max-pixels 40M --max-bytes 15M --formats jpeg,png,webp,heic` |
| "show me the results / contact sheet / before-after" | `look.py out/*.webp -o sheet.png` · `look.py before.jpg after.jpg -o pair.jpg --size 600` |

Not covered by a tool (write code with the references): face detection, background removal, OCR,
AI upscaling, generating images from prompts — say so instead of improvising. Video → ffmpeg.

## Writing code instead of running a tool

When the user wants image processing **inside their app** (upload pipeline, Rails variant, API
handler), write code, not tool calls. Start from [references/recipes.md](references/recipes.md)
(every runnable snippet there is executed by the test suite) and [references/bindings.md](references/bindings.md)
(pyvips, ruby-vips, Rails Active Storage / image_processing, C). Rules that prevent most bugs:

- Start from `thumbnail` / `thumbnail_buffer` whenever input is a file or bytes: shrink-on-load,
  EXIF rotation, `output_profile="srgb"` (8.15: `export_profile`); measured 0.09 s / 42 MB vs
  `resize` 0.14 s / 96 MB on an 8000×6000 JPEG (benchmarks/results/2026-12-08-darwin-arm64.json).
- Pixels are computed lazily: errors surface on **save**. Catch `pyvips.Error` around the write.
- Sequential images (thumbnail results, `access="sequential"`) can be saved **once**; call
  `.copy_memory()` before saving several variants.
- Load all frames with `n=-1`; after resizing a strip fix `page-height` (or use `thumbnail`).
- Exact operation names, arguments and enums: grep [references/operations-full.md](references/operations-full.md)
  (generated from libvips 8.19) or run `vips <operation>`.

## Gotchas (each reproduced; details in references/gotchas.md)

- `access="sequential"` + `autorot()` on EXIF orientation 5–8 → "out of order read" at save. [→](references/gotchas.md#sequential-autorot)
- A sequential image saved twice fails the second time; `copy_memory()` first. [→](references/gotchas.md#single-pass)
- `resize()` of an animated strip keeps the old `page-height`; frames break. [→](references/gotchas.md#animated-resize)
- Loaders read only page/frame 1 unless `n=-1`; `jpegload` rejects `n`. [→](references/gotchas.md#first-page-only)
- macOS: pyvips can't find Homebrew's libvips (`libvips.42.dylib`); C needs libarchive's pkg-config path. [→](references/gotchas.md#macos-pyvips-dylib)
- zsh: quote `'out.jpg[Q=85]'` or you get "no matches found". [→](references/gotchas.md#zsh-brackets)
- Versions differ (Ubuntu 24.04 = 8.15: `export_profile` not `output_profile`, no `sdf`); AVIF writing needs libheif's encoder plugin. Ask libvips, don't assume. [→](references/gotchas.md#version-differences)
- `gamma(exponent=e)` is `in ** (1/e)`: e > 1 brightens. [→](references/gotchas.md#gamma-direction)
- `composite` onto RGB returns RGBA; JPEG savers flatten alpha onto **black** by default. [→](references/gotchas.md#composite-adds-alpha)
- Progressive JPEG/PNG can't stream: measured 180 MB vs 43 MB peak for the same thumbnail. Check `interlaced`. [→](references/gotchas.md#progressive-memory)
- Truncated JPEGs decode silently as grey unless `fail_on="truncated"`. [→](references/gotchas.md#truncated-files)
- Untrusted input: `VIPS_BLOCK_UNTRUSTED=1` blocks pdf/svg/jxl/magick/raw…; check dimensions before pixels. [→](references/gotchas.md#untrusted-loaders)
- GIF delays round to 10 ms; WebP turned a 5 ms delay into 100. [→](references/gotchas.md#frame-delays)

## Report back

```text
Done: <what was produced>  (or Failed: <error.message> + hint)
Files: <path>  <W>x<H> <format> <size>   (one line per output, from the JSON)
Check: <what you verified: probe / compare dE00 / check rules / looked at sheet.png>
Notes: <defaults you chose, anything lossy, anything you could not do>
```

## References

| File | Open when |
|---|---|
| [references/recipes.md](references/recipes.md) | writing pyvips code or vips CLI commands for any task (tested snippets) |
| [references/bindings.md](references/bindings.md) | Ruby / Rails / C / other languages, binding conventions |
| [references/gotchas.md](references/gotchas.md) | something fails or looks wrong; before shipping a pipeline |
| [references/formats.md](references/formats.md) | choosing a format or saver/loader options (Q, effort, keep, palette…) |
| [references/concepts.md](references/concepts.md) | memory, threading, caching, access modes, env variables |
| [references/security-performance.md](references/security-performance.md) | user uploads, services, limits, throughput |
| [references/color.md](references/color.md) | ICC profiles, CMYK, wide gamut, UltraHDR / CICP HDR |
| [references/cli.md](references/cli.md) | `vips`, `vipsheader`, `vipsthumbnail`, `vipsedit` usage |
| [references/operations.md](references/operations.md) | "which operation does X?" |
| [references/operations-full.md](references/operations-full.md) | exact arguments of every operation (grep, don't read whole) |
