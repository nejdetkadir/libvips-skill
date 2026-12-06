# Privacy

libvips-skill collects nothing.

- Images never leave your machine: every tool runs libvips locally.
- No telemetry, no analytics, no usage logs, no network requests from the tools or the MCP server.
- The only network use is optional: when pyvips is not installed and `uv` is, tools run
  `uv run --with pyvips`, which downloads pyvips from PyPI once into uv's cache. Installing
  through npm/npx (after the first npm release) downloads the package from the npm registry.
- Environment variables read: `LIBVIPS_SKILL_ROOTS`, `LIBVIPS_SKILL_UNTRUSTED`,
  `LIBVIPS_SKILL_DEBUG`, `LIBVIPS_SKILL_MCP_TIMEOUT`, and libvips' own `VIPS_*` variables.
- Metadata: tools strip EXIF (which can contain GPS location) from thumbnails by default;
  `metadata.py --remove-gps` removes location while keeping the rest.
