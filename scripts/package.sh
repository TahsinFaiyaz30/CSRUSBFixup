#!/bin/bash
# package.sh - build (Release), run the offline tests, and write
# release/CSRUSBFixup-<version>/ + .zip + .zip.sha256 (all git-ignored).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
ver="$(cat VERSION)"
scripts/build.sh Release
scripts/test.sh
out="release/CSRUSBFixup-$ver"
for file in "$out" "$out.zip" "$out.zip.sha256"; do
    if [ -e "$file" ]; then echo "Preserving existing artifact $file" >&2; exit 1; fi
done
mkdir -p "$out"
ditto build/Release/CSRUSBFixup.kext "$out/CSRUSBFixup.kext"
cp README.md docs/install.md LICENSE THIRD_PARTY.md "$out/"
cp -R LICENSES "$out/"
git rev-parse --short HEAD > "$out/SOURCE_COMMIT" 2>/dev/null || echo "uncommitted" > "$out/SOURCE_COMMIT"
(cd release && ditto -c -k --keepParent "CSRUSBFixup-$ver" "CSRUSBFixup-$ver.zip")
(cd release && shasum -a 256 "CSRUSBFixup-$ver.zip" | tee "CSRUSBFixup-$ver.zip.sha256")
