# How libvips works (the parts that change your code)

Source: libvips official docs — "Technical background > Evaluation", "Opening files", "Threads",
"Checklist for programmers", "Header", `vips_image_new_from_file()`, `vips_init()`
(https://www.libvips.org/API/current/).

## 1. The image model

A `VipsImage` is a rectangle of pixels described by a few header fields:

| Field | Meaning | Typical values |
|---|---|---|
| `width`, `height` | pixels | |
| `bands` | channels per pixel | 1 = grey, 2 = grey+alpha, 3 = RGB, 4 = RGBA or CMYK |
| `format` (`VipsBandFormat`) | numeric type of each band | `uchar` (8-bit), `char`, `ushort` (16-bit), `short`, `uint`, `int`, `float`, `double`, `complex`, `dpcomplex` |
| `interpretation` (`VipsInterpretation`) | what the numbers mean | `srgb`, `b-w`, `rgb16`, `grey16`, `cmyk`, `lab`, `labs`, `labq`, `lch`, `cmc`, `xyz`, `yxy`, `scrgb`, `hsv`, `oklab`, `oklch`, `multiband`, `histogram`, `matrix`, `fourier` |
| `coding` | packed pixel encodings | `none` (normal), `labq`, `rad` |
| `xres`, `yres` | resolution in **pixels per millimetre** (not DPI: DPI = res × 25.4) | |
| `xoffset`, `yoffset` | origin; some ops (smartcrop, text) write results here | |

Everything else is **metadata**: named items such as `icc-profile-data`, `exif-data`, `xmp-data`,
`iptc-data`, `orientation`, `page-height`, `n-pages`, `delay`, `loop`, `interlaced`, `vips-loader`,
`gainmap-data`, `cicp-*`. Metadata is copied from input to output through every operation
(reference counted, so cheap), which is why metadata items must be treated as immutable: in
bindings, change a copy: pyvips `im2 = im.copy(); im2.set_type(...)`, ruby-vips
`im.mutate { |m| m.set_type!(...) }` (`mutate` exists only in ruby-vips; pyvips has no `mutate`).

Arithmetic **promotes** the format: `uchar + uchar` gives `ushort`, `uchar * 1.5` gives `float`.
Savers cast back automatically for common formats, but if you do maths on 8-bit images and want
exact 8-bit output, finish with `.cast("uchar")` — cast **clips** out-of-range values (docs:
"Out of range values are clipped"; floats are truncated, not rounded) — or use operations that
keep the format (`linear(..., uchar=True)`).

## 2. Demand-driven, lazy, streaming

Building an operation does **not** compute pixels. `new_from_file` reads only the header and
returns immediately. Calls like `resize`, `crop`, `colourspace` build a graph. Pixels are computed
only when something *sinks* the pipeline: `write_to_file`, `write_to_buffer`, `write_to_memory`,
`avg()`/`max()`/`stats()`, `numpy()`, `getpoint`, etc.

Consequences:

- Long pipelines cost almost no memory: pixels flow through in small regions, many threads at once.
  libvips is "horizontally threaded" — threads run along the pipeline — so longer pipelines
  parallelise *better*.
- Each sink re-runs the pipeline. If you sink the same intermediate twice (e.g. compute `max()`
  then save), it is computed twice. Cache it with `copy_memory()` (pyvips) if it is reused and
  fits in RAM.
- Errors from a broken file often appear at **save** time, not load time (load only reads the
  header). Wrap the save in your error handling, or load with `fail_on=` to be strict.
- An image used many times inside one pipeline is recomputed each time; again `copy_memory()`.

Recommended order inside a pipeline (from the official checklist): **big resize first**
(ideally inside `thumbnail`), then area filters (sharpen, blur), then point operations
(colour, linear, gamma).

## 3. How files are opened (memory & disc behaviour)

| Strategy | When | Notes |
|---|---|---|
| Direct access (mmap) | `.v`, 8-bit binary PPM/PBM/PNM, Analyze, raw | fastest, many threads read at once |
| Random access via library | tiled TIFF, tiled OpenEXR, FITS, OpenSlide | library is single-threaded; tile cache used |
| Full decompression | most other formats in **random** access mode | images < 100 MB decoded to memory, larger ones to a temp file on disc (threshold `VIPS_DISC_THRESHOLD` / `--vips-disc-threshold`, accepts `k`/`m`/`g`; default 100 MB) |
| Sequential | `access="sequential"` (CLI does it automatically) | streams top-to-bottom from the decoder with a ~100-line cache; huge memory saving |

- `access` (`VipsAccess`): `random` (default in APIs), `sequential` (read the whole image once,
  top-to-bottom; small non-local reads like convolution are fine). (`sequential-unbuffered` is deprecated: use `sequential`.)
- Use sequential whenever you process an image once top-to-bottom (resize, convert, colour,
  watermark, save). **Don't** use it if the pipeline needs pixels out of order: `flip vertical`
  (the docs' example), `rot 90/270` / EXIF autorot (reproduced, gotchas.md#sequential-autorot),
  reading the same image twice (gotchas.md#single-pass). Breaking it gives an "out of order read"
  error at save time — on all but small images.
- `memory=True` forces decode to memory instead of a disc temp file.
- Temp files go to `TMPDIR` (see `vips_image_new_temp_file()`).
- Progressive/interlaced JPEG and interlaced PNG **cannot stream**: the whole image must be
  decoded first. The checklist measured 4 GB / 4.2 s vs 72 MB / 0.26 s for the same image
  non-progressive. Check the `interlaced` metadata item and route such uploads to a separate queue
  or reject them.

## 4. The operation cache

libvips caches recent operations. Two consequences:

- If a file changes on disc between two loads in the same process, the second load can return the
  cached old image. Load with `revalidate=True` (a `VipsForeignLoad` option) to force a re-read.
- For image proxies / services that process many *different* images, the cache only wastes
  memory: disable it (`pyvips.cache_set_max(0)`, C `vips_cache_set_max(0)`). Other knobs:
  `cache_set_max_mem`, `cache_set_max_files`, `cache_set_trace` (or `VIPS_TRACE`,
  `--vips-cache-trace`).

## 5. Threads

- Call init once, single-threaded (bindings do it on import). After that images can be created in
  one thread and read in another — `VipsImage` is immutable.
- Exception: **draw operations** (`draw_circle`, `draw_rect`, `draw_line`, `draw_flood`,
  `draw_image`, `draw_mask`, `draw_smudge`) modify their image in place; never draw on the same
  image from two threads. pyvips copies the image to memory before running a draw operation
  ("MODIFY args need to be copied before they are set", `pyvips/voperation.py`).
- Worker threads per pipeline default to the number of hardware threads. Change with
  `VIPS_CONCURRENCY`, `--vips-concurrency`, or `concurrency_set()`. Suggestion (not measured
  here): when a server runs many requests in parallel, try lower values per process and measure
  throughput on your own workload.
- Errors go to one global error buffer shared by all threads; bindings turn it into exceptions.

## 6. Environment variables and CLI flags

| Variable | CLI flag | Effect |
|---|---|---|
Every variable below is read by libvips 8.19.0's source (file in the last column; checked at the
`v8.19.0` tag on GitHub); CLI flags from `vipsthumbnail --help`.

| Variable | CLI flag | Effect | Source |
|---|---|---|---|
| `VIPS_CONCURRENCY` | `--vips-concurrency` | worker threads per pipeline | `iofuncs/thread.c` |
| `VIPS_DISC_THRESHOLD` | `--vips-disc-threshold` | memory-vs-disc decode threshold (default 100 MB) | `iofuncs/image.c` |
| `VIPS_BLOCK_UNTRUSTED` | — | block all loaders/savers marked *untrusted* at startup | `iofuncs/init.c` |
| `VIPS_MAX_COORD` | `--vips-max-coord` | max coordinate / image dimension (accepts `10m` etc.) | `iofuncs/init.c` |
| `VIPS_LEAK` | `--vips-leak` | leak check on exit + peak memory report | `iofuncs/init.c` |
| `VIPS_TRACE` | `--vips-cache-trace` | print operation-cache activity | `iofuncs/init.c` |
| `VIPS_PROGRESS` | `--vips-progress` | progress indicator | `iofuncs/image.c` |
| `VIPS_INFO` | `--vips-info` | verbose informational messages | `iofuncs/init.c` |
| `VIPS_PROFILE` | `--vips-profile` | profile and dump timing on exit | `iofuncs/init.c` |
| `VIPS_UNLIMITED` | `--vips-unlimited` | disable loader denial-of-service checks — never for untrusted input (the CLI flag is absent in 8.18.0) | `iofuncs/init.c` |
| `VIPS_PIPE_READ_LIMIT` | `--vips-pipe-read-limit` | max bytes read from a pipe | `iofuncs/init.c` |
| `VIPS_NOVECTOR` | `--vips-novector` | disable vectorised paths (docs: the vector path of `conv`/`convi` "can produce slightly different results") | `iofuncs/vector.cpp` |
| `VIPS_WARNING` | — | silence libvips warnings | `iofuncs/init.c` |
| `VIPS_MIN_STACK_SIZE` | — | raise the minimum thread stack (libvips already sets 2 MB by default; docs: "can be important for systems like musl") | `iofuncs/init.c` |
| `G_MESSAGES_DEBUG=VIPS` | — | GLib info/debug messages from libvips (docs: "Using > At the command-line") | GLib |

## 7. Memory allocator on Linux

The docs' checklist: "The default memory allocator on most glibc-based Linux systems (e.g.
Debian, Red Hat) is unsuitable for long-running, multi-threaded processes that involve lots of
small memory allocations ... the use of an alternative memory allocator such as jemalloc is
recommended. Those using musl-based Linux (e.g. Alpine) and non-Linux systems are unaffected."
Typical fix in Docker (package and path verified on Ubuntu 26.04 aarch64):

```dockerfile
RUN apt-get update && apt-get install -y libjemalloc2
ENV LD_PRELOAD=/usr/lib/aarch64-linux-gnu/libjemalloc.so.2   # x86-64: /usr/lib/x86_64-linux-gnu/
```

## 8. The `.v` native format

Fast, unlimited size, keeps all metadata. Use it for intermediates between CLI steps
(`vips invert in.jpg t.v && vips gamma t.v out.tif`). 64-byte header + band-interleaved scanlines
+ optional XML metadata. `vipsheader -f getext x.v` dumps the XML, `vipsedit --setext x.v < m.xml`
replaces it. Resolution in the header is pixels/mm.
