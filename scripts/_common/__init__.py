"""Shared runtime for libvips-skill tools. Imported by scripts/<tool>.py; never run directly.

What every tool gets from here:

- vips():          import pyvips, repairing the two common install problems (macOS dyld
                   path, pyvips not installed but uv available) or failing with a clear
                   DEPENDENCY_MISSING error and exit 127.
- add_common() / apply_common():  the shared agent flags --dry-run, --json, --overwrite, --quiet.
- out_path():      output-path policy: never the input, never an existing file without
                   --overwrite, optional LIBVIPS_SKILL_ROOTS sandbox.
- die():           one error shape: "error: …" / "hint: …" on stderr and, with --json,
                   {"status":"failed","exit_code":N,"error":{kind,code,message,hint}} on stdout.
- emit():          re-opens every output to prove it decodes, then prints the paths or one JSON
                   document {"status":"completed"|"planned", "outputs":[…], …}.
- run():           wraps main(): pyvips errors, interrupts and bugs all leave through die().

Python 3.9+ standard library plus pyvips (>= 2.2). libvips itself is a system library.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent      # repo / installed skill root
SCRIPTS = ROOT / "scripts"

try:
    VERSION = json.loads((ROOT / "package.json").read_text())["version"]
except Exception:                                          # pragma: no cover - copied without package.json
    VERSION = "0.0.0"

# ---------------------------------------------------------------- errors

ERROR_KINDS = {
    #  kind           code                    exit
    "input":        ("INPUT_INVALID", 1),
    "usage":        ("USAGE", 2),
    "missing_tool": ("DEPENDENCY_MISSING", 127),
    "vips":         ("VIPS_EXECUTION_FAILED", 1),
    "output":       ("OUTPUT_INVALID", 1),
    "verification": ("VERIFICATION_FAILED", 1),
    "refused":      ("REFUSED", 1),
    "interrupted":  ("INTERRUPTED", 130),
    "internal":     ("INTERNAL_ERROR", 1),
}


class _State:
    json = False
    quiet = False
    dry_run = False
    overwrite = False
    tool = Path(sys.argv[0]).stem
    outputs: list = []
    inputs: list = []
    plan: list = []


STATE = _State()


def print_json(doc) -> None:
    sys.stdout.write(json.dumps(doc, indent=2, default=str, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def die(message: str, kind: str = "input", hint: str | None = None, details=None):
    code, exit_code = ERROR_KINDS.get(kind, ERROR_KINDS["internal"])
    message = message.strip()
    print(f"error: {message}", file=sys.stderr)
    if hint:
        print(f"hint: {hint}", file=sys.stderr)
    if STATE.json:
        err = {"kind": kind, "code": code, "message": message, "retryable": False}
        if hint:
            err["hint"] = hint
        if details is not None:
            err["details"] = details
        print_json({"status": "failed", "tool": STATE.tool, "exit_code": exit_code, "error": err})
    sys.exit(exit_code)


def info(message: str) -> None:
    if not STATE.quiet:
        print(message, file=sys.stderr)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


# ---------------------------------------------------------------- pyvips bootstrap

_MAC_LIB_DIRS = ["/opt/homebrew/lib", "/usr/local/lib", "/opt/local/lib"]

# Install advice, verified on a fresh Ubuntu 26.04 container and macOS (Homebrew), 2026-12-08:
# plain `pip install pyvips` is refused by Debian/Ubuntu and Homebrew Pythons (PEP 668,
# "externally-managed-environment"); `python3 -m venv` needs the python3-venv package on
# Debian/Ubuntu; `apt install libvips-tools` pulls in the library (libvips42t64 on 24.04+).
LIBVIPS_INSTALL = ("macOS: brew install vips | Debian/Ubuntu: sudo apt install libvips-tools | "
                   "Alpine: apk add vips-tools")
PYVIPS_INSTALL = ("easiest: install uv (curl -LsSf https://astral.sh/uv/install.sh | sh) and run the "
                  "tool again - it then fetches pyvips by itself; or use a venv: python3 -m venv "
                  "~/.venvs/libvips && ~/.venvs/libvips/bin/pip install pyvips (Debian/Ubuntu: sudo apt "
                  "install python3-venv first) and run the tools with ~/.venvs/libvips/bin/python. "
                  "Plain 'pip install pyvips' is refused by Ubuntu/Debian and Homebrew Pythons (PEP 668)")
_PYVIPS = None


def _reexec(argv0: str, args: list, env: dict):
    os.execvpe(argv0, args, env)


def vips():
    """Return the pyvips module, or exit with DEPENDENCY_MISSING (127)."""
    global _PYVIPS
    if _PYVIPS is not None:
        return _PYVIPS
    script = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    can_reexec = bool(script) and os.path.isfile(script)     # not under `python -c` or a REPL
    try:
        import pyvips
    except ImportError:
        # pyvips not installed for this interpreter: re-run once through uv if it exists
        uv = shutil.which("uv")
        if uv and can_reexec and not os.environ.get("_LIBVIPS_SKILL_UV"):
            env = dict(os.environ, _LIBVIPS_SKILL_UV="1")
            _reexec(uv, [uv, "run", "--quiet", "--no-project", "--with", "pyvips>=2.2",
                         "python", script, *sys.argv[1:]], env)
        die("the Python package 'pyvips' is not installed for " + sys.executable, "missing_tool",
            hint=f"{PYVIPS_INSTALL}. libvips itself: {LIBVIPS_INSTALL}")
    except OSError as err:
        # pyvips is installed but cannot dlopen libvips (macOS: Homebrew lib dir not searched)
        if sys.platform == "darwin" and can_reexec and not os.environ.get("_LIBVIPS_SKILL_DYLD"):
            dirs = []
            brew = shutil.which("brew")
            if brew:
                try:
                    p = subprocess.run([brew, "--prefix"], capture_output=True, text=True, timeout=15).stdout.strip()
                    if p:
                        dirs.append(p + "/lib")
                except Exception:
                    pass
            for d in dirs + _MAC_LIB_DIRS:
                if Path(d, "libvips.42.dylib").exists():
                    old = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH")
                    env = dict(os.environ, _LIBVIPS_SKILL_DYLD="1",
                               DYLD_FALLBACK_LIBRARY_PATH=d + (":" + old if old else ""))
                    _reexec(sys.executable, [sys.executable, script, *sys.argv[1:]], env)
        die(f"pyvips cannot load the libvips shared library ({err})", "missing_tool",
            hint=f"install libvips: {LIBVIPS_INSTALL}; or the self-contained wheel pyvips[binary] "
                 "(uv run --with 'pyvips[binary]' python <tool>.py ...)")
    if os.environ.get("LIBVIPS_SKILL_UNTRUSTED"):
        pyvips.block_untrusted_set(True)          # same effect as VIPS_BLOCK_UNTRUSTED
    pyvips.cache_set_max(0)                       # one-shot CLI: the operation cache only costs memory
    _PYVIPS = pyvips
    return pyvips


# ---------------------------------------------------------------- flags

def add_common(ap: argparse.ArgumentParser) -> None:
    g = ap.add_argument_group("agent options")
    g.add_argument("--dry-run", action="store_true",
                   help="validate arguments and read input headers only; write nothing, print the plan")
    g.add_argument("--json", action="store_true", help="print one JSON document on stdout (success or failure)")
    g.add_argument("--overwrite", action="store_true", help="allow replacing an existing output file")
    g.add_argument("--quiet", action="store_true", help="no progress lines on stderr")


def apply_common(args) -> None:
    STATE.json = bool(getattr(args, "json", False))
    STATE.quiet = bool(getattr(args, "quiet", False))
    STATE.dry_run = bool(getattr(args, "dry_run", False))
    STATE.overwrite = bool(getattr(args, "overwrite", False))


class Parser(argparse.ArgumentParser):
    """argparse that reports usage errors in the shared JSON error shape when --json is present."""

    def __init__(self, *a, **kw):
        kw.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        kw.setdefault("allow_abbrev", False)
        super().__init__(*a, **kw)

    def error(self, message):
        if "--json" in sys.argv:
            STATE.json = True
        self.print_usage(sys.stderr)
        die(message, "usage", hint=f"run: {self.prog} --help")


# ---------------------------------------------------------------- paths

def _roots():
    raw = os.environ.get("LIBVIPS_SKILL_ROOTS")
    if not raw:
        return None
    return [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p]


def _inside_roots(path: Path) -> bool:
    roots = _roots()
    if roots is None:
        return True
    rp = path.expanduser().resolve()
    return any(rp == r or r in rp.parents for r in roots)


_OPTIONS_RE = re.compile(r"^(.*\.[A-Za-z0-9]+)(\[[^\[\]]*\])$")


def split_options(path: str):
    """'out.jpg[Q=80]' -> ('out.jpg', '[Q=80]'); anything else -> (path, '').

    Same rule libvips applies (verified on 8.19): only a trailing `.ext[...]` is an option
    string; 'scan [2].jpg' or 'a[b].png' are literal filenames. A literal file that exists
    with the full name always wins.
    """
    path = str(path)
    m = _OPTIONS_RE.match(path)
    if not m or Path(path).exists():
        return path, ""
    return m.group(1), m.group(2)


def plain_path(path: str) -> str:
    """The filename part of a path that may carry libvips options."""
    return split_options(path)[0]


def _same_file(a: Path, b: Path) -> bool:
    """True when a and b are the same file (catches case-insensitive names and hardlinks)."""
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def in_path(path: str, must_exist: bool = True) -> str:
    p = Path(plain_path(path))
    if must_exist and not p.exists():
        die(f"input not found: {path}")
    if not _inside_roots(p):
        die(f"input is outside LIBVIPS_SKILL_ROOTS: {path}", "refused")
    STATE.inputs.append(str(p))
    return path


def default_output(src: str, suffix: str, ext: str | None = None, outdir: str | None = None) -> str:
    p = Path(plain_path(src))
    e = (ext or p.suffix.lstrip(".") or "png").lstrip(".")
    d = Path(outdir) if outdir else p.parent
    return str(d / f"{p.stem}_{suffix}.{e}")


def out_path(path: str, mkdir: bool = True) -> str:
    """Apply the output policy and register the output. Returns the path (options in [] kept)."""
    plain = Path(plain_path(path))
    for i in STATE.inputs:
        same = _same_file(plain, Path(i))          # existing file: inode check (case, hardlinks)
        if not same:
            try:
                same = os.path.normcase(plain.resolve()) == os.path.normcase(Path(i).resolve())
            except OSError:
                same = False
        if same:
            die(f"output would replace an input: {plain}", "refused", hint="choose a different -o path")
    if not _inside_roots(plain):
        die(f"output is outside LIBVIPS_SKILL_ROOTS: {plain}", "refused")
    if any(str(plain) == o or _same_file(plain, Path(o)) for o in STATE.outputs):
        die(f"two outputs of this run would be written to the same file: {plain}", "refused",
            hint="give distinct names (e.g. --suffix) or separate output directories")
    if plain.exists() and not STATE.overwrite:
        die(f"output exists: {plain}", "refused", hint="pass --overwrite to replace it")
    if mkdir and not STATE.dry_run:
        plain.parent.mkdir(parents=True, exist_ok=True)
    STATE.outputs.append(str(plain))
    return path


def plan(step: str, **kw) -> None:
    """Record a planned step (shown with --dry-run --json)."""
    STATE.plan.append({"step": step, **kw})


# ---------------------------------------------------------------- results

def describe_file(path: str) -> dict:
    pyvips = vips()
    p = Path(path)
    d = {"path": str(p)}
    if p.is_dir():
        d["kind"] = "directory"
        d["files"] = sum(1 for f in p.rglob("*") if f.is_file())
        return d
    d["bytes"] = p.stat().st_size
    if p.suffix.lower() in (".json", ".html", ".txt", ".dzi", ".xml", ".csv"):
        d["kind"] = "text"
        return d
    if p.suffix.lower() in (".zip", ".szi"):
        import zipfile
        if not zipfile.is_zipfile(p):
            die(f"output is not a valid zip archive: {p}", "output")
        with zipfile.ZipFile(p) as z:
            d.update({"kind": "archive", "entries": len(z.namelist())})
        return d
    try:
        im = pyvips.Image.new_from_file(str(p))
    except pyvips.Error as e:
        die(f"output does not decode: {p}", "output", details=str(e).strip())
    fields = im.get_fields()
    n = im.get("n-pages") if "n-pages" in fields else 1
    d.update({"width": im.width, "height": im.get_page_height() if n > 1 else im.height,
              "bands": im.bands, "format": im.format, "interpretation": im.interpretation,
              "has_alpha": bool(im.hasalpha()), "pages": n,
              "loader": im.get("vips-loader") if "vips-loader" in fields else None})
    return d


def emit(**extra) -> int:
    """Verify outputs and report. Returns the exit code (0)."""
    if STATE.dry_run:
        doc = {"status": "planned", "tool": STATE.tool, "dry_run": True,
               "inputs": STATE.inputs, "outputs": [{"path": o, "would_write": True} for o in STATE.outputs],
               "plan": STATE.plan, **extra}
        if STATE.json:
            print_json(doc)
        else:
            for o in STATE.outputs:
                print(f"would write {o}")
            for s in STATE.plan:
                info("plan: " + json.dumps(s, default=str))
        return 0
    outs = []
    for o in STATE.outputs:
        p = Path(o)
        if not p.exists() or (p.is_file() and p.stat().st_size == 0):
            die(f"tool reported success but the output is missing or empty: {o}", "output")
        outs.append(describe_file(o))
    if STATE.json:
        print_json({"status": "completed", "tool": STATE.tool, "dry_run": False,
                    "inputs": STATE.inputs, "outputs": outs, **extra})
    else:
        for o in outs:
            print(o["path"])
    return 0


def run(main) -> None:
    """Entry point wrapper: every failure leaves through die()."""
    if "--json" in sys.argv:
        STATE.json = True
    try:
        rc = main()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        die("interrupted", "interrupted")
    except Exception as e:  # noqa: BLE001
        pv = sys.modules.get("pyvips")
        if pv is not None and isinstance(e, pv.Error):
            msg = " | ".join(line.strip() for line in str(e).strip().splitlines() if line.strip())
            hint = None
            if "out of order read" in msg:
                hint = "the pipeline needs random access: load without access='sequential' (e.g. autorot of a rotated image, vertical flip)"
            elif "is not a known file format" in msg and os.environ.get("LIBVIPS_SKILL_UNTRUSTED"):
                hint = "LIBVIPS_SKILL_UNTRUSTED is set: loaders marked untrusted (pdf, svg, jxl, magick, ...) are blocked"
            elif "is not a known file format" in msg:
                hint = "this libvips build has no loader for it; check with: python3 scripts/_contract.py doctor"
            die(msg, "vips", hint=hint)
        if os.environ.get("LIBVIPS_SKILL_DEBUG"):
            traceback.print_exc()
        die(f"{type(e).__name__}: {e}", "internal", hint="set LIBVIPS_SKILL_DEBUG=1 for a traceback")
    sys.exit(rc or 0)


# ---------------------------------------------------------------- image helpers

IMAGE_EXT = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".gif", ".tif", ".tiff", ".heic", ".heif",
             ".avif", ".jxl", ".svg", ".svgz", ".pdf", ".jp2", ".j2k", ".bmp", ".v", ".vips", ".ppm", ".pgm",
             ".pbm", ".pfm", ".pnm", ".exr", ".hdr", ".fits", ".qoi", ".dng", ".cr2", ".cr3", ".nef", ".arw",
             ".orf", ".rw2", ".raf", ".ico"}


def collect_inputs(items, recursive: bool = False) -> list:
    out = []
    for it in items:
        p = Path(it)
        if p.is_dir():
            files = p.rglob("*") if recursive else p.iterdir()
            out += sorted(str(f) for f in files if f.is_file() and f.suffix.lower() in IMAGE_EXT)
        else:
            out.append(in_path(it))
    for o in out:
        if o not in STATE.inputs:
            in_path(o)
    if not out:
        die("no input images found")
    return out


def orientation_of(image) -> int:
    return image.get("orientation") if "orientation" in image.get_fields() else 1


def open_image(path: str, sequential: bool = True, **kw):
    """Open for one top-to-bottom pass when safe.

    Sequential access streams the decoder and saves memory, but an EXIF rotation of
    90/270 degrees (orientation 5-8) reads pixels out of order, so such files open in random mode.
    """
    pyvips = vips()
    if sequential:
        head = pyvips.Image.new_from_file(path, **kw)
        if orientation_of(head) not in (5, 6, 7, 8):
            return pyvips.Image.new_from_file(path, access="sequential", **kw)
        return head
    return pyvips.Image.new_from_file(path, **kw)


def to_srgb(image):
    """8-bit sRGB (keeps alpha). Uses an embedded ICC profile for CMYK / tagged inputs."""
    if image.interpretation == "srgb" and image.format == "uchar" and image.bands in (3, 4):
        return image
    fields = image.get_fields()
    if "icc-profile-data" in fields and image.interpretation in ("cmyk", "rgb16", "srgb"):
        try:
            image = image.icc_transform("srgb", embedded=True)
        except Exception:
            image = image.colourspace("srgb")
    else:
        image = image.colourspace("srgb")
    if image.format != "uchar":
        image = image.cast("uchar")
    return image


def parse_colour(text: str) -> list:
    """'#ff8800', '#f80', '#ff8800cc', 'ff8800', '255,136,0' or '255 136 0 128' -> numbers."""
    t = str(text).strip()
    hexchars = set("0123456789abcdefABCDEF")
    h = t.lstrip("#")
    if t.startswith("#") or (len(h) in (6, 8) and set(h) <= hexchars):
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8) or not set(h) <= hexchars:
            die(f"bad colour: {text}", hint="use #rrggbb, #rrggbbaa, #rgb or 'r,g,b[,a]'")
        return [int(h[i:i + 2], 16) for i in range(0, len(h), 2)]
    try:
        vals = [float(p) for p in t.replace(",", " ").split()]
    except ValueError:
        vals = []
    if not vals:
        die(f"bad colour: {text}", hint="use #rrggbb, #rrggbbaa, #rgb or 'r,g,b[,a]'")
    return vals


GRAVITIES = ["centre", "north", "south", "east", "west", "north-east", "north-west", "south-east", "south-west"]


def gravity_xy(gravity: str, base_w: int, base_h: int, w: int, h: int, margin: int = 0):
    g = gravity.replace("center", "centre")
    if g not in GRAVITIES:
        die(f"gravity must be one of: {', '.join(GRAVITIES)}")
    x, y = (base_w - w) // 2, (base_h - h) // 2
    if "west" in g:
        x = margin
    if "east" in g:
        x = base_w - w - margin
    if "north" in g:
        y = margin
    if "south" in g:
        y = base_h - h - margin
    return x, y


def parse_size(text: str, big: int = 10_000_000):
    """'400' -> (400, 400); '800x600'; '800x' (width only); 'x600' (height only)."""
    s = str(text).lower().strip()
    try:
        if "x" not in s:
            w = h = int(s)
        else:
            w, h = s.split("x", 1)
            w, h = (int(w) if w else big), (int(h) if h else big)
    except ValueError:
        die(f"bad size: {text}", hint="use N, WxH, Wx or xH")
    if w <= 0 or h <= 0:
        die(f"size must be positive: {text}")
    return w, h


# Web-oriented saver defaults per suffix; every key is a real saver option
# (see `vips jpegsave`, `vips webpsave`, `vips heifsave`, `vips jxlsave`, `vips pngsave`).
SAVE_DEFAULTS = {
    ".jpg": {"Q": 82, "optimize_coding": True}, ".jpeg": {"Q": 82, "optimize_coding": True},
    ".webp": {"Q": 80, "effort": 4},
    ".avif": {"Q": 55, "effort": 4}, ".heic": {"Q": 55}, ".heif": {"Q": 55},
    ".jxl": {"Q": 80, "effort": 7},
    ".png": {"compression": 9},
    ".gif": {},
    ".tif": {"compression": "deflate"}, ".tiff": {"compression": "deflate"},
}
QUALITY_SUFFIXES = {".jpg", ".jpeg", ".webp", ".avif", ".heic", ".heif", ".jxl", ".tif", ".tiff", ".jp2"}
NO_ALPHA_SUFFIXES = {".jpg", ".jpeg", ".jpe", ".jfif"}


def save(image, path: str, quality: int | None = None, keep: str | None = "icc", background=None, **extra):
    """Write with web defaults for the suffix; flattens alpha onto `background` for JPEG."""
    plain = plain_path(path)
    suffix = Path(plain).suffix.lower()
    opts = dict(SAVE_DEFAULTS.get(suffix, {}))
    if quality is not None and suffix in QUALITY_SUFFIXES:
        opts["Q"] = quality
    if keep is not None:
        opts["keep"] = keep
    opts.update(extra)
    if suffix in NO_ALPHA_SUFFIXES and image.hasalpha():
        image = image.flatten(background=(background or [255, 255, 255])[:3])
    _, bracket = split_options(path)
    if bracket:
        # options written by the user in the filename ('out.jpg[Q=40]') win over our defaults:
        # libvips lets keyword arguments override the bracket string, so drop the clashing ones
        given = {item.split("=", 1)[0].strip().replace("-", "_") for item in bracket[1:-1].split(",") if item.strip()}
        opts = {k: v for k, v in opts.items() if k not in given}
    plan("save", path=plain, options=opts, filename_options=bracket or None)
    if STATE.dry_run:
        return path
    image.write_to_file(path, **opts)
    return path


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# ---------------------------------------------------------------- libvips version differences
# Ask libvips which arguments an operation has instead of guessing from version numbers.
# Verified differences: libvips 8.15 calls thumbnail's profile arguments import_profile /
# export_profile (8.18+: input_profile / output_profile) and has no sdf operation.

_RENAMES = {"output_profile": "export_profile", "input_profile": "import_profile"}
_OP_ARGS = {}


def op_args(name: str) -> set:
    """Names (python spelling) of an operation's optional inputs in this libvips."""
    if name not in _OP_ARGS:
        pyvips = vips()
        try:
            intro = pyvips.Introspect.get(name)
            _OP_ARGS[name] = set(intro.optional_input) | set(intro.required_input)
        except Exception:
            _OP_ARGS[name] = set()
    return _OP_ARGS[name]


