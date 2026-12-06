"""The contract, the tools, the docs and the manifests must agree. Fast: no image processing.

Run alone: python3 tests/test_contract.py
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _contract  # noqa: E402

TOOLS = _contract.public_tools()


def contract():
    return _contract.static_contract()


class ContractTests(unittest.TestCase):
    def test_every_tool_builds_a_spec(self):
        c = contract()
        self.assertEqual([t["name"] for t in c["tools"]], TOOLS)
        for t in c["tools"]:
            self.assertTrue(t["description"], t["name"])
            self.assertIn(t["role"], ("analysis", "transform", "delivery", "verification"), t["name"])
            self.assertTrue(t["examples"], f"{t['name']}: docstring needs 'python3 scripts/{t['name']}.py ...' examples")
            props = t["input_schema"]["properties"]
            for flag in ("dry_run", "json", "overwrite", "quiet"):
                self.assertIn(flag, props, f"{t['name']} lacks shared flag --{flag.replace('_', '-')}")

    def test_examples_use_real_flags(self):
        for t in contract()["tools"]:
            known = {p.get("cli") for p in t["input_schema"]["properties"].values()} | {"-o", "-s", "-q", "-r", "-j"}
            for ex in t["examples"]:
                for flag in re.findall(r"\s(--?[a-zA-Z][\w-]*)", ex):
                    self.assertIn(flag, known | {f for p in t["input_schema"]["properties"].values()
                                                 for f in [p.get("cli")]}, f"{t['name']}: example uses unknown {flag}: {ex}")

    def test_help_exits_zero_for_every_tool(self):
        for name in TOOLS:
            p = subprocess.run([sys.executable, str(ROOT / "scripts" / f"{name}.py"), "--help"],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, f"{name} --help: {p.stderr}")
            self.assertIn("agent options", p.stdout, name)

    def test_tools_do_not_import_pyvips_at_module_level(self):
        for name in TOOLS:
            src = (ROOT / "scripts" / f"{name}.py").read_text()
            self.assertNotRegex(src, r"(?m)^import pyvips|^from pyvips", f"{name}: import pyvips lazily via C.vips()")

    def test_skill_md_frontmatter_and_budget(self):
        text = (ROOT / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\nname: libvips-skill\ndescription: '"), "frontmatter shape")
        fm = _contract.skill_frontmatter()
        self.assertLessEqual(len(fm["description"]), 1024, "description over 1024 chars")
        self.assertLess(len(text.encode()), 16000, "SKILL.md must stay under 16,000 bytes")
        for name in TOOLS:
            self.assertIn(f"{name}.py", text, f"SKILL.md never mentions {name}.py")

    def test_skill_md_links_resolve(self):
        text = (ROOT / "SKILL.md").read_text()
        for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
            if link.startswith("http"):
                continue
            self.assertTrue((ROOT / link).exists(), f"SKILL.md links to missing {link}")

    def test_readme_tool_table_matches_tools(self):
        readme = (ROOT / "README.md").read_text()
        listed = set(re.findall(r"\|\s*`([a-z_]+)\.py`\s*\|", readme))
        self.assertEqual(listed, set(TOOLS), "README tool table out of sync with scripts/")

    def test_versions_agree(self):
        v = json.loads((ROOT / "package.json").read_text())["version"]
        for path in (".claude-plugin/plugin.json", "gemini-extension.json"):
            p = ROOT / path
            if p.exists():
                self.assertEqual(json.loads(p.read_text())["version"], v, path)
        self.assertIn(f"## {v}", (ROOT / "CHANGELOG.md").read_text())

    def test_package_files_cover_runtime(self):
        files = json.loads((ROOT / "package.json").read_text())["files"]
        for need in ("scripts/", "references/", "SKILL.md", "LICENSE"):
            self.assertIn(need, files)

    def test_every_asset_has_a_credit(self):
        credits = (ROOT / "assets" / "CREDITS.md").read_text()
        for f in (ROOT / "assets").iterdir():
            if f.name != "CREDITS.md":
                self.assertIn(f.name, credits, f"assets/{f.name} has no entry in assets/CREDITS.md")
        section = credits.split("## demo-source.jpg", 1)[1].split("\n## ", 1)[0]
        self.assertIn("CC0", section)
        self.assertIn("commons.wikimedia.org", section)

    def test_demo_source_matches_recorded_sha256(self):
        import hashlib
        credits = (ROOT / "assets" / "CREDITS.md").read_text()
        digest = hashlib.sha256((ROOT / "assets" / "demo-source.jpg").read_bytes()).hexdigest()
        self.assertIn(digest, credits, "assets/demo-source.jpg changed: re-check its license and update CREDITS.md")

    def test_benchmark_numbers_quoted_in_docs_exist_in_results(self):
        """Docs cite benchmarks/results/*.json; every cited file must exist."""
        cited = set()
        for f in [ROOT / "SKILL.md", ROOT / "README.md", *(ROOT / "references").glob("*.md"), *(ROOT / "scripts").glob("*.py")]:
            cited |= set(re.findall(r"benchmarks/results/[\w.-]+\.json", f.read_text()))
        self.assertTrue(cited, "no doc cites a benchmark results file")
        for c in cited:
            self.assertTrue((ROOT / c).exists(), f"cited but missing: {c}")

    def test_plugin_skill_copy_is_fresh(self):
        gen = ROOT / "tools" / "build_plugin_skill.py"
        if gen.exists():
            p = subprocess.run([sys.executable, str(gen), "--check"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
