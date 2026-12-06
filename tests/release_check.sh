#!/usr/bin/env bash
# Pre-publish smoke test: what `npm publish` would ship really installs and runs.
#   bash tests/release_check.sh            # pack, inspect, install into a temp HOME, smoke, full suite
#   SKIP_SUITE=1 bash tests/release_check.sh
# Works with macOS /bin/bash 3.2 (no mapfile, no associative arrays).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/lvs-release.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
fail() { printf 'release-check FAILED: %s\n' "$*" >&2; exit 1; }
step() { printf '\n== %s\n' "$*"; }

cd "$ROOT"
# resolve the real node binary now: version-manager shims (asdf, nodenv) break once HOME is swapped
NODE="$(node -p 'process.execPath')"
VERSION="$("$NODE" -p 'require("./package.json").version')"

step "npm pack ($VERSION)"
TARBALL="$(npm pack --silent --pack-destination "$WORK" | tail -1)"
[ -f "$WORK/$TARBALL" ] || fail "npm pack produced no tarball"
tar -tzf "$WORK/$TARBALL" | sed 's#^package/##' | sort > "$WORK/files.txt"
printf '%s files in %s\n' "$(wc -l < "$WORK/files.txt" | tr -d ' ')" "$TARBALL"

step "tarball contents"
for need in SKILL.md LICENSE README.md package.json bin/install.js scripts/_common/__init__.py \
            scripts/_contract.py mcp/server.py; do
  grep -qx "$need" "$WORK/files.txt" || fail "missing from package: $need"
done
grep -q '^references/' "$WORK/files.txt" || fail "missing from package: references/"
for bad in '^tests/' '^evals/' '^tools/' '__pycache__' '\.pyc$' '^\.github/' '^skills/'; do
  if grep -E -q "$bad" "$WORK/files.txt"; then fail "package must not contain: $bad ($(grep -E "$bad" "$WORK/files.txt" | head -3 | tr '\n' ' '))"; fi
done
echo "ok"

step "install from the tarball into a temp HOME"
mkdir -p "$WORK/pkg" "$WORK/home"
tar -xzf "$WORK/$TARBALL" -C "$WORK/pkg"
HOME="$WORK/home" "$NODE" "$WORK/pkg/package/bin/install.js"
SKILL="$WORK/home/.claude/skills/libvips-skill"
[ -f "$SKILL/SKILL.md" ] || fail "installer did not write $SKILL/SKILL.md"

step "every installed tool answers --help"
n=0
for script in "$SKILL"/scripts/*.py; do
  case "$(basename "$script")" in _*) continue ;; esac
  "$PY" "$script" --help > /dev/null || fail "$(basename "$script") --help"
  n=$((n + 1))
done
[ "$n" -ge 2 ] || fail "only $n tools installed"
echo "ok ($n tools)"

step "installed contract and MCP server"
CVER="$("$PY" "$SKILL/scripts/_contract.py" --json --static | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["skill"]["version"])')"
[ "$CVER" = "$VERSION" ] || fail "installed contract says $CVER, package.json says $VERSION"
MCP_TOOLS="$("$PY" "$SKILL/mcp/server.py" --list | wc -l | tr -d ' ')"
[ "$MCP_TOOLS" = "$n" ] || fail "MCP lists $MCP_TOOLS tools, $n installed"
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n' \
  | "$PY" "$SKILL/mcp/server.py" | grep -q '"libvips-skill"' || fail "MCP initialize"
echo "ok (contract $CVER, MCP $MCP_TOOLS tools)"

step "doctor"
"$PY" "$SKILL/scripts/_contract.py" doctor || fail "doctor reports problems"

if [ -z "${SKIP_SUITE:-}" ]; then
  step "test suite"
  "$PY" tests/run_tests.py
fi
printf '\nrelease-check passed for libvips-skill %s\n' "$VERSION"
