#!/bin/bash
# Offline fixtures for Intel macOS runners. No device access or deployment.
set -euo pipefail
cd "$(dirname "$0")/.."
for script in scripts/*.sh scripts/deploy/*.sh tools/*.sh; do
    bash -n "$script"
done
for suite in analyze_acl analyze_le_recovery native_hotplug native_reliability release; do
    python3 -IB "tools/test_$suite.py"
done
flags=(-arch x86_64 -std=c++14 -Wall -Wextra -O1 -I src/CSRUSBFixup)
clang++ "${flags[@]}" tools/test_ci.cpp -o build/test_ci
for config in Release Debug; do
    bundle="build/$config/CSRUSBFixup.kext"
    plutil -lint "$bundle/Contents/Info.plist"
    build/test_ci "$bundle/Contents/MacOS/CSRUSBFixup"
done
clang++ "${flags[@]}" tools/test_usb_start.cpp tools/usb_start_fixture.S -o build/test_usb_start
build/test_usb_start
clang++ "${flags[@]}" tools/test_patch_sites.cpp tools/page2_fixture.S tools/scan_idle_fixture.S -o build/test_patch_sites
build/test_patch_sites --catalog > build/catalog.txt
test "$(wc -l < build/catalog.txt)" -eq 13
if [ "$(sw_vers -buildVersion)" = 24H326 ]; then
    scripts/test.sh
else
    echo "Hardware-free checks passed. The signed daemon suite requires Sequoia 24H326."
fi
