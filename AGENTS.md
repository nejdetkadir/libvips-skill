# Notes for agents changing this repository

Runtime use of the skill is documented in `SKILL.md`; this file is for maintaining the repo.

- The tools are the source of truth. `scripts/_contract.py` builds the contract from each tool's
  `build_parser()` and `META`; the MCP server, README table checks and plugin copy derive from it.
  Never hand-maintain a second list of flags.
- Shared behaviour (flags, output policy, error shape, pyvips bootstrap) lives in
  `scripts/_common/__init__.py`. Tools must not import pyvips at module level (`C.vips()` inside
  functions) so the contract can be built without libvips.
- Every claim in `references/` is either cited from the libvips docs/source, executed by
  `tests/test_docs.py`, or a measurement recorded by `tools/bench.py` in `benchmarks/results/`.
  Version-specific facts say which versions were observed. If you cannot verify something, leave
  it out.
- After editing SKILL.md run `python3 tools/build_plugin_skill.py`; after a libvips upgrade run
  `python3 tools/gen-operations-reference.py`.
- Run `python3 tests/run_tests.py` before finishing; CI runs the same suite on Ubuntu and macOS.
- Never publish (npm, GitHub releases) by hand: push a `vX.Y.Z` tag matching `package.json` and
  `.github/workflows/release.yml` tests, publishes with npm trusted publishing (OIDC, no token)
  and creates the GitHub release from that version's `CHANGELOG.md` section via
  `tools/release-notes.sh` (write the section before tagging;
  `test_release_notes_come_from_the_changelog` checks it). For a missing GitHub release or stale
  notes on an existing tag, run the workflow manually with input `tag` (never touches npm).
  The only manual publish was the one-time bootstrap of 0.1.0 (npm requires the package to exist
  before a trusted publisher can be added).
