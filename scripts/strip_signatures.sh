#!/bin/bash
# py2app/macholib cannot relocate a dylib whose embedded ad-hoc code signature
# leaves no header slack ("New Mach-O header is too large to relocate"). Strip the
# ad-hoc signatures from the bundled native dylibs so macholib's load-command
# rewrite fits. Harmless for an unsigned app; reversible by reinstalling the wheels
# (`pip install --force-reinstall av onnxruntime ctranslate2 ...`).
#
# Usage: scripts/strip_signatures.sh <site-packages-dir>
set -u

SITE="${1:?usage: strip_signatures.sh <site-packages-dir>}"

count=0
while IFS= read -r -d '' f; do
    if codesign -dv "$f" >/dev/null 2>&1; then
        codesign --remove-signature "$f" 2>/dev/null && count=$((count + 1))
    fi
done < <(find "$SITE" -name '*.dylib' -print0)

echo "Stripped signatures from $count dylib(s) under $SITE"
