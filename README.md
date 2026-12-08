<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.png">
  <img src="assets/wordmark-light.png" width="420" alt="libvips skill">
</picture>

**Give your coding agent a fast, local image processor.**

Claude Code, Cursor, Codex, Gemini CLI or any MCP client resizes, converts, crops, watermarks,
checks and compares images with [libvips](https://www.libvips.org), then verifies its own output.
No cloud · No API keys · Images never leave your machine.

[![tests](https://github.com/nejdetkadir/libvips-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/nejdetkadir/libvips-skill/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/libvips-skill)](https://www.npmjs.com/package/libvips-skill)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![libvips 8.15 | 8.18 | 8.19](https://img.shields.io/badge/libvips-8.15%20%7C%208.18%20%7C%208.19-informational)
![python 3.9+](https://img.shields.io/badge/python-3.9%2B-informational)

<img src="assets/demo.jpg" width="820" alt="One CC0 photo of a cat processed by thumbnail, crop, avatar, fit, watermark, adjust and palette">

<sub>One photo through <code>thumbnail --crop attention</code>, <code>crop --aspect 16:9</code>, <code>avatar</code>, <code>fit 1200x630 --mode blur</code>, <code>watermark</code>, <code>adjust --grayscale</code> and <code>palette</code>; sheet by <code>look.py</code>, rebuilt by <code>tools/build_demo.py</code>.<br>Photo: "Tabby cat with blue eyes" by AdinaVoicu, CC0, via Wikimedia Commons — see <a href="assets/CREDITS.md">assets/CREDITS.md</a>.</sub>

</div>

## Why

libvips is a fast, low-memory, streaming image library (its README lists sharp, imgproxy and Ruby
on Rails' Active Storage among the projects built on it), but it has sharp edges that cost an agent several failed attempts: sequential access
that breaks EXIF rotation, animated strips whose frames fall apart after a resize, images that can
only be saved once, a macOS dynamic-library path pyvips cannot find, JPEG savers that flatten
transparency onto black. This skill packages the right way to do common jobs as **tested tools**,
and everything else as **verified references** — every runnable (`python`, `bash`, `ruby`, `c`)
code block in `references/` is executed by the test suite against a real libvips; prose claims cite
the libvips docs or source, or a recorded measurement ([benchmarks/results](benchmarks/results)).

## Quick start

```sh
brew install vips          # Debian/Ubuntu: apt install libvips-tools   (Python 3.9+ too)
npx libvips-skill          # copies the skill into ~/.claude/skills/libvips-skill
npx libvips-skill doctor   # what your libvips supports
```

From a clone instead: `git clone https://github.com/nejdetkadir/libvips-skill && node libvips-skill/bin/install.js`.

Then talk to your agent:

> Make 400 px square WebP thumbnails of everything in ~/Desktop/shoot and show me a contact sheet.

```text
probe.py ~/Desktop/shoot/IMG_0412.HEIC                      # orientation, size, format
thumbnail.py ~/Desktop/shoot --size 400x400 --crop attention --format webp --out-dir ~/Desktop/shoot/thumbs --json
look.py ~/Desktop/shoot/thumbs -o ~/Desktop/shoot/thumbs/sheet.png   # the agent opens it and looks
```

## Tools

Every tool shares `--dry-run` (validate, write nothing), `--json` (one success/failure document),
`--overwrite` (otherwise existing files are refused; an output that is the same file as an input is
always refused — including case-insensitive aliases and hard links) and `--help` with examples; `-q` quality, where offered, is 1–100.
Each output is re-opened with libvips before success is reported.

**Inspect and verify**

| Tool | What it does |
|---|---|
| `probe.py` | Header-only facts: size, upright size after EXIF rotation, bands, format, colour space, pages/frames, delays, ICC/EXIF/XMP, progressive flag, decoded memory cost; `--stats` per-band statistics |
| `check.py` | Validate files against rules: max width/height/pixels (decompression bombs), max bytes, allowed formats, sRGB, alpha, animation, progressive, untrusted loaders, full corruption-detecting decode |
| `compare.py` | Mean/max difference, RMSE, PSNR, changed-pixel share and CIEDE2000 between two images; diff heatmap and side-by-side; `--fail-over` turns it into a gate |
| `look.py` | Labelled contact sheet or before/after pair, so an agent (or you) can look at results in one picture (a rerun on a folder skips its own earlier sheets) |
| `palette.py` | Dominant colours with shares, average colour, luminance and the text colour that reads best on top |

**Transform**

| Tool | What it does |
|---|---|
| `thumbnail.py` | Thumbnails via shrink-on-load: EXIF rotation, CMYK/ICC to sRGB, alpha-aware, smart crop, folders in parallel, animated input kept animated |
| `crop.py` | Exact box, smart crop to an aspect ratio (attention / entropy / centre …), or trim a flat border |
| `fit.py` | Exact canvas sizes with object-fit modes: cover, contain (padding, any colour or transparent), blurred backdrop, fill, inside; optional trim. With `--no-upscale`, cover keeps the W:H aspect but may be smaller than WxH |
| `adjust.py` | Brightness, contrast, saturation, hue, gamma, auto-levels, equalise, B&W, sepia, invert, sharpen, blur, median, pixelate, rotate, flip — in the order given; colour operations and filters leave the alpha channel untouched (rotate/flip move it with the pixels) |
| `watermark.py` | Text (Pango, any font) or logo watermark: placed by gravity or tiled and rotated, with opacity |
| `avatar.py` | Smart-cropped circle or rounded-corner image with an anti-aliased alpha mask |
| `metadata.py` | Show EXIF/XMP/ICC/IPTC; strip, keep selected blocks, remove GPS, reset orientation, set DPI, copyright, artist |

**Deliver**

| Tool | What it does |
|---|---|
| `convert.py` | Any format to web-ready upright sRGB: HEIC/PNG/TIFF/CMYK/16-bit in, JPEG/WebP/AVIF/JXL/PNG out; `--max`, `--target-kb` (searches the quality), lossless, animated, folders (a rerun on the same folder skips the tool's own earlier outputs) |
| `responsive.py` | Width × format variants for `srcset` (never upscaled), optional aspect crop, a ready `<picture>` snippet and a JSON manifest |
| `animate.py` | Frames to GIF/WebP, GIF↔WebP, retime, speed, reverse, loop count, resize, extract frames |
| `pdf.py` | PDF pages (page ranges, DPI, password) or SVG to images, with a megapixel guard; PDF pages default to a white background, SVG keeps its transparency unless `--background` is given |
| `pyramid.py` | DeepZoom, Zoomify, Google/Leaflet, IIIF 2/3 tile pyramids (folder or zip), or a pyramidal tiled TIFF |

## Built for agents

- **Machine-readable contract**: `python3 scripts/_contract.py --json` lists every tool with its
  JSON Schema (generated from the real argument parser), role, examples, output and error shapes,
  plus the local libvips' format support. `--tool NAME` for one tool, `doctor` for readiness.
- **One error shape**: `{"status":"failed","exit_code":1,"error":{"kind":"input|usage|missing_tool|vips|output|verification|refused|interrupted|internal","code":"…","message":"…","hint":"…"}}`.
  libvips' cryptic errors come with hints (e.g. "out of order read" → why and what to change).
- **MCP server** for clients without a shell (stdio JSON-RPC, Python standard library only; tools
  and input schemas come from the contract; optional-value flags are typed `["number","boolean"]`,
  `true` = bare flag; malformed requests get -32700/-32600/-32602):

```json
{
  "mcpServers": {
    "libvips": {
      "command": "python3",
      "args": ["/path/to/libvips-skill/mcp/server.py"],
      "env": { "LIBVIPS_SKILL_ROOTS": "/Users/me/Pictures", "LIBVIPS_SKILL_UNTRUSTED": "1" }
    }
  }
}
```

  Or without a clone: `"command": "npx", "args": ["-y", "libvips-skill", "mcp"]`.
- **References an agent can trust**: [recipes](references/recipes.md) (pyvips + CLI for ~20 task
  families), [gotchas](references/gotchas.md) (each reproduced), [formats](references/formats.md),
  [concepts](references/concepts.md), [security & performance](references/security-performance.md),
  [colour & HDR](references/color.md), [bindings](references/bindings.md) (Python, Ruby/Rails, C),
  [CLI](references/cli.md), and [every operation's exact arguments](references/operations-full.md)
  generated from libvips 8.19.

## Install

| Route | Command | Status |
|---|---|---|
| skills CLI ([skills.sh](https://skills.sh)) | `npx skills add nejdetkadir/libvips-skill -g -a claude-code` | tested 2026-12-08 on a fresh Ubuntu 26.04 container: finds 1 skill, copies the whole repo (~1.6 MB) to `~/.claude/skills/libvips-skill`; tools then ran after installing libvips + uv |
| Claude Code | `node bin/install.js` from a clone → `~/.claude/skills/libvips-skill` | tested (installer tests) |
| Cursor | `node bin/install.js --cursor` → `~/.cursor/skills/libvips-skill` (Cursor reads `~/.cursor/skills/` and `~/.agents/skills/`: [docs](https://cursor.com/docs/context/skills)) | installer tested; pickup by Cursor not tested |
| Codex | `node bin/install.js --codex` → `~/.agents/skills/libvips-skill` (Codex reads `$HOME/.agents/skills`: [docs](https://developers.openai.com/codex/skills)) | installer tested; pickup by Codex not tested |
| All three / project / custom | `--all` · `--project` (`./.claude/skills`) · `--dir PATH` · `--uninstall` · `--dry-run` | tested |
| Symlink a dev checkout | `ln -s "$PWD/libvips-skill" ~/.claude/skills/libvips-skill` | used by the maintainer |
| Claude Code plugin | `claude plugin marketplace add nejdetkadir/libvips-skill` then `claude plugin install libvips-skill@libvips-skill` | tested 2026-12-08: installs from GitHub (isolated `CLAUDE_CONFIG_DIR`), `claude plugin details` lists 1 skill, ~163 tokens always-on |
| Gemini CLI | `gemini extensions install https://github.com/nejdetkadir/libvips-skill` (extensions expose `skills/<name>/SKILL.md`: [docs](https://github.com/google-gemini/gemini-cli/blob/main/docs/extensions/reference.md)) | not tested |
| MCP | `python3 mcp/server.py` (see above) | tested (MCP tests) |
| npm | `npx libvips-skill [--cursor\|--codex\|…]`, `npx libvips-skill doctor`, `npx -y libvips-skill mcp` | tested 2026-12-08 against the published package in a clean HOME and npm cache (install, `doctor`, MCP `initialize` + 17 tools) |

The installer copies the runtime (`SKILL.md`, `scripts/`, `references/`, `mcp/`, `package.json`,
`LICENSE`, `README.md`), installs atomically, and refuses to replace a symlink (your dev checkout)
or an existing directory that is not a libvips-skill install unless you pass `--force`.

## Requirements

- **libvips** (the system library). macOS: `brew install vips`. Debian/Ubuntu: `apt install
  libvips-tools` (CLI; pulls in the library — `libvips42t64` on Ubuntu 24.04+/Debian 13, `libvips42`
  on Debian 12), plus `libheif-plugin-aomenc` to write AVIF. Alpine: `apk add vips-tools`. Windows: binaries from
  https://github.com/libvips/build-win64-mxe/releases. Optional formats depend on how your libvips
  was built — `doctor` tells you (HEIC/AVIF need libheif, PDF needs poppler, SVG needs librsvg,
  JXL needs libjxl, text needs Pango).
- **Python 3.9+** with **pyvips**. Easiest: install [uv](https://docs.astral.sh/uv/)
  (`curl -LsSf https://astral.sh/uv/install.sh | sh`) — when pyvips is missing the tools re-run
  themselves with `uv run --with pyvips`. Or a venv: `python3 -m venv ~/.venvs/libvips &&
  ~/.venvs/libvips/bin/pip install pyvips` (Debian/Ubuntu need `python3-venv`), then run the tools
  with that Python. Plain `pip install pyvips` is refused by Ubuntu/Debian and Homebrew Pythons
  (PEP 668). Verified from scratch on a fresh Ubuntu 26.04 container on 2026-12-08. No libvips at
  all? The `pyvips[binary]` wheel bundles one.
- **Node 18+** only for the installer (`bin/install.js`).

Tested: libvips **8.15.1** (Ubuntu 24.04) and **8.18.0** (Ubuntu 26.04) in CI on every push;
**8.19.0** (macOS, Homebrew) on the maintainer's machine; and the weekly/manual macOS CI workflow,
whose Homebrew installed **8.18.7** on GitHub's `macos-latest` runner (first run 2026-12-08, green,
including the macOS-only `--fontfile` regression test); pyvips 3.2.0. Version differences that matter are handled by the tools and listed
in [gotchas](references/gotchas.md#version-differences). On Debian/Ubuntu install
`libheif-plugin-aomenc` to *write* AVIF (reading works without it).

## Security

Tools read only the paths you give and write only the paths they report; they never run a shell
and open no network connections (the optional `uv` bootstrap downloads pyvips once).
For untrusted uploads set `LIBVIPS_SKILL_UNTRUSTED=1` (blocks PDF, SVG, JXL, ImageMagick, RAW, …)
and `LIBVIPS_SKILL_ROOTS`, and gate files with `check.py`. Details: [SECURITY.md](SECURITY.md).
Privacy: nothing is collected ([PRIVACY.md](PRIVACY.md)).

## Development

```sh
python3 tests/run_tests.py           # full suite: tools on generated images + every runnable doc block
python3 tools/bench.py               # re-measure the numbers quoted in the docs
python3 tests/test_contract.py       # fast consistency checks
bash tests/release_check.sh          # npm pack → install into a temp HOME → smoke test
```

Test images are generated at run time. The only committed images are the README assets; their
sources and licenses are in [assets/CREDITS.md](assets/CREDITS.md).
CI runs the suite on Ubuntu 24.04 and 26.04 for every push; macOS runs weekly or on demand. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md).

## License

MIT for this project ([LICENSE](LICENSE)). The skill calls the libvips library installed on your
machine; libvips is licensed under the GNU **LGPL** (its LICENSE file is LGPL 2.1; source headers
say "version 2 of the License, or (at your option) any later version") and its optional format
libraries carry their own licenses. pyvips and ruby-vips are MIT-licensed (their LICENSE files). Not affiliated with the libvips project.
