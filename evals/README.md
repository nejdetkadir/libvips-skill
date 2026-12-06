# Evals

## Trigger eval (`trigger/`)

Measures whether the `description` in SKILL.md makes an agent load this skill for image work and
*not* for nearby work (video, image generation, design, OCR, charts).

- `prompts.json`: `{"id", "lang", "prompt", "should_trigger"}` — 28 should-trigger prompts in five
  languages and 16 near-misses.
- `judge.py prompt` prints the catalogue (this description + 5 decoy skills) and the requests for an
  independent model with no tools; `judge.py grade answers.json` scores the reply.
- `results-<date>.json` records each run: skill version, judge, description length, correct/total.

| Date | Version | Judge | Result |
|---|---|---|---|
| 2026-12-07 | 0.1.0 | Claude Sonnet, no tools, one batch | 44/44 |

The 2026-12-07 result applies to the description as it was then (624 characters; SHA-256 prefix
`923f7bcb8b12` of the description text — unchanged as of 2026-12-08). It is a single run: judge
variance is not measured. Re-run it whenever the description changes:

```sh
python3 -c "import sys,hashlib; sys.path.insert(0,'scripts'); import _contract; print(hashlib.sha256(_contract.skill_frontmatter()['description'].encode()).hexdigest()[:12])"
```
