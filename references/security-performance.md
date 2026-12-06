# Untrusted uploads and production services

Sources: the official "Checklist for programmers using libvips", `vips_block_untrusted_set()`,
`vips_operation_block_set()`, `vips_image_new_from_file()`, `vips_concurrency_set()`,
`vips_cache_set_max()`; measurements from this repository's tests. Python blocks are executed by
the test suite.

## The upload checklist

1. **Allow only the loaders you need.** Block the untrusted ones (pdf, svg, jxl, magick, raw,
   openslide, fits, …) — or everything except an allow-list.
2. **Open, then check the header before touching pixels.** Opening is header-only and fast;
   reject absurd dimensions (decompression bombs), too many pages, wrong loader.
3. **Route progressive JPEG/PNG away from the fast path.** They cannot stream (see
   gotchas.md#progressive-memory).
4. **Decode strictly when correctness matters:** `fail_on="error"` (or `"truncated"`).
   The default `none` quietly fills the missing part of a truncated JPEG with grey and reports no
   error (verified on 8.19; see gotchas.md#truncated-files).
5. **Re-encode, never pass the original through,** and strip metadata (`keep="none"` or
   `keep="icc"`): EXIF can hold GPS coordinates and large blobs.
6. **Use `thumbnail`/`thumbnail_buffer` as the decode** — it uses the loaders' shrink-on-load
   features (docs: "JPEG and TIFF shrink-on-load"; vector formats are rendered "directly at the
   correct size"), which cuts memory: 42.4 MB vs 95.5 MB peak for `resize` on an 8000×6000 JPEG
   ([benchmarks/results/2026-12-08-darwin-arm64.json](../benchmarks/results/2026-12-08-darwin-arm64.json)). JPEG shrink-on-load goes to at most 1/8 (`jpegload --shrink` max 8), so memory does not
   shrink without limit.
7. **Isolate.** Process uploads in a worker with memory and time limits (container,
   `ulimit -v`, systemd `MemoryMax=`), not in your web server process.

```python
import pyvips
from pathlib import Path

# requires: arg:thumbnail_buffer.output_profile
ALLOWED = {"jpegload", "jpegload_buffer", "pngload", "pngload_buffer", "webpload", "webpload_buffer",
           "heifload", "heifload_buffer", "gifload", "gifload_buffer"}
MAX_PIXELS = 40_000_000           # e.g. 40 MP
MAX_PAGES = 50

pyvips.block_untrusted_set(True)  # same as VIPS_BLOCK_UNTRUSTED=1 at startup


def safe_thumbnail(data: bytes, width: int = 1600) -> bytes:
    head = pyvips.Image.new_from_buffer(data, "")                     # header only
    loader = head.get("vips-loader")
    if loader not in ALLOWED:
        raise ValueError(f"format not allowed: {loader}")
    pages = head.get("n-pages") if head.get_typeof("n-pages") else 1
    if head.width * head.height > MAX_PIXELS or pages > MAX_PAGES:
        raise ValueError(f"image too large: {head.width}x{head.height}x{pages}")
    if head.get_typeof("interlaced"):
        raise ValueError("progressive image: send to the slow queue")
    out = pyvips.Image.thumbnail_buffer(data, width, size="down", fail_on="error",
                                        output_profile="srgb")
    return out.write_to_buffer(".jpg", Q=82, keep="none")


jpeg = safe_thumbnail(Path("in.jpg").read_bytes())
assert jpeg[:2] == b"\xff\xd8"
try:
    safe_thumbnail(Path("doc.pdf").read_bytes())
    raise AssertionError("pdf should have been refused")
except pyvips.Error:
    pass                          # blocked loader: libvips says "not a known file format"
pyvips.block_untrusted_set(False)
```

Fine-grained blocking, e.g. *only* JPEG and PNG:

```python
import pyvips
from pathlib import Path
pyvips.operation_block_set("VipsForeignLoad", True)          # every loader
pyvips.operation_block_set("VipsForeignLoadJpeg", False)     # re-enable JPEG
pyvips.operation_block_set("VipsForeignLoadPng", False)
assert pyvips.Image.new_from_file("in.jpg").width == 600
pyvips.operation_block_set("VipsForeignLoad", False)         # undo for the rest of this demo
```

Class names for `operation_block_set` come from `vips -l` (`VipsForeignLoadJpeg`,
`VipsForeignLoadPng`, `VipsForeignLoadWebp`, `VipsForeignLoadHeif`, `VipsForeignLoadNsgif`, …).
Blocking a parent class blocks every subclass (file, buffer and source variants).

This skill's tools: `LIBVIPS_SKILL_UNTRUSTED=1` blocks untrusted loaders in every tool;
`check.py --untrusted --max-pixels … --formats jpeg,png,webp --decode` runs the checks above and
reports each rule.

## Limits and knobs

| Need | How |
|---|---|
| Cap any image dimension | `VIPS_MAX_COORD=20000` (also `--vips-max-coord`; accepts `10m`) |
| Loader safety limits | on by default; `unlimited=True` / `--vips-unlimited` removes them — never for untrusted data |
| Fewer threads per request | `VIPS_CONCURRENCY=2` or `pyvips.concurrency_set(2)` |
| No cross-request cache | `pyvips.cache_set_max(0)` (docs: the cache is useless for image proxies) |
| Memory vs disc for random-access decodes | `VIPS_DISC_THRESHOLD=500m`; temp files go to `TMPDIR` |
| Re-read a replaced file | `revalidate=True` on load |
| Leak check / peak memory | `VIPS_LEAK=1` or `--vips-leak` |
| glibc fragmentation | preload jemalloc (`LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libjemalloc.so.2`) |

## Throughput

- Many small independent images: running several processes with `concurrency=1` each is one
  option (`thumbnail.py --jobs N` does this). Not benchmarked here — compare it with one process
  using all threads on your own workload.
- `access="sequential"` for single top-to-bottom passes; it saves memory on big images. Don't
  use it when the pipeline rotates, flips vertically or reuses the image (gotchas.md).
- Long pipelines are cheap: libvips threads run along the pipeline. Big shrink first, then area
  filters, then point operations.
- Measured with `tools/bench.py` (8000×6000 JPEG → 800 px, median of 5 runs, Apple M2, libvips
  8.19.0): `vips thumbnail` 0.09 s / 42.4 MB peak RSS, `vips resize` 0.14 s / 95.5 MB,
  `vipsthumbnail` from a progressive JPEG 0.20 s / 179.6 MB, `vipsthumbnail --linear` 0.27 s /
  254.2 MB — [benchmarks/results/2026-12-08-darwin-arm64.json](../benchmarks/results/2026-12-08-darwin-arm64.json). Rerun it on your hardware.
