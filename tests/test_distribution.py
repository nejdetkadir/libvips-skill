"""Distribution surfaces: the MCP server, the npm installer, the plugin SKILL.md copy and the manifests.

MCP tests talk to a real `mcp/server.py` subprocess over stdio; installer tests run
`node bin/install.js` into temporary directories (skipped when node is absent locally).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _fixtures import ROOT, ImageTestCase

sys.path.insert(0, str(ROOT / "scripts"))
import _contract  # noqa: E402

NODE = shutil.which("node")
if NODE:
    # version-manager shims (asdf, nodenv) break when HOME changes: use the real binary
    try:
        NODE = subprocess.run([NODE, "-e", "process.stdout.write(process.execPath)"], capture_output=True,
                              text=True, timeout=30).stdout.strip() or NODE
    except Exception:
        pass


class Mcp:
    """Minimal line-delimited JSON-RPC client for mcp/server.py."""

    def __init__(self):
        self.p = subprocess.Popen([sys.executable, str(ROOT / "mcp" / "server.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self.n = 0

    def request(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                       "params": params or {}}) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise AssertionError("server closed stdout; stderr:\n" + self.p.stderr.read())
        msg = json.loads(line)
        assert msg["id"] == self.n, msg
        return msg

    def notify(self, method):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.p.stdin.flush()

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=30)
        self.p.stdout.close()
        self.p.stderr.close()


class McpServerDistribution(ImageTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mcp = Mcp()
        cls.init = cls.mcp.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                  "clientInfo": {"name": "test", "version": "0"}})
        cls.mcp.notify("notifications/initialized")

    @classmethod
    def tearDownClass(cls):
        cls.mcp.close()

    def test_initialize(self):
        r = self.init["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertEqual(r["serverInfo"]["name"], "libvips-skill")
        self.assertEqual(r["serverInfo"]["version"], json.loads((ROOT / "package.json").read_text())["version"])
        self.assertIn("tools", r["capabilities"])
        self.assertIn("probe", r["instructions"])

    def test_unknown_protocol_gets_latest(self):
        m = Mcp()
        try:
            r = m.request("initialize", {"protocolVersion": "1999-01-01"})["result"]
            self.assertEqual(r["protocolVersion"], "2025-06-18")
        finally:
            m.close()

    def test_ping_and_unknown_method(self):
        self.assertEqual(self.mcp.request("ping")["result"], {})
        self.assertEqual(self.mcp.request("no/such")["error"]["code"], -32601)

    def test_tools_list_matches_contract(self):
        tools = {t["name"]: t for t in self.mcp.request("tools/list")["result"]["tools"]}
        specs = {}
        for name in _contract.public_tools():
            try:
                specs[name] = _contract.tool_spec(name)
            except BaseException:   # a tool being rewritten elsewhere; test_contract reports it
                continue
        self.assertEqual(set(tools), set(specs))
        for name, spec in specs.items():
            want = json.loads(json.dumps(spec["input_schema"]))
            for hidden in ("json", "quiet"):
                want["properties"].pop(hidden, None)
            self.assertEqual(tools[name]["inputSchema"], want, name)
            self.assertEqual(tools[name]["description"], spec["description"])
            self.assertFalse(tools[name]["annotations"]["openWorldHint"])

    def test_probe_is_read_only(self):
        tools = {t["name"]: t for t in self.mcp.request("tools/list")["result"]["tools"]}
        self.assertTrue(tools["probe"]["annotations"]["readOnlyHint"])
        self.assertFalse(tools["thumbnail"]["annotations"]["readOnlyHint"])

    def test_call_probe(self):
        r = self.mcp.request("tools/call", {"name": "probe", "arguments": {"inputs": [self.rotated]}})["result"]
        self.assertFalse(r["isError"], r)
        img = r["structuredContent"]["images"][0]
        self.assertEqual((img["upright_width"], img["upright_height"]), (400, 600))
        self.assertEqual(json.loads(r["content"][0]["text"]), r["structuredContent"])

    def test_call_thumbnail_writes_and_verifies(self):
        out = self.out("mcp.webp")
        r = self.mcp.request("tools/call", {"name": "thumbnail", "arguments": {
            "inputs": [self.photo], "size": "120", "crop": "attention", "output": out}})["result"]
        self.assertFalse(r["isError"], r)
        o = r["structuredContent"]["outputs"][0]
        self.assertEqual((o["width"], o["height"]), (120, 120))
        self.assertTrue(os.path.exists(out))
        self.assertSize(out, o["width"], o["height"])

    def test_dry_run_through_mcp(self):
        out = self.out("never.png")
        r = self.mcp.request("tools/call", {"name": "thumbnail", "arguments": {
            "inputs": [self.photo], "output": out, "dry_run": True}})["result"]
        self.assertEqual(r["structuredContent"]["status"], "planned")
        self.assertFalse(os.path.exists(out))

    def test_tool_failure_is_iserror_with_failure_document(self):
        r = self.mcp.request("tools/call", {"name": "thumbnail", "arguments": {
            "inputs": [self.out("missing.jpg")], "output": self.out("x.jpg")}})["result"]
        self.assertTrue(r["isError"])
        self.assertEqual(r["structuredContent"]["error"]["kind"], "input")

    def test_bad_arguments_are_rejected_before_running(self):
        r = self.mcp.request("tools/call", {"name": "probe", "arguments": {"inputs": [self.photo],
                                                                            "no_such_flag": 1}})["result"]
        self.assertTrue(r["isError"])
        self.assertIn("unknown argument", r["content"][0]["text"])
        r = self.mcp.request("tools/call", {"name": "probe", "arguments": {}})["result"]
        self.assertTrue(r["isError"])
        self.assertIn("missing required", r["content"][0]["text"])
        e = self.mcp.request("tools/call", {"name": "nope", "arguments": {}})
        self.assertEqual(e["error"]["code"], -32602)

    def test_roots_env_is_passed_to_tools(self):
        env = dict(os.environ, LIBVIPS_SKILL_ROOTS=str(Path(self.out("x")).parent))
        p = subprocess.run([sys.executable, str(ROOT / "mcp" / "server.py"), "--call", "probe",
                            json.dumps({"inputs": [self.photo]})], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(json.loads(p.stdout)["structuredContent"]["error"]["kind"], "refused")

    def test_cli_list(self):
        p = subprocess.run([sys.executable, str(ROOT / "mcp" / "server.py"), "--list"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("probe", p.stdout.split())


def mcp_lines(lines, env=None, timeout=120):
    """Send raw lines to a fresh server; return the parsed replies (one per output line)."""
    p = subprocess.run([sys.executable, str(ROOT / "mcp" / "server.py")], input="\n".join(lines) + "\n",
                       capture_output=True, text=True, timeout=timeout, env=dict(os.environ, **(env or {})))
    return [json.loads(l) for l in p.stdout.splitlines() if l.strip()]


def call_line(i, name, arguments):
    return json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}})


class McpProtocolEdges(ImageTestCase):
    def test_protocol_errors(self):
        r = mcp_lines(["not json", "[]", '{"jsonrpc":"2.0","id":5}', "[1]",
                       '{"jsonrpc":"2.0","id":6,"method":"ping","params":[]}',
                       '{"jsonrpc":"2.0","id":7,"method":"ping"}'])
        self.assertEqual(r[0]["error"]["code"], -32700)
        self.assertIsNone(r[0]["id"])
        self.assertEqual(r[1]["error"]["code"], -32600)                  # empty batch
        self.assertEqual((r[2]["id"], r[2]["error"]["code"]), (5, -32600))  # no method
        self.assertEqual(r[3][0]["error"]["code"], -32600)                # non-object in a batch
        self.assertEqual((r[4]["id"], r[4]["error"]["code"]), (6, -32602))  # params not an object
        self.assertEqual(r[5], {"jsonrpc": "2.0", "id": 7, "result": {}})

    def test_flag_options_through_mcp(self):
        # adjust's --grayscale is a bare flag (nargs=0) and --normalize/--sharpen take an optional value
        out = self.out("g.jpg")
        r = mcp_lines([call_line(1, "adjust", {"input": self.photo, "normalize": True, "sharpen": 0.8,
                                               "grayscale": True, "output": out})])[0]["result"]
        self.assertFalse(r["isError"], r)
        self.assertEqual(r["structuredContent"]["status"], "completed")
        px = self.load(out)(50, 50)
        self.assertLess(max(px) - min(px), 6, f"not grey: {px}")

    def test_timeout_is_reported(self):
        r = mcp_lines([call_line(1, "probe", {"inputs": [self.photo]})],
                      env={"LIBVIPS_SKILL_MCP_TIMEOUT": "0.001"})[0]["result"]
        self.assertTrue(r["isError"])
        self.assertIn("timed out", r["content"][0]["text"])

    def test_untrusted_env_reaches_tools(self):
        r = mcp_lines([call_line(1, "probe", {"inputs": [self.pdf]})],
                      env={"LIBVIPS_SKILL_UNTRUSTED": "1"})[0]["result"]
        self.assertTrue(r["isError"])
        self.assertEqual(r["structuredContent"]["error"]["kind"], "vips")
        self.assertIn("UNTRUSTED", r["structuredContent"]["error"].get("hint", ""))

    def test_cli_call_errors_are_clean(self):
        for args in (["--call", "probe", "notjson"], ["--call", "probe", "[1]"], ["--call", "nope", "{}"]):
            p = subprocess.run([sys.executable, str(ROOT / "mcp" / "server.py"), *args],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 2, args)
            self.assertNotIn("Traceback", p.stderr, args)


class ContractCli(ImageTestCase):
    def contract(self, *args, check=True):
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "_contract.py"), *args],
                           capture_output=True, text=True, timeout=120)
        if check and p.returncode != 0:
            raise AssertionError(p.stdout + p.stderr)
        return p

    def test_list(self):
        names = [l.split()[0] for l in self.contract("--list").stdout.splitlines() if l.strip()]
        self.assertEqual(names, _contract.public_tools())

    def test_full_contract_has_environment(self):
        doc = json.loads(self.contract("--json").stdout)
        env = doc["environment"]
        self.assertIn(env["status"], ("ok", "degraded"))
        self.assertRegex(env["libvips"], r"^\d+\.\d+\.\d+$")
        self.assertNotIn("environment", json.loads(self.contract("--json", "--static").stdout))

    def test_doctor_json_fields(self):
        p = self.contract("doctor", "--json")
        d = json.loads(p.stdout)
        for k in ("status", "libvips", "pyvips", "formats", "can_encode", "text_rendering", "problems", "tools"):
            self.assertIn(k, d)
        self.assertTrue(d["can_encode"][".jpg"])
        self.assertEqual(d["status"] == "ok", not d["problems"])
        self.assertEqual(p.returncode, 0)

    def test_unknown_tool_is_an_error(self):
        p = self.contract("--json", "--static", "--tool", "nope", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("unknown tool", p.stdout + p.stderr)


class BuildArgv(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "mcp"))
        import server
        self.server = server
        self.spec = _contract.tool_spec("thumbnail")

    def test_positionals_booleans_and_dash_values(self):
        argv = self.server.build_argv(self.spec, {"inputs": ["a.jpg", "b.jpg"], "no_upscale": True,
                                                  "force_size": False, "size": "100", "background": "-1"})
        self.assertEqual(argv[:2], ["a.jpg", "b.jpg"])
        self.assertIn("--no-upscale", argv)
        self.assertNotIn("--force-size", argv)
        self.assertIn("--background=-1", argv)
        self.assertEqual(argv[argv.index("--size") + 1], "100")

    def test_flag_and_optional_value_options(self):
        spec = _contract.tool_spec("adjust")
        props = spec["input_schema"]["properties"]
        self.assertEqual(props["grayscale"]["type"], "boolean")
        self.assertEqual(props["normalize"]["type"], ["number", "boolean"])
        argv = self.server.build_argv(spec, {"input": "a.jpg", "grayscale": True, "sepia": False,
                                             "normalize": True, "sharpen": 0.8, "output": "o.jpg"})
        self.assertIn("--grayscale", argv)
        self.assertNotIn("--sepia", argv)
        i = argv.index("--normalize")
        self.assertTrue(i == len(argv) - 1 or argv[i + 1].startswith("-"), argv)   # bare flag
        self.assertEqual(argv[argv.index("--sharpen") + 1], "0.8")

    def test_descriptions_are_expanded_like_argparse_prints_them(self):
        text = json.dumps(_contract.static_contract())
        self.assertNotIn("%%", text)
        self.assertNotIn("%(", text)

    def test_dash_positional_goes_after_double_dash(self):
        argv = self.server.build_argv(self.spec, {"inputs": ["-weird.jpg"]})
        self.assertEqual(argv[-2:], ["--", "-weird.jpg"])


@unittest.skipUnless(NODE, "node not installed")
class InstallerDistribution(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lvs-install-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def node(self, *args, check=True, env=None, cwd=None):
        p = subprocess.run([NODE, str(ROOT / "bin" / "install.js"), *map(str, args)],
                           capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, **(env or {})), cwd=cwd)
        if check and p.returncode != 0:
            raise AssertionError(p.stdout + p.stderr)
        return p

    def test_install_help_and_uninstall(self):
        target = self.tmp / "skills" / "libvips-skill"
        self.node("--dir", target)
        for need in ("SKILL.md", "package.json", "scripts/_common/__init__.py", "scripts/_contract.py",
                     "mcp/server.py", "references"):
            self.assertTrue((target / need).exists(), need)
        self.assertEqual(list(target.rglob("__pycache__")) + list(target.rglob("*.pyc")), [])
        for script in sorted((target / "scripts").glob("*.py")):
            if script.name.startswith("_"):
                continue
            p = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, f"{script.name}: {p.stderr}")
        self.node("--dir", target)                       # reinstall over an existing copy
        self.assertTrue((target / "SKILL.md").exists())
        self.assertEqual([p.name for p in target.parent.iterdir()], ["libvips-skill"], "no temp dirs left behind")
        self.node("--dir", target, "--uninstall")
        self.assertFalse(target.exists())

    def test_dry_run_writes_nothing(self):
        target = self.tmp / "x"
        p = self.node("--dir", target, "--dry-run")
        self.assertIn("would install", p.stdout)
        self.assertFalse(target.exists())

    def test_symlink_target_is_refused_without_force(self):
        real = self.tmp / "checkout"
        real.mkdir()
        (real / "SKILL.md").write_text("dev checkout")
        link = self.tmp / "libvips-skill"
        link.symlink_to(real)
        p = self.node("--dir", link, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("symlink", p.stderr)
        self.assertEqual((real / "SKILL.md").read_text(), "dev checkout")
        p = self.node("--dir", link, "--uninstall", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertTrue(link.is_symlink())

    def test_uninstall_refuses_foreign_directory(self):
        d = self.tmp / "something"
        d.mkdir()
        (d / "precious.txt").write_text("keep")
        p = self.node("--dir", d, "--uninstall", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertTrue((d / "precious.txt").exists())

    def test_install_refuses_foreign_directory_unless_forced(self):
        d = self.tmp / "skills"
        (d / "other-skill").mkdir(parents=True)
        (d / "notes.txt").write_text("keep")
        p = self.node("--dir", d, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("not a libvips-skill install", p.stderr)
        self.assertTrue((d / "notes.txt").exists() and (d / "other-skill").is_dir())
        self.node("--dir", d, "--force")
        self.assertTrue((d / "SKILL.md").exists())
        self.assertFalse((d / "notes.txt").exists())

    def test_install_into_empty_existing_directory(self):
        d = self.tmp / "empty"
        d.mkdir()
        self.node("--dir", d)
        self.assertTrue((d / "SKILL.md").exists())

    def test_help_version_preview(self):
        h = self.node("--help")
        for flag in ("--cursor", "--codex", "--all", "--project", "--dir", "--uninstall", "--force"):
            self.assertIn(flag, h.stdout + h.stderr)
        v = self.node("--version")
        self.assertEqual(v.stdout.strip(), json.loads((ROOT / "package.json").read_text())["version"])
        target = self.tmp / "p"
        self.assertIn("would install", self.node("--dir", target, "--preview").stdout)
        self.assertFalse(target.exists())
        self.node("--dir", target)
        out = self.node("--dir", target, "--uninstall", "--dry-run").stdout
        self.assertTrue(target.exists(), out)

    def test_agent_targets_under_home_and_project(self):
        home = self.tmp / "home"
        home.mkdir()
        env = {"HOME": str(home), "USERPROFILE": str(home)}
        self.node(env=env)
        self.assertTrue((home / ".claude/skills/libvips-skill/SKILL.md").exists())
        self.node("--cursor", env=env)
        self.assertTrue((home / ".cursor/skills/libvips-skill/SKILL.md").exists())
        self.node("--codex", env=env)
        self.assertTrue((home / ".agents/skills/libvips-skill/SKILL.md").exists())
        self.node("--all", "--uninstall", env=env)
        for d in (".claude", ".cursor", ".agents"):
            self.assertFalse((home / d / "skills/libvips-skill").exists(), d)
        self.node("--all", env=env)
        self.assertEqual(sum((home / d / "skills/libvips-skill/SKILL.md").exists()
                             for d in (".claude", ".cursor", ".agents")), 3)
        proj = self.tmp / "proj"
        proj.mkdir()
        self.node("--project", env=env, cwd=proj)
        self.assertTrue((proj / ".claude/skills/libvips-skill/SKILL.md").exists())

    def test_next_step_hint_is_runnable(self):
        target = self.tmp / "t"
        out = self.node("--dir", target).stdout
        self.assertNotIn("npx", out)
        cmd = [l for l in out.splitlines() if l.startswith("next: ")][0][len("next: "):].split()
        self.assertEqual(cmd[0], "python3")
        p = subprocess.run([sys.executable, *cmd[1:]], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_unknown_flag_and_command(self):
        self.assertEqual(self.node("--bogus", check=False).returncode, 2)
        self.assertEqual(self.node("bogus", check=False).returncode, 2)

    def test_contract_subcommand(self):
        p = self.node("contract", "--json", "--static", "--tool", "probe")
        self.assertEqual(json.loads(p.stdout)["tools"][0]["name"], "probe")


class PluginSkillCopy(unittest.TestCase):
    def test_generator_check_and_link_rewrite(self):
        tmp = Path(tempfile.mkdtemp(prefix="lvs-plugin-"))
        try:
            (tmp / "SKILL.md").write_text("---\nname: libvips-skill\ndescription: 'a: b'\n---\n\n"
                                          "See [g](references/gotchas.md#x) and [w](https://example.com).\n")
            gen = [sys.executable, str(ROOT / "tools" / "build_plugin_skill.py"), "--root", str(tmp)]
            self.assertEqual(subprocess.run(gen + ["--check"], capture_output=True).returncode, 1)
            self.assertEqual(subprocess.run(gen, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(gen + ["--check"], capture_output=True).returncode, 0)
            copy = (tmp / "skills" / "libvips-skill" / "SKILL.md").read_text()
            self.assertTrue(copy.startswith("---\nname: libvips-skill\ndescription: 'a: b'\n---\n"))
            self.assertIn("](../../references/gotchas.md#x)", copy)
            self.assertIn("](https://example.com)", copy)
            (tmp / "SKILL.md").write_text((tmp / "SKILL.md").read_text() + "\nmore\n")
            self.assertEqual(subprocess.run(gen + ["--check"], capture_output=True).returncode, 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ManifestDistribution(unittest.TestCase):
    def test_versions_and_names(self):
        pkg = json.loads((ROOT / "package.json").read_text())
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        gemini = json.loads((ROOT / "gemini-extension.json").read_text())
        self.assertEqual(plugin["version"], pkg["version"])
        self.assertEqual(gemini["version"], pkg["version"])
        self.assertEqual({plugin["name"], gemini["name"], pkg["name"], market["plugins"][0]["name"]}, {"libvips-skill"})
        self.assertEqual(market["plugins"][0]["source"], "./")
        self.assertEqual(pkg["bin"], {"libvips-skill": "bin/install.js"})

    def test_mcp_registry_manifest(self):
        # registry.modelcontextprotocol.io: ownership is package.json mcpName == server.json name,
        # the npm version must be exact, description is capped at 100 characters
        pkg = json.loads((ROOT / "package.json").read_text())
        server = json.loads((ROOT / "server.json").read_text())
        glama = json.loads((ROOT / "glama.json").read_text())
        self.assertEqual(server["name"], pkg["mcpName"])
        self.assertEqual(server["name"], "io.github.nejdetkadir/libvips-skill")
        self.assertLessEqual(len(server["description"]), 100)
        (npm,) = server["packages"]
        self.assertEqual((npm["registryType"], npm["identifier"]), ("npm", pkg["name"]))
        self.assertEqual({server["version"], npm["version"]}, {pkg["version"]})
        self.assertEqual([a["value"] for a in npm["packageArguments"]], ["mcp"])
        self.assertIn("mcp/", pkg["files"])
        self.assertEqual(glama["maintainers"], ["nejdetkadir"])

    def test_release_notes_come_from_the_changelog(self):
        # release.yml's github-release job runs tools/release-notes.sh: a tag push must not fail
        # on a missing CHANGELOG section, notes stop at the next version, and hard-wrapped lines
        # are joined (GitHub renders every newline of a release body as <br>)
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text()
        self.assertIn('tools/release-notes.sh" "$version"', workflow)
        script = str(ROOT / "tools" / "release-notes.sh")
        version = json.loads((ROOT / "package.json").read_text())["version"]

        def notes(cwd, v=version):
            return subprocess.run(["bash", script, v], cwd=cwd, capture_output=True, text=True)

        current = notes(ROOT)
        self.assertEqual(current.returncode, 0, f"CHANGELOG.md has no section for {version}")
        self.assertNotIn("\n## ", current.stdout)
        self.assertIn(f"https://www.npmjs.com/package/libvips-skill/v/{version}", current.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "CHANGELOG.md").write_text(
                "# Changelog\n\n## Unreleased\n\nsoon\n\n## 1.2.3 - 2026-01-01\n\nIntro that\nwraps.\n\n"
                "### Fixed\n\n- one item that\n  wraps here\n- two\n\n## 1.2.2 - 2025-01-01\n\n- older\n")
            out = notes(tmp, "1.2.3")
            self.assertEqual(out.returncode, 0, out.stderr)
            body = out.stdout.split("\n---\n")[0].strip()
            self.assertEqual(body, "Intro that wraps.\n\n### Fixed\n\n- one item that wraps here\n- two")
            missing = notes(tmp, "9.9.9")
            self.assertEqual(missing.returncode, 1)
            self.assertIn("no section for 9.9.9", missing.stderr)

if __name__ == "__main__":
    unittest.main()
