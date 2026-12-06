#!/usr/bin/env node
// libvips-skill installer and dispatcher. Node >= 18, no dependencies.
//
//   npx libvips-skill                 install for Claude Code   (~/.claude/skills/libvips-skill)
//   npx libvips-skill --cursor        install for Cursor        (~/.cursor/skills/libvips-skill)
//   npx libvips-skill --codex         install for Codex         (~/.agents/skills/libvips-skill)
//   npx libvips-skill --all           all three
//   npx libvips-skill --project       this project only         (./.claude/skills/libvips-skill)
//   npx libvips-skill --dir PATH      any directory
//   npx libvips-skill --uninstall     remove from the selected target(s)
//   npx libvips-skill --dry-run       show what would happen (alias: --preview)
//   npx libvips-skill doctor          check libvips / pyvips / formats on this machine
//   npx libvips-skill contract ...    print the machine-readable contract (args passed through)
//   npx libvips-skill mcp             run the stdio MCP server
//
// A target that is a symlink (for example a developer's checkout) is never replaced
// unless --force is given. Installs are atomic: copy to a temp dir, then rename.
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const PKG_ROOT = path.resolve(__dirname, "..");
const NAME = "libvips-skill";
const PAYLOAD = ["SKILL.md", "scripts", "references", "mcp", "package.json", "LICENSE", "README.md"];
const REQUIRED = ["SKILL.md", "scripts", "package.json"];   // the rest is copied when present
const FLAGS = new Set(["--cursor", "--codex", "--all", "--project", "--dir", "--uninstall",
  "--dry-run", "--preview", "--force", "--help", "-h", "--version"]);

function die(msg, code = 1) {
  process.stderr.write(`error: ${msg}\n`);
  process.exit(code);
}

function version() {
  try { return JSON.parse(fs.readFileSync(path.join(PKG_ROOT, "package.json"), "utf8")).version; }
  catch { return "0.0.0"; }
}

function usage() {
  const text = fs.readFileSync(__filename, "utf8").split("\n")
    .filter((l) => l.startsWith("//")).slice(0, 18).map((l) => l.replace(/^\/\/ ?/, "")).join("\n");
  process.stdout.write(text + "\n");
}

function findPython() {
  const candidates = process.platform === "win32" ? [["py", ["-3"]], ["python", []], ["python3", []]]
    : [["python3", []], ["python", []]];
  for (const [cmd, pre] of candidates) {
    const r = spawnSync(cmd, [...pre, "-c", "import sys;print(sys.version_info[0]*100+sys.version_info[1])"],
      { encoding: "utf8" });
    if (r.status === 0 && parseInt(r.stdout.trim(), 10) >= 309) return [cmd, pre];
  }
  die("Python 3.9+ not found (tried python3, python" + (process.platform === "win32" ? ", py" : "") + ")", 127);
}

function runPython(script, args) {
  const [cmd, pre] = findPython();
  const r = spawnSync(cmd, [...pre, path.join(PKG_ROOT, script), ...args], { stdio: "inherit" });
  process.exit(r.status === null ? 1 : r.status);
}

function skip(name) {
  return name === "__pycache__" || name.endsWith(".pyc") || name.endsWith(".pyo") || name === ".DS_Store";
}

function copyTree(src, dst) {
  const st = fs.statSync(src);
  if (st.isDirectory()) {
    fs.mkdirSync(dst, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      if (!skip(entry)) copyTree(path.join(src, entry), path.join(dst, entry));
    }
  } else {
    fs.copyFileSync(src, dst);
    fs.chmodSync(dst, st.mode);
  }
}

function isSymlink(p) {
  try { return fs.lstatSync(p).isSymbolicLink(); } catch { return false; }
}

function exists(p) {
  try { fs.lstatSync(p); return true; } catch { return false; }
}

// An existing target may only be replaced when it is empty or a previous install of this skill.
function isOurInstall(target) {
  let st;
  try { st = fs.statSync(target); } catch { return true; }
  if (!st.isDirectory()) return false;
  if (fs.readdirSync(target).length === 0) return true;
  try {
    const head = fs.readFileSync(path.join(target, "SKILL.md"), "utf8").slice(0, 400);
    return /^---\s*\nname:\s*libvips-skill\s*$/m.test(head);
  } catch { return false; }
}

