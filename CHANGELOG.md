# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Pin a tag rather than `main`.

## Unreleased

(nothing yet)

## 0.1.3 - 2026-12-22

### Added
- MCP registry listing: `server.json` (`io.github.nejdetkadir/libvips-skill`, started as
  `npx libvips-skill mcp`), `mcpName` in `package.json`, and a release job that publishes the
  entry after npm. `glama.json` names the maintainer for the Glama directory.

## 0.1.2 - 2026-12-08

### Fixed

- The "libvips/pyvips missing" hint (exit 127) now gives install steps that work on a fresh
  machine: `libvips-tools` on Debian/Ubuntu (the old hint named `libvips42`, which no longer
  exists on Ubuntu 24.04+), and uv or a virtualenv for pyvips instead of a plain
  `pip install pyvips`, which Ubuntu/Debian and Homebrew Pythons refuse (PEP 668). Found by
  installing with `npx skills add nejdetkadir/libvips-skill` on a clean Ubuntu 26.04.
- README requirements and `references/bindings.md` / `references/gotchas.md` describe the same
  install path.

## 0.1.1 - 2026-12-08

### Changed

- First release published from GitHub Actions through npm trusted publishing (OIDC, no stored
  token), with npm provenance attesting the source repository and commit. The package contents
  are the same as 0.1.0, which was a one-time manual bootstrap publish (npm requires a package to
  exist before a trusted publisher can be configured).
- The release workflow skips publishing when the tagged version is already on npm.

## 0.1.0 - 2026-12-08

First release.

### Added

- 17 tools: `probe`, `thumbnail`, `convert`, `crop`, `fit`, `adjust`, `watermark`, `avatar`,
  `responsive`, `animate`, `pdf`, `pyramid`, `compare`, `palette`, `metadata`, `look`, `check`.
- Shared agent flags on every tool: `--dry-run` (writes nothing), `--json` (one success/failure
  shape), `--overwrite`, `--quiet`; outputs are re-opened before success is reported.
- Output safety: an output that is the same file as an input is always refused (also through
  case-insensitive aliases and hardlinks); existing files need `--overwrite`; filenames containing
  `[` are taken literally unless they end in `.ext[options]`; `LIBVIPS_SKILL_ROOTS` sandbox;
  `LIBVIPS_SKILL_UNTRUSTED` blocks libvips loaders marked untrusted.
- Machine-readable contract and `doctor`: `python3 scripts/_contract.py --json` /
  `npx libvips-skill doctor`; `can_encode` probes AVIF/HEIC/JXL writing for real.
- Stdio MCP server derived from the contract (`npx -y libvips-skill mcp`), JSON-RPC errors for
  malformed requests.
- Installer: `npx libvips-skill` (Claude Code; `--cursor`, `--codex`, `--all`, `--project`,
  `--dir`), atomic, refuses to replace symlinks or foreign directories without `--force`.
- Claude Code plugin manifest, Gemini CLI extension manifest.
- Works on libvips 8.15.1, 8.18.0, 8.18.7 and 8.19.0: argument names and missing operations are
  detected through libvips introspection.
- References: recipes, gotchas, formats, concepts, security and performance, colour/HDR, bindings
  (Python, Ruby/Rails, C), CLI, and a generated reference of every operation's arguments. Every
  runnable code block is executed by the tests; version-specific blocks are marked with
  `# requires:`; performance and size numbers come from `tools/bench.py`
  (`benchmarks/results/2026-12-08-darwin-arm64.json`).
- README demo built from a CC0 photo, wordmark in Fraunces (SIL OFL 1.1); sources and licenses in
  `assets/CREDITS.md`.
- Release workflow: tag `vX.Y.Z` → tests → npm trusted publishing (OIDC).

### Verified

- 295 tests, green on libvips 8.15.1 (Ubuntu 24.04), 8.18.0 (Ubuntu 26.04) and 8.18.7 (macOS CI),
  and on 8.19.0 (macOS, maintainer's machine).
- Trigger eval: 44/44 (`evals/trigger/results-2026-12-07.json`, one run).
