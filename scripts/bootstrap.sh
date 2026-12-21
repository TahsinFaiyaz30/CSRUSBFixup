#!/bin/bash
# bootstrap.sh - fetch the third-party sources CSRUSBFixup builds against, at the
# exact commits it was built and reviewed with, into third_party/ (git-ignored).
# Needs git and network access; nothing is installed system-wide.
#   Lilu, MacKernelSDK : needed to build the kext
#   BrcmPatchRAM       : BlueToolFixup source, for the overlap/compatibility review
#   RestrictEvents     : reference for cs_validate_page chaining
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$root/third_party"
fetch() {
  local name="$1" url="$2" commit="$3" dir="$root/third_party/$1"
  if [ -d "$dir/.git" ]; then
    git -C "$dir" fetch --quiet origin "$commit" 2>/dev/null || git -C "$dir" fetch --quiet origin
  else
    git clone --quiet --filter=blob:none "$url" "$dir"
  fi
  git -C "$dir" -c advice.detachedHead=false checkout --quiet "$commit"
  echo "$name $(git -C "$dir" rev-parse HEAD)"
}
fetch Lilu           https://github.com/acidanthera/Lilu.git           05001c3997eb2d7f342ebf006068702732710e37
fetch MacKernelSDK   https://github.com/acidanthera/MacKernelSDK.git   3f750085caa17ec3a7880f11c11bf4f48cd6a164
fetch BrcmPatchRAM   https://github.com/acidanthera/BrcmPatchRAM.git   eea28464a08d92789e1d7d691a259b9f1816d489
fetch RestrictEvents https://github.com/acidanthera/RestrictEvents.git 9265e787bbd288ef6f7d5cee2cb77e751377b4ef