function install(target, opts) {
  if (isSymlink(target) && !opts.force) {
    die(`${target} is a symlink (${fs.readlinkSync(target)}); refusing to replace it. Pass --force to replace it with a copy.`);
  }
  if (!isSymlink(target) && exists(target) && !opts.force && !isOurInstall(target)) {
    die(`${target} exists and is not a libvips-skill install (no SKILL.md naming libvips-skill); ` +
        `refusing to replace it. Choose another --dir, or pass --force to replace it.`);
  }
  const missing = REQUIRED.filter((p) => !exists(path.join(PKG_ROOT, p)));
  if (missing.length) die(`package is incomplete, missing: ${missing.join(", ")}`);
  if (opts.dryRun) {
    process.stdout.write(`would install ${NAME} ${version()} to ${target}\n`);
    return;
  }
  const parent = path.dirname(target);
  fs.mkdirSync(parent, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(parent, `.${NAME}-tmp-`));
  try {
    for (const p of PAYLOAD) {
      const src = path.join(PKG_ROOT, p);
      if (exists(src)) copyTree(src, path.join(tmp, p));
    }
    let old = null;
    if (exists(target)) {
      old = `${target}.old-${process.pid}`;
      fs.renameSync(target, old);
    }
    fs.renameSync(tmp, target);
    if (old) fs.rmSync(old, { recursive: true, force: true });
  } catch (e) {
    fs.rmSync(tmp, { recursive: true, force: true });
    die(`install to ${target} failed: ${e.message}`);
  }
  process.stdout.write(`installed ${NAME} ${version()} to ${target}\n`);
}

function uninstall(target, opts) {
  if (!exists(target)) {
    process.stdout.write(`not installed at ${target}\n`);
    return;
  }
  if (isSymlink(target) && !opts.force) {
    die(`${target} is a symlink; refusing to remove it. Pass --force to remove the link.`);
  }
  if (!isSymlink(target) && !exists(path.join(target, "SKILL.md"))) {
    die(`${target} does not look like a libvips-skill install (no SKILL.md); not removing it.`);
  }
  if (opts.dryRun) {
    process.stdout.write(`would remove ${target}\n`);
    return;
  }
  if (isSymlink(target)) fs.unlinkSync(target);
  else fs.rmSync(target, { recursive: true, force: true });
  process.stdout.write(`removed ${target}\n`);
}

function main(argv) {
  const sub = argv[0];
  if (sub === "doctor") return runPython("scripts/_contract.py", ["doctor", ...argv.slice(1)]);
  if (sub === "contract") return runPython("scripts/_contract.py", argv.slice(1));
  if (sub === "mcp") return runPython("mcp/server.py", argv.slice(1));
  if (sub && !sub.startsWith("-")) die(`unknown command: ${sub} (commands: doctor, contract, mcp; flags: --help)`, 2);

  const opts = { targets: [], uninstall: false, dryRun: false, force: false };
  const home = os.homedir();
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!FLAGS.has(a)) die(`unknown option: ${a} (see --help)`, 2);
    switch (a) {
      case "--help": case "-h": usage(); return 0;
      case "--version": process.stdout.write(version() + "\n"); return 0;
      case "--cursor": opts.targets.push(path.join(home, ".cursor", "skills", NAME)); break;
      case "--codex": opts.targets.push(path.join(home, ".agents", "skills", NAME)); break;
      case "--all":
        opts.targets.push(path.join(home, ".claude", "skills", NAME),
          path.join(home, ".cursor", "skills", NAME), path.join(home, ".agents", "skills", NAME));
        break;
      case "--project": opts.targets.push(path.join(process.cwd(), ".claude", "skills", NAME)); break;
      case "--dir": {
        const d = argv[++i];
        if (!d || d.startsWith("-")) die("--dir needs a path", 2);
        opts.targets.push(path.resolve(d));
        break;
      }
      case "--uninstall": opts.uninstall = true; break;
      case "--dry-run": case "--preview": opts.dryRun = true; break;
      case "--force": opts.force = true; break;
    }
  }
  if (!opts.targets.length) opts.targets.push(path.join(home, ".claude", "skills", NAME));
  for (const t of [...new Set(opts.targets)]) {
    if (opts.uninstall) uninstall(t, opts);
    else install(t, opts);
  }
  if (!opts.uninstall && !opts.dryRun) {
    const first = [...new Set(opts.targets)][0];
    process.stdout.write(`next: python3 ${path.join(first, "scripts", "_contract.py")} doctor\n` +
      "      (needs libvips: brew install vips | Debian/Ubuntu: apt install libvips-tools)\n");
  }
  return 0;
}

process.exitCode = main(process.argv.slice(2)) || 0;