def has_op(name: str) -> bool:
    pyvips = vips()
    try:
        return pyvips.type_find("VipsOperation", name) != 0
    except Exception:
        return False


def compat_kwargs(op: str, kw: dict) -> dict:
    """Rename or drop keyword arguments this libvips does not know (with a warning)."""
    known = op_args(op)
    if not known:
        return kw
    out = {}
    for k, v in kw.items():
        if k in known:
            out[k] = v
        elif k in _RENAMES and _RENAMES[k] in known:
            out[_RENAMES[k]] = v
        else:
            warn(f"{op}: this libvips has no '{k}' argument; ignored")
    return out


def thumbnail(src: str, width: int, **kw):
    """pyvips.Image.thumbnail with argument names adapted to the installed libvips."""
    return vips().Image.thumbnail(src, width, **compat_kwargs("thumbnail", kw))


def thumbnail_buffer(data: bytes, width: int, **kw):
    return vips().Image.thumbnail_buffer(data, width, **compat_kwargs("thumbnail_buffer", kw))


_ENCODE = {}


def can_encode(suffix: str) -> bool:
    """True when this libvips can actually write `suffix` (e.g. '.avif').

    A saver can exist while its codec is missing: Ubuntu's libheif ships the AV1 encoder in a
    separate package (libheif-plugin-aomenc), so heifsave fails with "Unsupported compression".
    """
    suffix = "." + suffix.lower().lstrip(".")
    if suffix not in _ENCODE:
        pyvips = vips()
        try:
            img = (pyvips.Image.black(16, 16, bands=3) + [40, 80, 120]).cast("uchar").copy(interpretation="srgb")
            _ENCODE[suffix] = len(img.write_to_buffer(suffix)) > 0
        except Exception:
            _ENCODE[suffix] = False
    return _ENCODE[suffix]
