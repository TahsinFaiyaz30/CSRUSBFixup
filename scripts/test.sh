#!/bin/bash
# test.sh - offline checks for CSRUSBFixup (no root, no hardware needed)
#   1. builds tools/test_patch_sites.cpp against src/CSRUSBFixup/PatchSites.hpp
#      (the exact matching code compiled into the kext) and runs it over every
#      page of /usr/sbin/bluetoothd plus other system binaries
#   2. checks the bluetoothd code signature identity the sites were verified on
set -euo pipefail
umask 077
here="$(cd "$(dirname "$0")/.." && pwd)"
cd "$here"
mkdir -p build test-results/raw
clang++ -std=c++14 -Wall -Wextra -O1 -I src/CSRUSBFixup -o build/test_usb_start tools/test_usb_start.cpp tools/usb_start_fixture.S
build/test_usb_start
echo "== offline ACL capture fixtures"
/usr/bin/python3 -IB tools/test_analyze_acl.py
clang++ -std=c++14 -Wall -Wextra -O1 -I src/CSRUSBFixup -o build/test_patch_sites tools/test_patch_sites.cpp tools/page2_fixture.S tools/scan_idle_fixture.S

want_cdhash="73fd548983cae80c90d23d27c632b03d342a0d53"
have_cdhash="$(codesign -dvvv --arch x86_64 /usr/sbin/bluetoothd 2>&1 | sed -n 's/^CDHash=//p')"
echo "bluetoothd x86_64 CDHash: $have_cdhash"
if [ "$have_cdhash" != "$want_cdhash" ]; then
  echo "Unverified bluetoothd build. Expected $want_cdhash." >&2
  exit 1
fi

others=$(find /usr/sbin /usr/libexec /usr/bin -maxdepth 1 -type f -perm -u+x 2>/dev/null | grep -v '^/usr/sbin/bluetoothd$' | head -400 || true)
# shellcheck disable=SC2086
build/test_patch_sites /usr/sbin/bluetoothd $others | tee test-results/raw/test_patch_sites.txt | grep -v '^  ok:'
grep -q '^PASSED' test-results/raw/test_patch_sites.txt

echo "== 24H326 cached views, negative controls and static checks"
/usr/bin/python3 -IB tools/test_native_identity.py
for checker in tools/check_native_{usb,advertise,platform}.py; do
  echo "$checker"
  /usr/bin/python3 -IB "$checker" | awk '/^PASS / {n++} END {print n, "checks passed"}'
done

# Check the actual bundle on the pinned build.
if [ -d build/Release/CSRUSBFixup.kext ]; then
  echo
  echo "== offline bundle checks"
  /usr/bin/python3 -I tools/verify_bundle.py | tee test-results/raw/test_bundle.txt
else
  echo "Build the Release bundle with scripts/build.sh Release first." >&2
  exit 1
fi
