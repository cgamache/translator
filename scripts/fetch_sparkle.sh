#!/bin/bash
# Download and cache the Sparkle release tarball (framework + tools) — no Homebrew /
# MacPorts port needed. Extracts to build/sparkle/<version>/ containing:
#   - Sparkle.framework            (bundled into the app by setup_app.py)
#   - bin/generate_keys            (one-time EdDSA keypair: `make keys`)
#   - bin/generate_appcast         (signs DMGs + writes appcast.xml: `make release`)
#   - bin/sign_update
#
# Usage: scripts/fetch_sparkle.sh   (version pinned below)
set -euo pipefail

SPARKLE_VERSION="2.6.4"
DEST="build/sparkle/${SPARKLE_VERSION}"
URL="https://github.com/sparkle-project/Sparkle/releases/download/${SPARKLE_VERSION}/Sparkle-${SPARKLE_VERSION}.tar.xz"

if [ -d "${DEST}/Sparkle.framework" ]; then
    echo "Sparkle ${SPARKLE_VERSION} already present at ${DEST}"
    exit 0
fi

mkdir -p "${DEST}"
echo "Downloading Sparkle ${SPARKLE_VERSION}..."
curl -fsSL "${URL}" -o "${DEST}/Sparkle.tar.xz"
tar -xJf "${DEST}/Sparkle.tar.xz" -C "${DEST}"
rm -f "${DEST}/Sparkle.tar.xz"
echo "Sparkle ${SPARKLE_VERSION} extracted to ${DEST}"
ls -d "${DEST}/Sparkle.framework" "${DEST}/bin" 2>/dev/null
