# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Pin a tag rather than `main`.

## Unreleased

### Changed

- README demo now uses a real CC0 photo (Wikimedia Commons, license review confirmed) instead of a
  generated scene; source, author, license and checks are recorded in `assets/CREDITS.md` and tested.
- New wordmark (Fraunces, SIL OFL 1.1) and `lv` monogram icon, built by `tools/build_brand.py`;
  README header switches between light and dark versions.
- README install routes describe what works today: clone + `node bin/install.js` and
  `python3 mcp/server.py`; `npx`/npm routes are marked "after the first npm release"; Cursor,
  Codex and Gemini routes cite each vendor's skills-folder docs and say what was not tested.
- CI pins `ubuntu-26.04` (was `ubuntu-latest`) so the documented 8.18.0 version stays true.
- `tools/bench.py` records the speed, memory and file-size numbers quoted in the docs
  (`benchmarks/results/2026-12-08-darwin-arm64.json`); the docs now cite it.

### Fixed

Data safety (each has a regression test that failed on the previous code):

- The input could be overwritten on case-insensitive filesystems (`Case.jpg` → `-o CASE.jpg`) or
  through a hardlink: the output-equals-input check now uses `os.path.samefile`.
- Filenames containing `[` (e.g. `img [1].jpg`) were cut at the bracket, which destroyed the input or
  an existing file even without `--overwrite`. Only a trailing `.ext[...]` is now read as saver
  options; a literal existing file always wins. Options written in the filename override defaults.
- `bin/install.js --dir` deleted an existing non-empty directory; it now refuses unless the directory
  is a libvips-skill install or `--force` is given.
- `check.py --untrusted` lifted a block set by `LIBVIPS_SKILL_UNTRUSTED`/`VIPS_BLOCK_UNTRUSTED`.
- `metadata.py --set-dpi` reported success for formats/libvips versions that drop the value (JXL on
  8.15.1); it now reads the value back and fails with kind `verification`, removing the file.

Tools:

- MCP could not call flag-only options (`adjust --grayscale/--sepia/--invert/--equalize`) or use
  the default of optional-value flags (`--normalize`, `--sharpen`); the contract now types them as
  boolean / number-or-boolean. Help text no longer shows `%%`. MCP returns -32700/-32600/-32602
  for malformed requests; `--call` errors exit 2 without a traceback.
- `adjust` filters (blur, median, sharpen, pixelate) changed the alpha band; alpha is now untouched.
- `fit --mode cover --no-upscale` returned the source size at the wrong aspect; it now keeps W:H.
- `pdf.py`: an empty or reversed page range completed with no output (now an input error);
  `--background` now applies to SVG; `--dpi/--scale/--width/--max-megapixels` must be positive.
- `palette --swatch` crashed with many colours (block widths now sum exactly).
- `watermark --text ""` crashed; `responsive --aspect 0:1` crashed; `animate --speed 0` and
  `--loop -1` were silently ignored/misread; `convert --max 0` was ignored; `-q` outside 1–100 was
  accepted with a GLib warning; `pyramid` tile size/overlap, `look --columns/--limit`,
  `metadata --keep` tokens and `compare` thresholds are now validated (kind `input`).
- `convert` and `look` re-processed their own earlier outputs when rerun on a folder.
- `avatar`, `fit` and `responsive` `--dry-run` did pixel work (minutes for huge sizes); they now plan
  from the header only and refuse outputs over 100 megapixels.
- `pyramid` could leave a `.partial-*` directory behind on failure.

macOS CI (`macos.yml`) ran for the first time on 2026-12-08: green on libvips 8.18.7 (Homebrew on
`macos-latest`), including the `--fontfile` regression test.

Tests: 173 → 295, including a per-tool policy suite (`tests/test_policy.py`: dry-run writes nothing,
every created file is reported, overwrite and output-equals-input refusals, failure JSON shape,
`--quiet`) and measuring tests for every adjust/watermark/pyramid/pdf option.

Other:

- `watermark.py --fontfile` on macOS: Homebrew's Pango (CoreText) ignored the font file; the tool
  now selects the fontconfig backend when a font file is given.
- Documentation corrections found by an audit, each re-verified:
  - version table rebuilt from 8.15.1, 8.18.0 and 8.19.0 observations: `percent_lum`, CICP, QOI,
    `specific` crop, four non-separable blend modes are 8.19-only; `uhdr2scRGB` became
    `UHDR2scRGB` in 8.19; `keep=gainmap` exists from 8.18; uhdr/dcraw loaders are build options.
  - `cast` clips out-of-range values (it was described as wrapping).
  - DeepZoom of 8000×6000 has 14 levels, not 15.
  - AVIF/HEIF keep high bit depth (12-bit from rgb16); only WebP/GIF force 8-bit.
  - pyvips has no `mutate` (ruby-vips only).
  - Ubuntu 24.04+/Debian 13 ship the library as `libvips42t64`; `apt install libvips-tools`.
  - Env variable table completed from libvips 8.19.0 source (`VIPS_INFO`, `VIPS_PROGRESS`,
    `VIPS_PROFILE`, `VIPS_UNLIMITED`, `VIPS_PIPE_READ_LIMIT`, `VIPS_WARNING`).
  - sequential + autorot fails only above small sizes (600×400 passed, 1200×800 failed).
  - unmeasured performance advice is now labelled as a suggestion; the UltraHDR crop snippet no
    longer references an undefined name.

## 0.1.0

### Added

- 17 tools: `probe`, `thumbnail`, `convert`, `crop`, `fit`, `adjust`, `watermark`, `avatar`,
  `responsive`, `animate`, `pdf`, `pyramid`, `compare`, `palette`, `metadata`, `look`, `check`.
- Shared agent flags on every tool: `--dry-run`, `--json`, `--overwrite`, `--quiet`; one JSON
  success/failure shape; outputs are re-opened before success is reported.
- Machine-readable contract and `doctor`: `python3 scripts/_contract.py --json`.
- Stdio MCP server derived from the contract: `python3 mcp/server.py`.
- Installer: `npx libvips-skill` (Claude Code, `--cursor`, `--codex`, `--project`, `--dir`).
- Claude Code plugin manifest, Gemini CLI extension manifest.
- Works on libvips 8.15.1, 8.18.0 and 8.19.0: argument names and missing operations are detected
  through libvips introspection, AVIF/HEIC writing is probed for real (`doctor` → `can_encode`).
- References verified against libvips 8.19 (version-specific blocks are marked and gated): recipes (executed by the tests), gotchas, formats,
  concepts, security and performance, colour/HDR, bindings (Python, Ruby/Rails, C), CLI, and a
  generated reference of every operation's arguments.
