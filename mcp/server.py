#!/usr/bin/env python3
"""libvips-skill MCP server: every tool of the skill over stdio (JSON-RPC 2.0, one message per line).

    python3 mcp/server.py                          # serve on stdin/stdout (what MCP clients launch)
    python3 mcp/server.py --list                   # tool names, one per line
    python3 mcp/server.py --call probe '{"inputs": ["photo.jpg"]}'

This file is only a transport. Tool names, descriptions and input schemas come
from scripts/_contract.py (generated from each tool's argparse parser), and every
call runs the real scripts/<tool>.py with --json in a child process, so the MCP
surface can never differ from the command line. Python standard library only;
pyvips is needed by the tools, not by this server.

Environment: LIBVIPS_SKILL_ROOTS (path sandbox, enforced by the tools),
LIBVIPS_SKILL_UNTRUSTED=1 (block untrusted loaders), LIBVIPS_SKILL_MCP_TIMEOUT
(seconds per call, default 300).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _contract  # noqa: E402  (does not import pyvips)

SUPPORTED_PROTOCOLS = ["2025-06-18", "2025-03-26", "2024-11-05"]
HIDDEN_FLAGS = ("json", "quiet")          # the server always passes --json; progress lines are noise

INSTRUCTIONS = (
    "Local image processing with libvips. Workflow: probe the input first (size, EXIF rotation, "
    "pages, colour space), call a tool with dry_run=true to see the plan, run it, then check the "
    "output (the result lists width/height/format of every file; use look to render a contact "
    "sheet when the change is visual). Tools never modify inputs and refuse to replace an "
    "existing output unless overwrite=true. Paths are local file paths."
)


def _specs():
    specs = []
    for name in _contract.public_tools():
        try:
            specs.append(_contract.tool_spec(name))
        except BaseException as e:  # noqa: BLE001 - one broken tool must not take the server down
            print(f"libvips-skill mcp: skipping {name}: {e}", file=sys.stderr)
    return specs


def mcp_tool(spec: dict) -> dict:
    schema = json.loads(json.dumps(spec["input_schema"]))
    for flag in HIDDEN_FLAGS:
        schema["properties"].pop(flag, None)
        if flag in schema.get("required", []):
            schema["required"].remove(flag)
    read_only = spec["role"] in ("analysis", "verification") and spec.get("outputs") in (["json"], [])
    return {
        "name": spec["name"],
        "description": spec["description"],
        "inputSchema": schema,
        "annotations": {
            "title": spec["name"],
            "readOnlyHint": read_only,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    }


def build_argv(spec: dict, arguments: dict) -> list:
    props = spec["input_schema"]["properties"]
    unknown = [k for k in arguments if k not in props or k in HIDDEN_FLAGS]
    if unknown:
        raise ValueError(f"unknown argument(s) for {spec['name']}: {', '.join(unknown)}; "
                         f"known: {', '.join(k for k in props if k not in HIDDEN_FLAGS)}")
    missing = [k for k in spec["input_schema"].get("required", []) if k not in arguments]
    if missing:
        raise ValueError(f"missing required argument(s) for {spec['name']}: {', '.join(missing)}")
    positional, options = [], []
    for name in spec["mcp"]["positional"]:
        if name not in arguments:
            continue
        v = arguments[name]
        vals = v if isinstance(v, list) else [v]
        positional += [str(x) for x in vals]
    for name, v in arguments.items():
        if name in spec["mcp"]["positional"] or v is None:
            continue
        cli = props[name].get("cli")
        typ = props[name].get("type")
        flag_or_value = isinstance(typ, list) and "boolean" in typ    # nargs="?" options
        if typ == "boolean" or (flag_or_value and isinstance(v, bool)):
            if v is True or (isinstance(v, str) and v.lower() == "true"):
                options.append(cli)
            continue
        vals = v if isinstance(v, list) else [v]
        if typ == "array":
            if any(str(x).startswith("-") for x in vals):
                raise ValueError(f"{name}: array values must not start with '-'")
            options.append(cli)
            options += [str(x) for x in vals]
        else:
            s = str(vals[0])
            options += [f"{cli}={s}"] if s.startswith("-") else [cli, s]
    if any(p.startswith("-") for p in positional):
        return options + ["--"] + positional
    return positional + options


def call_tool(spec: dict, arguments: dict) -> dict:
    try:
        argv = build_argv(spec, arguments or {})
    except ValueError as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    timeout = float(os.environ.get("LIBVIPS_SKILL_MCP_TIMEOUT", "300"))
    cmd = [sys.executable, str(SCRIPTS / f"{spec['name']}.py"), *argv, "--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"content": [{"type": "text", "text": f"{spec['name']} timed out after {timeout:g} s "
                                                     f"(LIBVIPS_SKILL_MCP_TIMEOUT); the call was stopped"}],
                "isError": True}
    text = p.stdout.strip() or p.stderr.strip()
    result = {"content": [{"type": "text", "text": text}], "isError": p.returncode != 0}
    try:
        doc = json.loads(p.stdout)
        if isinstance(doc, dict):
            result["structuredContent"] = doc
    except (json.JSONDecodeError, ValueError):
        if p.stderr.strip() and p.returncode != 0:
            result["content"][0]["text"] = (p.stdout + "\n" + p.stderr).strip()
    return result


class Server:
    def __init__(self):
        self.specs = {s["name"]: s for s in _specs()}

    def handle(self, msg):
        if not isinstance(msg, dict):
            return _error(None, -32600, "invalid request: expected a JSON object")
        method = msg.get("method")
        mid = msg.get("id")
        params = msg.get("params")
        params = {} if params is None else params
        if not isinstance(method, str) or msg.get("jsonrpc") != "2.0":
            return _error(mid, -32600, "invalid request: needs \"jsonrpc\": \"2.0\" and a string \"method\"")
        if not isinstance(params, dict):
            return _error(mid, -32602, "invalid params: expected an object")
        if mid is None:                       # notification: never answered
            return None
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                version = asked if asked in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
                result = {"protocolVersion": version,
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "libvips-skill", "version": _contract.C.VERSION},
                          "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [mcp_tool(s) for s in self.specs.values()]}
            elif method == "tools/call":
                name = params.get("name")
                if name not in self.specs:
                    return _error(mid, -32602, f"unknown tool: {name}")
                result = call_tool(self.specs[name], params.get("arguments") or {})
            else:
                return _error(mid, -32601, f"method not found: {method}")
        except Exception as e:  # noqa: BLE001
            return _error(mid, -32603, f"{type(e).__name__}: {e}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve():
    server = Server()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = _error(None, -32700, "parse error")
        else:
            if isinstance(msg, list):         # batch (2025-03-26)
                if not msg:
                    reply = _error(None, -32600, "invalid request: empty batch")
                else:
                    replies = [r for r in (server.handle(m) for m in msg) if r]
                    reply = replies or None
            else:
                reply = server.handle(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--list"]:
        for s in _specs():
            print(s["name"])
        return 0
    if argv[:1] == ["--call"]:
        if len(argv) < 2:
            print("usage: server.py --call NAME '{json arguments}'", file=sys.stderr)
            return 2
        specs = {s["name"]: s for s in _specs()}
        if argv[1] not in specs:
            print(f"unknown tool: {argv[1]}", file=sys.stderr)
            return 2
        try:
            arguments = json.loads(argv[2]) if len(argv) > 2 else {}
        except json.JSONDecodeError as e:
            print(f"arguments are not valid JSON: {e}", file=sys.stderr)
            return 2
        if not isinstance(arguments, dict):
            print("arguments must be a JSON object", file=sys.stderr)
            return 2
        res = call_tool(specs[argv[1]], arguments)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 1 if res.get("isError") else 0
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
