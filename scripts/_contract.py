#!/usr/bin/env python3
"""The machine-readable contract of libvips-skill, generated from the tools themselves.

  python3 scripts/_contract.py --json              # whole contract (tools, schemas, error shapes, environment)
  python3 scripts/_contract.py --json --static     # same without probing the local libvips (deterministic)
  python3 scripts/_contract.py --json --tool fit   # one tool (repeatable)
  python3 scripts/_contract.py --list              # tool names and one-line descriptions
  python3 scripts/_contract.py doctor [--json]     # is this machine ready? libvips, pyvips, formats, fonts
                                                   # exit 0 (status ok|degraded, see "problems"); 127 = unusable

Every public tool is scripts/<name>.py (no leading underscore). Each one exposes
build_parser() (argparse) and META (role, inputs, outputs, visual check), so the
input schema below can never drift from the real command line. No tool is executed
to build the contract and pyvips is only imported by `doctor` / non-static mode.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _common as C  # noqa: E402

CONTRACT_VERSION = "1.0"


def public_tools() -> list:
    return sorted(p.stem for p in HERE.glob("*.py") if not p.name.startswith("_"))


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(f"libvips_skill_tool_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for attr in ("build_parser", "META", "main"):
        if not hasattr(mod, attr):
            raise SystemExit(f"scripts/{name}.py has no {attr}: every public tool needs build_parser(), META and main()")
    return mod


def skill_frontmatter() -> dict:
    text = (C.ROOT / "SKILL.md").read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            v = v.strip()
            if v.startswith("'") and v.endswith("'"):
                v = v[1:-1].replace("''", "'")
            out[k.strip()] = v
    return out


def _json_type(action):
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)) or action.nargs == 0:
        return {"type": "boolean"}                    # a bare flag (store_true or a custom nargs=0 action)
    t = action.type
    base = {"type": "integer"} if t is int else {"type": "number"} if t is float else {"type": "string"}
    if action.choices:
        base["enum"] = list(action.choices)
    if action.nargs in ("+", "*") or isinstance(action.nargs, int) and action.nargs > 1:
        return {"type": "array", "items": base}
    if action.nargs == "?" and action.option_strings:
        # "--normalize" alone uses its built-in value, "--normalize 2" sets one: true or a value
        return {"type": [base["type"], "boolean"], **({"enum": base["enum"]} if "enum" in base else {})}
    return base


def _help_text(parser, action):
    """The help string exactly as argparse prints it (%(default)s expanded, %% -> %)."""
    params = {k: v for k, v in vars(action).items() if v is not argparse.SUPPRESS}
    params["prog"] = parser.prog
    if params.get("choices") is not None:
        params["choices"] = ", ".join(map(str, params["choices"]))
    try:
        return action.help % params
    except (KeyError, TypeError, ValueError):
        return action.help


def input_schema(parser: argparse.ArgumentParser):
    props, required, positional = {}, [], []
    for a in parser._actions:
        if isinstance(a, argparse._HelpAction):
            continue
        prop = _json_type(a)
        if a.help and a.help != argparse.SUPPRESS:
            prop["description"] = _help_text(parser, a)
        if a.default not in (None, False, argparse.SUPPRESS) and not isinstance(a, argparse._StoreTrueAction):
            prop["default"] = a.default
        if a.option_strings:
            prop["cli"] = max(a.option_strings, key=len)
        else:
            positional.append(a.dest)
            prop["cli"] = "positional"
            if a.nargs not in ("?", "*"):
                required.append(a.dest)
        if a.option_strings and a.required:
            required.append(a.dest)
        props[a.dest] = prop
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}, positional


def examples_from_doc(doc: str) -> list:
    return [line.strip() for line in (doc or "").splitlines() if line.strip().startswith("python3 scripts/")]


def tool_spec(name: str) -> dict:
    mod = load_tool(name)
    parser = mod.build_parser()
    schema, positional = input_schema(parser)
    doc = (mod.__doc__ or "").strip()
    meta = dict(mod.META)
    return {
        "id": f"libvips-skill/{name}",
        "name": name,
        "description": doc.splitlines()[0] if doc else "",
        "executable": f"python3 scripts/{name}.py",
        "role": meta.get("role", "transform"),
        "inputs": meta.get("inputs", ["image"]),
        "outputs": meta.get("outputs", ["image"]),
        "visual_check": bool(meta.get("visual_check", False)),
        "requires": meta.get("requires", []),
        "examples": examples_from_doc(doc),
        "input_schema": schema,
        "supports_dry_run": True,
        "supports_json": True,
        "mutates_input": False,
        "overwrite_requires_flag": True,
        "mcp": {"tool": name, "positional": positional},
    }


def static_contract(names=None) -> dict:
    fm = skill_frontmatter()
    names = names or public_tools()
    unknown = [n for n in names if n not in public_tools()]
    if unknown:
        raise SystemExit(f"unknown tool(s): {', '.join(unknown)}; known: {', '.join(public_tools())}")
    return {
        "contract_version": CONTRACT_VERSION,
        "skill": {
            "id": "libvips-skill",
            "version": C.VERSION,
            "description": fm.get("description", ""),
            "execution_mode": "local",
            "entrypoints": {
                "tool": "python3 scripts/<name>.py [args] [--json] [--dry-run]",
                "contract": "python3 scripts/_contract.py --json",
                "doctor": "python3 scripts/_contract.py doctor --json",
                "mcp": "python3 mcp/server.py",
            },
        },
        "requirements": {
            "python": ">=3.9",
            "pyvips": ">=2.2 (installed automatically through uv when available)",
            "libvips": "system library; tested 8.15.1 (Ubuntu 24.04), 8.18.0 (Ubuntu 26.04), 8.19.0 (macOS); "
                       "run doctor for what this machine supports",
        },
        "execution": {
            "shell": False, "network": False, "input_mutation": False,
            "overwrite": "refused unless --overwrite; an output equal to an input is always refused",
            "sandbox_env": "LIBVIPS_SKILL_ROOTS=dir1:dir2 restricts every input and output path",
            "untrusted_env": "LIBVIPS_SKILL_UNTRUSTED=1 blocks libvips loaders marked untrusted",
        },
        "json_output": {
            "success": {"status": "completed", "tool": "<name>", "dry_run": False, "inputs": ["<path>"],
                        "outputs": [{"path": "<path>", "bytes": 0, "width": 0, "height": 0, "bands": 0,
                                     "format": "uchar", "interpretation": "srgb", "has_alpha": False,
                                     "pages": 1, "loader": "jpegload"}]},
            "planned": {"status": "planned", "dry_run": True, "outputs": [{"path": "<path>", "would_write": True}],
                        "plan": [{"step": "<name>"}]},
            "failure": {"status": "failed", "tool": "<name>", "exit_code": 1,
                        "error": {"kind": "<kind>", "code": "<CODE>", "message": "<text>", "retryable": False,
                                  "hint": "<optional>"}},
            "error_kinds": {k: {"code": v[0], "exit_code": v[1]} for k, v in C.ERROR_KINDS.items()},
            "success_criterion": "exit 0 AND every output exists, is non-empty AND decodes with libvips "
                                 "(the tool re-opens each output before reporting)",
        },
        "tools": [tool_spec(n) for n in names],
    }


def doctor() -> dict:
    pyvips = C.vips()
    lib = f"{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}"

    def has(nick):
        try:
            return pyvips.type_find("VipsOperation", nick) != 0
        except Exception:
            return False

    fmts = {}
    for name, load, save in [("jpeg", "jpegload", "jpegsave"), ("png", "pngload", "pngsave"),
                             ("webp", "webpload", "webpsave"), ("gif", "gifload", "gifsave"),
                             ("tiff", "tiffload", "tiffsave"), ("heif/avif", "heifload", "heifsave"),
                             ("jxl", "jxlload", "jxlsave"), ("jpeg2000", "jp2kload", "jp2ksave"),
                             ("svg", "svgload", None), ("pdf", "pdfload", None),
                             ("raw camera", "dcrawload", None), ("openslide", "openslideload", None),
                             ("ultrahdr", "uhdrload", "uhdrsave"), ("imagemagick", "magickload", "magicksave"),
                             ("deepzoom", None, "dzsave"), ("openexr", "openexrload", None)]:
        fmts[name] = {"load": has(load) if load else None, "save": has(save) if save else None}
    encode = {ext: C.can_encode(ext) for ext in (".jpg", ".png", ".webp", ".gif", ".avif", ".heic", ".jxl", ".tif")}
    text_ok = True
    try:
        pyvips.Image.text("Ag", dpi=72).width
    except Exception:
        text_ok = False
    ok = True
    problems = []
    for ext in (".avif", ".heic"):
        if fmts["heif/avif"]["save"] and not encode[ext]:
            problems.append(f"heifsave exists but cannot encode {ext}: install the libheif encoder plugin "
                            f"(Ubuntu/Debian: libheif-plugin-aomenc for AVIF, libheif-plugin-x265 for HEIC)")
    if not text_ok:
        problems.append("vips text failed: Pango/fontconfig missing, watermark --text will not work")
    return {
        "status": "ok" if ok and not problems else "degraded",
        "skill_version": C.VERSION,
        "python": sys.version.split()[0],
        "pyvips": getattr(pyvips, "__version__", "?"),
        "pyvips_api_mode": bool(getattr(pyvips, "API_mode", False)),
        "libvips": lib,
        "concurrency": pyvips.concurrency_get(),
        "untrusted_blocked": bool(os.environ.get("LIBVIPS_SKILL_UNTRUSTED") or os.environ.get("VIPS_BLOCK_UNTRUSTED")),
        "roots": os.environ.get("LIBVIPS_SKILL_ROOTS"),
        "text_rendering": text_ok,
        "formats": fmts,
        "can_encode": encode,
        "save_suffixes": pyvips.get_suffixes(),
        "problems": problems,
        "tools": public_tools(),
    }


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["doctor"]:
        C.STATE.json = "--json" in argv
        d = doctor()
        if "--json" in argv:
            C.print_json(d)
        else:
            print(f"libvips-skill {d['skill_version']}  libvips {d['libvips']}  pyvips {d['pyvips']}"
                  f" (API mode: {d['pyvips_api_mode']})  python {d['python']}")
            for k, v in d["formats"].items():
                flags = " ".join(f"{op}:{'yes' if ok else 'NO'}" for op, ok in v.items() if ok is not None)
                print(f"  {k:12s} {flags}")
            print("  can encode: " + " ".join(f"{k.lstrip('.')}:{'yes' if v else 'NO'}" for k, v in d["can_encode"].items()))
            print(f"  text rendering: {'yes' if d['text_rendering'] else 'NO'}   concurrency: {d['concurrency']}")
            for p in d["problems"]:
                print(f"problem: {p}")
        # "degraded" = usable with some formats/features missing: warn, don't fail scripts or CI.
        # An unusable install never gets here: C.vips() exits 127 with DEPENDENCY_MISSING.
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--static", action="store_true", help="skip local libvips detection")
    ap.add_argument("--tool", action="append", help="only this tool (repeatable)")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        for n in public_tools():
            print(f"{n:12s} {tool_spec(n)['description']}")
        return 0
    doc = static_contract(a.tool)
    if not a.static:
        doc["environment"] = doctor()
    C.print_json(doc) if a.json else print(json.dumps(doc, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
