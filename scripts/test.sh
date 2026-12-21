#!/bin/bash
# test.sh - offline checks for CSRUSBFixup (no root, no hardware needed)
#   1. builds tools/test_patch_sites.cpp against src/CSRUSBFixup/PatchSites.hpp
#      (the exact matching code compiled into the kext) and runs it over every
#      page of /usr/sbin/bluetoothd plus other system binaries
#   2. checks the bluetoothd code signature identity the sites were verified on
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
cd "$here"
mkdir -p build test-results/raw
clang++ -std=c++14 -Wall -Wextra -O1 -I src/CSRUSBFixup -o build/test_patch_sites tools/test_patch_sites.cpp

want_cdhash="73fd548983cae80c90d23d27c632b03d342a0d53"
have_cdhash="$(codesign -dvvv --arch x86_64 /usr/sbin/bluetoothd 2>&1 | sed -n 's/^CDHash=//p')"
echo "bluetoothd x86_64 CDHash: $have_cdhash"
if [ "$have_cdhash" != "$want_cdhash" ]; then
  echo "NOTE: this is not the verified build ($want_cdhash); the kext will leave bluetoothd untouched."
fi

others=$(find /usr/sbin /usr/libexec /usr/bin -maxdepth 1 -type f -perm -u+x 2>/dev/null | grep -v '^/usr/sbin/bluetoothd$' | head -400 || true)
# shellcheck disable=SC2086
build/test_patch_sites /usr/sbin/bluetoothd $others | tee test-results/raw/test_patch_sites.txt | grep -v '^  ok:' || true
grep -q '^PASSED' test-results/raw/test_patch_sites.txt
