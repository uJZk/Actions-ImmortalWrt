#!/bin/sh
# Run from the upstream OpenWrt tree after installing feeds.
set -eu
repo_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
package_dir=package/network/services/ppp
patch_name=600-pppoe-auto-multiqueue.patch
[ -f "$package_dir/Makefile" ] && [ -d "$package_dir/patches" ] || {
    echo "::error::PPP package or patch directory missing" >&2
    exit 1
}
[ -f "$repo_root/patches/$patch_name" ] || {
    echo "::error::PPP multiqueue patch missing" >&2
    exit 1
}
if [ -e "$package_dir/patches/$patch_name" ] && ! cmp -s "$repo_root/patches/$patch_name" "$package_dir/patches/$patch_name"; then
    echo "::error::PPP patch name conflicts with an upstream patch" >&2
    exit 1
fi
cp "$repo_root/patches/$patch_name" "$package_dir/patches/$patch_name"
