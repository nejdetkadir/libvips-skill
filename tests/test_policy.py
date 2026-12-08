"""Promises every tool makes, checked on every tool (README "Tools" / SKILL.md "Quick start").

- --dry-run writes nothing anywhere (not even next to the inputs)
- an existing output is refused without --overwrite (kind "refused")
- an output equal to an input is refused even with --overwrite, also when the names differ only
  in case on a case-insensitive filesystem, or are hardlinks
- a missing input gives the JSON failure shape (status failed, kind input, exit 1)
- --quiet leaves stderr empty on success
- every file a tool creates is one it reports (or lies inside a directory it reports)
plus the shared runtime: LIBVIPS_SKILL_ROOTS for inputs and outputs separately, exit 127 when
pyvips is missing, kind "output" when a written file does not decode, two outputs of one run
to the same file, and filenames containing '[' (libvips options vs literal names).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _fixtures import ImageTestCase, ROOT, SCRIPTS, run_json, tool

sys.path.insert(0, str(SCRIPTS))
import _contract  # noqa: E402

# Per tool: argv with {in}/{in2}/{pdf}/{anim} inputs and {out} (a file) or {outdir}/{base}.
# "writes": False = analysis tool without an output file in this argv.
TOOLS = {
    "adjust":     {"argv": ["{in}", "--grayscale", "-o", "{out}.jpg"], "o": True},
    "animate":    {"argv": ["{anim}", "-o", "{out}.webp"], "o": True, "input": "anim"},
    "avatar":     {"argv": ["{in}", "--size", "64", "-o", "{out}.png"], "o": True},
    "check":      {"argv": ["{in}", "--max-pixels", "10M"], "writes": False},
    "compare":    {"argv": ["{in}", "{in2}", "--diff", "{out}.png"]},
    "convert":    {"argv": ["{in}", "-o", "{out}.webp"], "o": True},
    "crop":       {"argv": ["{in}", "--box", "10,10,50,40", "-o", "{out}.jpg"], "o": True},
    "fit":        {"argv": ["{in}", "120x120", "--mode", "contain", "-o", "{out}.jpg"], "o": True},
    "look":       {"argv": ["{in}", "{in2}", "-o", "{out}.png", "--size", "80"], "o": True},
    "metadata":   {"argv": ["{in}", "--strip", "-o", "{out}.jpg"], "o": True},
    "palette":    {"argv": ["{in}", "--swatch", "{out}.png"]},
    "pdf":        {"argv": ["{pdf}", "--pages", "1", "--dpi", "30", "-o", "{out}.png"], "o": True, "input": "pdf"},
    "probe":      {"argv": ["{in}"], "writes": False},
    "pyramid":    {"argv": ["{in}", "{base}"]},
    "responsive": {"argv": ["{in}", "--out-dir", "{outdir}", "--widths", "100", "--formats", "jpg"]},
    "thumbnail":  {"argv": ["{in}", "-s", "50", "-o", "{out}.jpg"], "o": True},
    "watermark":  {"argv": ["{in}", "--text", "X", "-o", "{out}.jpg"], "o": True},
}


def tree(d: Path) -> set:
    return {str(p.relative_to(d)) for p in d.rglob("*")}


class PolicyTable(unittest.TestCase):
    def test_table_covers_every_tool(self):
        self.assertEqual(sorted(TOOLS), _contract.public_tools(),
                         "add the new tool to tests/test_policy.py TOOLS")


class SharedPolicyAllTools(ImageTestCase):
    def setUp(self):
        super().setUp()
        self.work = self._tmp / "work"
        self.work.mkdir()
        self.inputs = {"in": self.work / "in.jpg", "in2": self.work / "in2.jpg",
                       "pdf": self.work / "doc.pdf", "anim": self.work / "anim.gif"}
        shutil.copy(self.photo, self.inputs["in"])
        shutil.copy(self.photo2, self.inputs["in2"])
        shutil.copy(self.pdf, self.inputs["pdf"])
        shutil.copy(self.anim, self.inputs["anim"])

    def argv(self, name, out="result"):
        mapping = {k: str(v) for k, v in self.inputs.items()}
        mapping.update(out=str(self.work / out), outdir=str(self.work / f"{out}_dir"),
                       base=str(self.work / out))
        return [a.format(**mapping) for a in TOOLS[name]["argv"]]

    def reported(self, doc):
        return [Path(o["path"]).resolve() for o in doc.get("outputs", [])]

    def test_dry_run_writes_nothing(self):
        for name in TOOLS:
            with self.subTest(tool=name):
                before = tree(self._tmp)
                doc = run_json(f"{name}.py", *self.argv(name, f"dry_{name}"), "--dry-run")
                self.assertEqual(doc["_exit"], 0, doc)
                self.assertEqual(tree(self._tmp), before, f"{name} --dry-run created files")

    def test_created_files_are_reported(self):
        for name, spec in TOOLS.items():
            if spec.get("writes") is False:
                continue
            with self.subTest(tool=name):
                before = tree(self.work)
                doc = run_json(f"{name}.py", *self.argv(name, f"fs_{name}"))
                new = {(self.work / p).resolve() for p in tree(self.work) - before}
                outs = self.reported(doc)
                # allowed: reported outputs, anything inside a reported directory, and the
                # directories that hold a reported output
                stray = [p for p in new if not any(p == o or o in p.parents or p in o.parents for o in outs)]
                self.assertEqual(stray, [], f"{name} created unreported files")

    def test_existing_output_refused_without_overwrite(self):
        for name, spec in TOOLS.items():
            if spec.get("writes") is False:
                continue
            with self.subTest(tool=name):
                argv = self.argv(name, f"twice_{name}")
                run_json(f"{name}.py", *argv)
                doc = run_json(f"{name}.py", *argv, check=False)
                self.assertFailed(doc, "refused")
                self.assertIn("--overwrite", doc["error"].get("hint", ""))

    def test_output_equal_to_input_refused_even_with_overwrite(self):
        for name, spec in TOOLS.items():
            if not spec.get("o"):
                continue
            with self.subTest(tool=name):
                argv = self.argv(name, "x")
                src = Path(argv[0])
                i = argv.index("-o")
                victim = self.work / f"victim{src.suffix}"
                shutil.copy(src, victim)
                argv[0] = str(victim)
                argv[i + 1] = str(victim)
                before = victim.read_bytes()
                doc = run_json(f"{name}.py", *argv, "--overwrite", check=False)
                self.assertFailed(doc, "refused")
                self.assertEqual(victim.read_bytes(), before, f"{name} modified its input")

    def test_missing_input_failure_shape(self):
        for name in TOOLS:
            with self.subTest(tool=name):
                argv = self.argv(name, f"miss_{name}")
                argv[0] = str(self.work / "does-not-exist.jpg")
                doc = run_json(f"{name}.py", *argv, check=False)
                self.assertFailed(doc, "input")
                self.assertEqual(doc["_exit"], 1)
                self.assertEqual(doc["error"]["code"], "INPUT_INVALID")
                self.assertEqual(doc["tool"], name)

    def test_quiet_leaves_stderr_empty(self):
        for name in TOOLS:
            with self.subTest(tool=name):
                p = tool(f"{name}.py", *self.argv(name, f"quiet_{name}"), "--quiet")
                self.assertEqual(p.stderr.strip(), "", f"{name} --quiet wrote to stderr")


class SharedRuntime(ImageTestCase):
    def test_roots_input_inside_output_outside(self):
        inside = self._tmp / "in"
        inside.mkdir()
        src = inside / "a.jpg"
        shutil.copy(self.photo, src)
        doc = run_json("thumbnail.py", src, "-o", self._tmp / "out" / "t.jpg", check=False,
                       env={"LIBVIPS_SKILL_ROOTS": str(inside)})
        self.assertFailed(doc, "refused")
        self.assertIn("output is outside", doc["error"]["message"])

    def test_roots_input_outside_output_inside(self):
        inside = self._tmp / "in"
        inside.mkdir()
        doc = run_json("thumbnail.py", self.photo, "-o", inside / "t.jpg", check=False,
                       env={"LIBVIPS_SKILL_ROOTS": str(inside)})
        self.assertFailed(doc, "refused")
        self.assertIn("input is outside", doc["error"]["message"])

    def test_roots_both_inside_works(self):
        inside = self._tmp / "in"
        inside.mkdir()
        src = inside / "a.jpg"
        shutil.copy(self.photo, src)
        doc = run_json("thumbnail.py", src, "-o", inside / "t.jpg", env={"LIBVIPS_SKILL_ROOTS": str(inside)})
        self.assertEqual(doc["status"], "completed")

    def test_missing_pyvips_is_exit_127(self):
        fake = self._tmp / "fake"
        fake.mkdir()
        (fake / "pyvips.py").write_text("raise ImportError('simulated: pyvips not installed')\n")
        env = dict(os.environ, PYTHONPATH=str(fake), _LIBVIPS_SKILL_UV="1")   # no uv re-run
        p = subprocess.run([sys.executable, str(SCRIPTS / "thumbnail.py"), self.photo, "-o",
                            str(self._tmp / "t.jpg"), "--json"], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 127, p.stderr)
        doc = json.loads(p.stdout)
        self.assertEqual((doc["error"]["kind"], doc["error"]["code"]), ("missing_tool", "DEPENDENCY_MISSING"))
        hint = doc["error"]["hint"]
        # advice verified on a fresh Ubuntu 26.04 container: uv works out of the box, a venv needs
        # python3-venv, plain pip is refused (PEP 668), the library package is pulled in by
        # libvips-tools (libvips42t64 on Ubuntu 24.04+, so never suggest "libvips42" alone)
        self.assertIn("astral.sh/uv/install.sh", hint)
        self.assertIn("python3-venv", hint)
        self.assertIn("apt install libvips-tools", hint)
        self.assertNotRegex(hint, r"apt install libvips42(?!t64)")

    def test_output_that_does_not_decode_is_kind_output(self):
        bad = self._tmp / "bad.png"
        bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"garbage" * 20)
        code = ("import sys; sys.path.insert(0, %r); import _common as C\n"
                "C.STATE.json = True; C.STATE.tool = 'x'; C.STATE.outputs = [%r]\n"
                "C.run(C.emit)\n") % (str(SCRIPTS), str(bad))
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1, p.stderr)
        doc = json.loads(p.stdout)
        self.assertEqual(doc["error"]["kind"], "output")

    def test_two_outputs_to_the_same_file_refused(self):
        a = self._tmp / "a.jpg"
        shutil.copy(self.photo, a)
        doc = run_json("thumbnail.py", a, a, "--out-dir", self._tmp / "o", check=False)
        self.assertFailed(doc, "refused")


class PathEdgeCases(ImageTestCase):
    def test_case_insensitive_alias_of_input_is_refused(self):
        src = self._tmp / "Case.jpg"
        shutil.copy(self.photo, src)
        alias = self._tmp / "CASE.jpg"
        if not alias.exists():
            self.skipTest("filesystem is case-sensitive")
        before = src.read_bytes()
        doc = run_json("thumbnail.py", src, "-s", "50", "-o", alias, "--overwrite", check=False)
        self.assertFailed(doc, "refused")
        self.assertEqual(src.read_bytes(), before, "input was overwritten through a case alias")

    def test_hardlink_of_input_is_refused(self):
        src = self._tmp / "orig.jpg"
        shutil.copy(self.photo, src)
        link = self._tmp / "link.jpg"
        os.link(src, link)
        before = src.read_bytes()
        doc = run_json("thumbnail.py", src, "-s", "50", "-o", link, "--overwrite", check=False)
        self.assertFailed(doc, "refused")
        self.assertEqual(src.read_bytes(), before)

    def test_brackets_in_input_and_output_names(self):
        src = self._tmp / "img [1].jpg"
        shutil.copy(self.photo, src)
        out = self._tmp / "thumb [1].jpg"
        doc = run_json("thumbnail.py", src, "-s", "50", "-o", out)
        self.assertEqual(Path(doc["outputs"][0]["path"]), out)
        self.assertEqual(self.load(str(out)).width, 50)
        self.assertEqual(self.load(str(src)).width, 600, "input changed")

    def test_bracket_input_as_its_own_output_refused(self):
        src = self._tmp / "img [1].jpg"
        shutil.copy(self.photo, src)
        before = src.read_bytes()
        doc = run_json("thumbnail.py", src, "-s", "30", "-o", src, check=False)
        self.assertFailed(doc, "refused")
        self.assertEqual(src.read_bytes(), before)

    def test_existing_bracket_file_not_destroyed_without_overwrite(self):
        precious = self._tmp / "scan [2].jpg"
        precious.write_text("precious")
        doc = run_json("thumbnail.py", self.photo, "-s", "30", "-o", precious, check=False)
        self.assertFailed(doc, "refused")
        self.assertEqual(precious.read_text(), "precious")

    def test_trailing_options_still_work(self):
        out = self._tmp / "q.jpg"
        lo = run_json("convert.py", self.photo, "-o", f"{out}[Q=20]")
        self.assertEqual(Path(lo["outputs"][0]["path"]), out)
        small = out.stat().st_size
        hi = self._tmp / "hi.jpg"
        run_json("convert.py", self.photo, "-o", f"{hi}[Q=95]")
        self.assertLess(small, hi.stat().st_size)


if __name__ == "__main__":
    unittest.main()
