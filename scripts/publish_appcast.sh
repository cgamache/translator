#!/bin/bash
# Publish a freshly generated appcast.xml to the gh-pages branch (which Sparkle reads
# via raw.githubusercontent.com) without disturbing the current working tree. Uses git
# plumbing to commit a single file onto gh-pages and pushes it.
#
# Usage: scripts/publish_appcast.sh <path-to-appcast.xml>
set -euo pipefail

SRC="${1:?usage: publish_appcast.sh <appcast.xml>}"
[ -f "$SRC" ] || { echo "appcast not found: $SRC" >&2; exit 1; }

git fetch -q origin gh-pages
blob=$(git hash-object -w "$SRC")
tree=$(printf '100644 blob %s\tappcast.xml\n' "$blob" | git mktree)
parent=$(git rev-parse origin/gh-pages)
commit=$(git commit-tree "$tree" -p "$parent" -m "publish appcast $(date -u +%Y-%m-%dT%H:%M:%SZ)")
git update-ref refs/heads/gh-pages "$commit"
git push origin gh-pages
echo "Published appcast to gh-pages ($(git rev-parse --short gh-pages))"
