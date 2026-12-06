# Contributing

Thanks for helping. This file is short on purpose; the tests enforce most of it.

## Scope

- Local image processing with libvips. No cloud services, no API keys, no AI models.
- Tools never modify inputs and never write outside the paths they report.
- Dependencies: Python 3.9+ standard library plus `pyvips`. Nothing else at runtime. The
  installer is Node 18+ with no dependencies.

## Making a change

1. Reproduce first: a failing test (or a command and a generated sample) that shows the problem.
2. A fix without a regression test is not done. A behaviour change updates the tool's docstring
   examples, SKILL.md (if routing or flags change), the README tool table and CHANGELOG.md.
3. Facts in `references/` must be verified: either cite the libvips docs page, or put the code in
   a ` ```python ` / ` ```bash ` / ` ```ruby ` / ` ```c ` block so `tests/test_docs.py` runs it
   (add `# requires: libvips>=8.19`, `op:NAME`, `arg:OP.ARG` or `encode:EXT` for version- or
   build-specific blocks). Numbers (speed, memory, file sizes) come from `tools/bench.py` and are
   cited to the results file in `benchmarks/results/`.
   Use ` ```py ` / ` ```sh ` only for illustrations that cannot run.
4. New tool = `scripts/<name>.py` with a docstring (first line + `Examples:`), `META`,
   `build_parser()`, `main()` and `C.run(main)`; it appears in the contract, MCP and docs
   automatically, and `tests/test_contract.py` tells you what is missing.
5. Keep SKILL.md under 16,000 bytes (tested).

## Commands

```sh
python3 tests/run_tests.py            # whole suite (bootstraps pyvips via uv if needed)
python3 tests/run_tests.py -k Thumbnail
python3 tests/test_contract.py        # fast consistency checks, no image work
python3 scripts/_contract.py doctor   # what this machine's libvips supports
python3 tools/gen-operations-reference.py   # after upgrading libvips
python3 tools/build_plugin_skill.py   # after editing SKILL.md
bash tests/release_check.sh           # pack, install into a temp HOME, smoke-test
```

## Pull requests

Focused, with a **why**. Include a test plan with evidence (commands and their output), not
assertions. Add an entry under `## Unreleased` in CHANGELOG.md.
