#!/usr/bin/env bash
set -euo pipefail

## SPDX-FileCopyrightText: 2017 Lovell Fuller and others
## SPDX-License-Identifier: Apache-2.0
# CL-05 isolated candidate: local inputs only; not build approval.

packaging=$(cd "${CL05_PACKAGING_DIR:-/packaging}" && pwd -P)
source "$packaging/versions.properties"
[[ ${PLATFORM:-} == win32-x64 && $VERSION_VIPS == 8.18.8 ]] || { echo 'CL05_TARGET_HOLD' >&2; exit 2; }
: "${CL05_VIPS_ZIP:?Reviewed local ZIP required}"
: "${CL05_VIPS_SHA256:?Reviewed ZIP SHA256 required}"
: "${CL05_NOTICES:?Reviewed local notices required}"
: "${CL05_NOTICES_SHA256:?Reviewed notices SHA256 required}"

work=$(mktemp -d)
output_tmp=''
cleanup() { rm -rf -- "$work"; if [[ -n $output_tmp ]]; then rm -f -- "$output_tmp"; fi; }
trap cleanup EXIT
copy_checked() {
  local src=$1 pin=$2 dst=$3 actual
  [[ $pin =~ ^[0-9a-f]{64}$ && -f $src && ! -L $src ]] || { echo 'CL05_INPUT_HOLD' >&2; return 2; }
  cp -- "$src" "$dst"
  actual=$(sha256sum -- "$dst")
  [[ ${actual%% *} == "$pin" ]] || { echo 'CL05_SHA256_MISMATCH' >&2; return 2; }
}
copy_checked "$CL05_VIPS_ZIP" "$CL05_VIPS_SHA256" "$work/native.zip"
copy_checked "$CL05_NOTICES" "$CL05_NOTICES_SHA256" "$work/notices.md"

# The archive must already have passed source-owner/security review. No remote fallback.
cd "$work"
unzip -q native.zip
cd "vips-dev-${VERSION_VIPS%.[[:digit:]]*}"
[[ -z $(find . -type l -print -quit) ]] || { echo 'CL05_SYMLINK_HOLD' >&2; exit 2; }
[[ -f bin/libvips-42.dll && -f bin/libvips-cpp-42.dll && -f lib/libvips.lib && -f versions.json && -d include && -d lib/glib-2.0 ]] || { echo 'CL05_LAYOUT_HOLD' >&2; exit 2; }
rm bin/libvips-cpp-42.dll
cp bin/*.dll lib/
cp "$work/notices.md" THIRD-PARTY-NOTICES.md

# Keep publisher payload shape; never overwrite an existing deliverable.
output="$packaging/sharp-libvips-${PLATFORM}.tar.gz"
output_tmp=$(mktemp "$packaging/.cl05-package.XXXXXXXX")
tar czf "$output_tmp" include lib/glib-2.0 lib/libvips.lib lib/*.dll *.json THIRD-PARTY-NOTICES.md
chmod 644 "$output_tmp"
ln -- "$output_tmp" "$output"
sha256sum -- "$output"
