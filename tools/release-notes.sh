#!/usr/bin/env bash
# Print the GitHub release notes for VERSION from CHANGELOG.md (in the current directory):
# that version's section, with hard-wrapped lines joined (GitHub turns every newline in a
# release body into <br>), plus a link to the npm page. Exit 1 if the section is missing.
# Used by .github/workflows/release.yml; tested by tests/test_distribution.py.
#   tools/release-notes.sh 0.1.2
set -euo pipefail
version="${1:?usage: release-notes.sh VERSION}"
notes="$(
  awk -v v="$version" '$0 ~ "^## "v" " {f=1; next} f && /^## / {exit} f' CHANGELOG.md |
  awk 'function flush() { if (buf != "") print buf; buf = "" }
       /^[[:space:]]*$/                 { flush(); print; next }
       /^#/ || /^[-*] / || /^[0-9]+\. / { flush(); buf = $0; next }
       { sub(/^[[:space:]]+/, ""); buf = (buf == "" ? $0 : buf " " $0) }
       END { flush() }'
)"
if ! printf '%s' "$notes" | grep -q '[^[:space:]]'; then
  echo "CHANGELOG.md has no section for $version" >&2
  exit 1
fi
printf '%s\n\n---\nnpm: https://www.npmjs.com/package/libvips-skill/v/%s\n' "$notes" "$version"
