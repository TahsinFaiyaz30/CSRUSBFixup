#!/bin/bash
# Build CSRUSBFixup.kext with only the Xcode Command Line Tools (no Xcode,
# no xcodebuild). Mirrors the acidanthera Lilu-plugin Xcode settings:
#   C++14, -fapple-kext -mkernel, MacKernelSDK headers + libkmod,
#   Lilu headers/plugin_start.cpp, LILU_CUSTOM_IOKIT_INIT=1.
#
# Usage: scripts/build.sh [Release|Debug]
set -euo pipefail

CONFIG="${1:-Release}"
case "$CONFIG" in Release|Debug) ;; *) echo "usage: $0 [Release|Debug]" >&2; exit 2 ;; esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(cat "$ROOT/VERSION")"
# Lilu embeds __DATE__ in VersionInfo. Tie it to the latest change to the
# kext or its version so rebuilding a tag on a later day yields the same bytes.
if [ -z "${SOURCE_DATE_EPOCH:-}" ] && [ -e "$ROOT/.git" ]; then
    epoch="$(git -C "$ROOT" log -1 --format=%ct -- src/CSRUSBFixup VERSION)"
    if [[ "$epoch" =~ ^[0-9]+$ ]]; then export SOURCE_DATE_EPOCH="$epoch"; fi
fi
BUNDLE_ID="local.csrusbfixup.CSRUSBFixup"
LILU="$ROOT/third_party/Lilu/Lilu"
SDK="$ROOT/third_party/MacKernelSDK"
SRC="$ROOT/src/CSRUSBFixup"
OUT="$ROOT/build/$CONFIG"
OBJ="$OUT/obj"
KEXT="$OUT/CSRUSBFixup.kext"

for d in "$LILU/Headers" "$LILU/Library" "$SDK/Headers" "$SDK/Library/x86_64"; do
    [ -d "$d" ] || { echo "missing $d - run scripts/bootstrap.sh first" >&2; exit 1; }
done

rm -rf "$OUT"
mkdir -p "$OBJ" "$KEXT/Contents/MacOS"

DEFS=(-DKERNEL -DKERNEL_PRIVATE -DDRIVER_PRIVATE -DAPPLE -DNeXT
      -DPRODUCT_NAME=CSRUSBFixup -DMODULE_VERSION="$VERSION" -DLILU_CUSTOM_IOKIT_INIT=1)
OPT=(-Os)
LINK_MAP=()
if [ "$CONFIG" = "Debug" ]; then
    DEFS+=(-DDEBUG=1)
    OPT=(-O0 -g "-ffile-prefix-map=$ROOT=." -fdebug-compilation-dir=.)
    # Keep the Debug symbols without embedding the runner's absolute paths.
    LINK_MAP=(-Xlinker -oso_prefix -Xlinker "$ROOT/")
fi

COMMON=(-arch x86_64 -mmacosx-version-min=10.8 -mkernel -fapple-kext
        -nostdinc -fno-builtin -fno-common -fno-stack-protector
        -Wall -Wextra -Wno-unused-parameter -Wno-stdlibcxx-not-found -Wno-missing-field-initializers
        -isystem "$SDK/Headers" -I "$LILU")

CXXFLAGS=(-x c++ -std=c++14 -fno-exceptions -fno-rtti -nostdinc++)

echo "== compiling ($CONFIG, version $VERSION)"
clang "${COMMON[@]}" "${CXXFLAGS[@]}" "${OPT[@]}" "${DEFS[@]}" -c "$SRC/CSRUSBFixup.cpp" -o "$OBJ/CSRUSBFixup.o"
clang "${COMMON[@]}" "${CXXFLAGS[@]}" "${OPT[@]}" "${DEFS[@]}" -Wno-unused-variable -c "$LILU/Library/plugin_start.cpp" -o "$OBJ/plugin_start.o"
sed -e "s/@BUNDLE_ID@/$BUNDLE_ID/g" -e "s/@VERSION@/$VERSION/g" "$SRC/kmod_info.c.in" > "$OBJ/kmod_info.c"
clang "${COMMON[@]}" -x c "${OPT[@]}" "${DEFS[@]}" -c "$OBJ/kmod_info.c" -o "$OBJ/kmod_info.o"

# ld records the object mtimes in the Debug symbol map. Use the source date
# for all three entries so rebuilding the same tag produces the same ZIP.
if [ "$CONFIG" = Debug ] && [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
    python3 -IB - "$SOURCE_DATE_EPOCH" "$OBJ"/*.o <<'PY'
import os
import sys

epoch = int(sys.argv[1])
for path in sys.argv[2:]:
    os.utime(path, (epoch, epoch))
PY
fi

echo "== linking"
clang -arch x86_64 -mmacosx-version-min=10.8 -mkernel -fapple-kext -nostdlib \
      -Xlinker -kext -Xlinker -no_data_const ${LINK_MAP[@]+"${LINK_MAP[@]}"} \
      -L "$SDK/Library/x86_64" -lkmod -lcc_kext \
      "$OBJ/CSRUSBFixup.o" "$OBJ/plugin_start.o" "$OBJ/kmod_info.o" \
      -o "$KEXT/Contents/MacOS/CSRUSBFixup"

sed -e "s/@BUNDLE_ID@/$BUNDLE_ID/g" -e "s/@VERSION@/$VERSION/g" "$SRC/Info.plist.in" > "$KEXT/Contents/Info.plist"
plutil -lint "$KEXT/Contents/Info.plist" >/dev/null

echo "== built $KEXT"
