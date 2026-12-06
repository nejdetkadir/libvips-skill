# Security policy

## Reporting a vulnerability

Please report security problems privately through GitHub:
**Security → Report a vulnerability** (private advisory) on this repository. Include the tool
and version (`python3 scripts/_contract.py doctor --json`), the exact command, and a sample file
if one is needed to reproduce (or how to generate it). Do not open a public issue for a
vulnerability. If private reporting is not available on the repository yet, open an issue that
only asks for a private contact channel — without any details of the problem.

Only the latest release is supported.

Vulnerabilities in libvips itself or its format libraries (libjpeg, libpng, libwebp, libheif,
poppler, librsvg, …) belong upstream: https://github.com/libvips/libvips/security.

## What you install and what it touches

- **Files installed**: `SKILL.md`, `scripts/`, `references/`, `mcp/`, `package.json`, `LICENSE`,
  `README.md` into the chosen skills folder (default `~/.claude/skills/libvips-skill`). Nothing
  else on the system is changed. The installer never replaces a symlinked target, or a non-empty
  directory that is not a libvips-skill install, without `--force`.
- **What the tools read**: only the input paths you pass, and their directories when you pass a
  directory.
- **What the tools write**: only the output paths they report. They refuse to write over an
  input (always) and over an existing file (unless `--overwrite`). `--dry-run` writes nothing.
- **Network**: none. The tools, the installer and the MCP server import no networking modules
  (no `socket`, `urllib`, `http.client`, `requests`, no Node `http`/`net`; checked by grep). The only network access is
  the optional `uv run --with pyvips` bootstrap, which downloads pyvips from PyPI when it is not
  installed (skip it by installing pyvips yourself).
- **No shell**: tools and the MCP server run commands as argument lists, never through a shell.

## Hardening for untrusted images

- `LIBVIPS_SKILL_UNTRUSTED=1` blocks every libvips loader marked *untrusted* (in 8.19: pdf, svg,
  jxl, ImageMagick, RAW, OpenSlide, FITS, …; full list in references/gotchas.md#untrusted-loaders),
  leaving JPEG, PNG, WebP, GIF, TIFF, HEIF/AVIF (plus uhdr and matrix). The tests check PDF.
- `LIBVIPS_SKILL_ROOTS=/data/in:/data/out` refuses any input or output outside those directories
  (recommended for the MCP server).
- `check.py --untrusted --decode --max-pixels … --max-bytes … --formats …` validates a file
  before anything else touches it.
- Run untrusted work in a container without network and with memory limits
  (e.g. `docker run --network none --memory 2g …`).

See references/security-performance.md for the reasoning and the libvips settings involved.
