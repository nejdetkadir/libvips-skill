"""Every ```python, ```bash, ```ruby and ```c block in references/*.md and SKILL.md is executed here.

```py / ```sh / ```text blocks are illustrations and are skipped. Python blocks run in a
fresh namespace (one per block) inside a temp dir holding the standard sample files.
Bash blocks need the vips CLI tools (vips, vipsheader, vipsthumbnail).
"""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from _fixtures import ImageTestCase, ROOT

DOCS = sorted((ROOT / "references").glob("*.md")) + [ROOT / "SKILL.md"]
BLOCK = re.compile(r"^```(python|bash|ruby|c)\n(.*?)^```", re.S | re.M)


def _version():
    import pyvips
    return (pyvips.version(0), pyvips.version(1), pyvips.version(2))


def unmet(code: str):
    """Requirements declared in a block with a line '# requires: op:sdf, encode:avif, libvips>=8.19,
    arg:thumbnail.output_profile'. Returns the first unmet one (blocks that need a newer or fuller
    libvips are skipped, and the skip is reported), or None."""
    import pyvips
    for line in code.splitlines():
        line = line.strip()
        if not line.startswith("# requires:"):
            continue
        for req in (r.strip() for r in line.split(":", 1)[1].split(",")):
            if req.startswith("op:") and pyvips.type_find("VipsOperation", req[3:]) == 0:
                return req
            if req.startswith("arg:"):
                op, arg = req[4:].split(".")
                intro = pyvips.Introspect.get(op)
                if arg not in set(intro.optional_input) | set(intro.required_input):
                    return req
            if req.startswith("encode:"):
                try:
                    img = (pyvips.Image.black(8, 8, bands=3) + 50).cast("uchar").copy(interpretation="srgb")
                    img.write_to_buffer("." + req[7:])
                except Exception:
                    return req
            if req.startswith("libvips>="):
                want = tuple(int(x) for x in req[9:].split("."))
                if _version()[:len(want)] < want:
                    return req
    return None


def blocks():
    for doc in DOCS:
        if doc.name == "operations-full.md" or not doc.exists():
            continue
        text = doc.read_text()
        for m in BLOCK.finditer(text):
            line = text[:m.start()].count("\n") + 1
            yield doc, line, m.group(1), m.group(2)


class DocsExecute(ImageTestCase):
    def setUp(self):
        super().setUp()
        names = {"in.jpg": self.photo, "rotated.jpg": self.rotated, "logo.png": self.logo,
                 "cmyk.jpg": self.cmyk, "anim.gif": self.anim, "doc.pdf": self.pdf,
                 "icon.svg": self.svg, "a.jpg": self.photo, "b.jpg": self.photo2}
        for n, src in names.items():
            shutil.copy(src, self._tmp / n)

    def test_python_blocks(self):
        failures = []
        cwd = os.getcwd()
        try:
            for doc, line, lang, code in blocks():
                if lang != "python":
                    continue
                if "import numpy" in code:
                    try:
                        import numpy  # noqa: F401
                    except ImportError:
                        continue
                need = unmet(code)
                if need:
                    print(f"skip {doc.name}:{line}: needs {need}")
                    continue
                os.chdir(self._tmp)
                try:
                    exec(compile(code, f"{doc.name}:{line}", "exec"), {"__name__": "__doc__"})
                except Exception as e:  # noqa: BLE001
                    failures.append(f"{doc.name}:{line}: {type(e).__name__}: {str(e).strip()[:300]}")
                finally:
                    os.chdir(cwd)
        finally:
            os.chdir(cwd)
        self.assertEqual(failures, [], "\n".join(failures))

    def test_bash_blocks(self):
        if not shutil.which("vips"):
            if os.environ.get("CI"):
                self.fail("vips CLI missing in CI")
            self.skipTest("vips CLI not installed")
        failures = []
        for doc, line, lang, code in blocks():
            if lang != "bash":
                continue
            need = unmet(code)
            if need:
                print(f"skip {doc.name}:{line}: needs {need}")
                continue
            p = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", code], cwd=self._tmp,
                               capture_output=True, text=True, timeout=300)
            if p.returncode != 0:
                failures.append(f"{doc.name}:{line}: exit {p.returncode}: {p.stderr.strip()[-400:]}")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_ruby_blocks(self):
        ok = shutil.which("ruby") and subprocess.run(["ruby", "-e", 'require "vips"; require "image_processing/vips"'],
                                                       capture_output=True).returncode == 0
        if not ok:
            if os.environ.get("CI_RUBY"):
                self.fail("ruby-vips / image_processing missing")
            self.skipTest("ruby with ruby-vips and image_processing not available")
        failures = []
        for doc, line, lang, code in blocks():
            if lang != "ruby":
                continue
            p = subprocess.run(["ruby", "-e", code], cwd=self._tmp, capture_output=True, text=True, timeout=300)
            if p.returncode != 0:
                failures.append(f"{doc.name}:{line}: exit {p.returncode}: {p.stderr.strip()[-400:]}")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_c_blocks(self):
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        # Homebrew's libarchive is keg-only: vips.pc requires it, so pkg-config fails without this
        if shutil.which("brew") and "libarchive" not in os.environ.get("PKG_CONFIG_PATH", ""):
            pre = subprocess.run(["brew", "--prefix", "libarchive"], capture_output=True, text=True).stdout.strip()
            if pre:
                os.environ["PKG_CONFIG_PATH"] = f"{pre}/lib/pkgconfig:" + os.environ.get("PKG_CONFIG_PATH", "")
        pc = shutil.which("pkg-config") and subprocess.run(["pkg-config", "--exists", "vips"]).returncode == 0
        if not (cc and pc):
            self.skipTest("C compiler or pkg-config vips not available")
        flags = subprocess.run(["pkg-config", "vips", "--cflags", "--libs"], capture_output=True, text=True).stdout.split()
        failures = []
        for i, (doc, line, lang, code) in enumerate(blocks()):
            if lang != "c":
                continue
            src = self._tmp / f"block{i}.c"
            src.write_text(code)
            exe = self._tmp / f"block{i}"
            p = subprocess.run([cc, str(src), "-o", str(exe), *flags], capture_output=True, text=True)
            if p.returncode == 0:
                p = subprocess.run([str(exe)], cwd=self._tmp, capture_output=True, text=True, timeout=120)
            if p.returncode != 0:
                failures.append(f"{doc.name}:{line}: {p.stderr.strip()[-400:]}")
        self.assertEqual(failures, [], "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
