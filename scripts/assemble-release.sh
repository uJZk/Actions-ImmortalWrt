#!/usr/bin/env bash
set -euo pipefail

mkdir release
version="${BUILD_TIME}_${BUILD_NUMBER}"
left="firmware/ImmortalWrt_goldmont-plus-x86-64_$version"
right="firmware/ImmortalWrt_tigerlake-x86-64_$version"
for metadata in feeds.buildinfo version.buildinfo luci-app-podman.commit; do
  if ! test -s "$left/$metadata" || ! cmp "$left/$metadata" "$right/$metadata"; then
    echo "::error::$metadata is missing or differs between builds"; exit 1
  fi
  cp "$left/$metadata" release/
done
for variant in goldmont-plus-x86-64 tigerlake-x86-64; do
  image="immortalwrt-${variant}-combined-efi.img.gz"
  directory="firmware/ImmortalWrt_${variant}_$version"
  test -f "$directory/$image" || { echo "::error::missing $image"; exit 1; }
  (cd "$directory" && sha256sum -c sha256sums)
  cp "$directory/$image" release/
  cp "$directory/config.buildinfo" "release/config-${variant}.buildinfo"
  cp "$directory/build.config" "release/config-${variant}.full"
  shopt -s nullglob
  manifests=("$directory/"*.manifest)
  [ "${#manifests[@]}" -eq 1 ] || { echo "::error::expected one manifest for $variant"; exit 1; }
  cp "${manifests[0]}" "release/manifest-${variant}.txt"
done
(cd release && sha256sum immortalwrt-*-combined-efi.img.gz > sha256sums)
