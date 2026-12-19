# Actions-ImmortalWrt

[![LICENSE](https://img.shields.io/github/license/uJZk/Actions-ImmortalWrt.svg?style=flat-square&label=LICENSE)](https://github.com/uJZk/Actions-ImmortalWrt/blob/main/LICENSE)
![GitHub Stars](https://img.shields.io/github/stars/uJZk/Actions-ImmortalWrt.svg?style=flat-square&label=Stars&logo=github)
![GitHub Forks](https://img.shields.io/github/forks/uJZk/Actions-ImmortalWrt.svg?style=flat-square&label=Forks&logo=github)

A GitHub Actions build recipe for x86/64 [ImmortalWrt](https://github.com/immortalwrt/immortalwrt)
firmware, derived from [P3TERX/Actions-OpenWrt](https://github.com/P3TERX/Actions-OpenWrt).

There is no application source in this repository. The workflow shallow-clones
ImmortalWrt into `openwrt/` on the runner and injects this repo's `.config`,
kernel fragment, `files/` overlay, and two feed-patch scripts into that tree.
Editing anything here changes a build recipe, not a program.

The configured output is a GPT/EFI image with an EROFS root
(`*combined-efi.img.gz`). VHDX, standalone rootfs images and tarballs, BIOS
GRUB, SquashFS and ext4 images are disabled. The workflow builds two Intel
variants, `x86-64-v2` and `x86-64-v4`, from the same upstream commit. Confirm
that each device supports its variant before flashing; v4 requires AVX-512 and
other CPU and OS features. The firmware includes the `igc` driver for Intel
I225-V. Hyper-V and virtio guest drivers are disabled in the kernel config.
This is one person's build, tuned for a mainland-China home line; treat it as a
starting point to fork, not as a distribution.

## What is in the image, and why

The package selection is opinionated. The main deviations from a stock build:

| Choice | Why |
| --- | --- |
| `unbound` + `odhcpd`, no dnsmasq at all | dnsmasq-full and every sub-option are deselected, and `odhcpd-ipv6only` is swapped for the full `odhcpd` so DHCPv4 still exists. unbound ships a supported odhcpd lease bridge, so LAN hostnames still resolve. Forwarding is fixed to a public resolver rather than recursing or following the ISP. |
| `qosify` (cake) for shaping | Rate limits ship empty and the service ships disabled -- they are per-line and have to be measured on site. Multiqueue, diffserv4, NAT awareness and PPPoE overhead are pre-set; automatic ingress rate estimation is disabled. |
| `dae` via the `daede` feed, with `luci-app-daede` | The feed is pinned ahead of `packages` in `feeds.conf.default` because both ship a package called `dae`, and only the `daede` copy returns `TC_ACT_PIPE` on WAN egress, which is what lets qosify's DSCP marking still run on the same `clsact`. |
| `podman` plus the third-party `luci-app-podman` | The LuCI app is cloned into `package/`, not added as a feed. `files/usr/bin/podman-stack` adds the two things podman cannot schedule without systemd: `watchdog` (runs health probes and recovers eligible stopped containers) and `update` (rebuilds defined containers with rollback on failure). |
| `miniupnpd-nftables` with NAT loopback | miniupnpd has no hairpin support. `after-installing-feed.sh` patches out the `iif` match on its DNAT rules and adds a guard, and `files/usr/share/nftables.d/` supplies the return-path SNAT. |
| `luci-theme-footstrap`, no bootstrap | Dropping bootstrap needs both a feed patch (it is a hard dependency of `luci-light`) and a uci-default to fix `mediaurlbase`. |
| `f2fsck` + `fstrim` compiled in | The deployed router carries a separate f2fs data partition for podman's graphroot. This repo does not create that partition, but the image has to supply the two binaries, since neither is a busybox applet here and an apk-installed copy would not survive sysupgrade. |
| Software flow offload on, hardware off | The NICs have no hardware flowtable. On a PPPoE uplink a uci-default trims the physical WAN device out of the flowtable, so ingress shaping and offload can coexist. |
| `nlbwmon` deselected | Offloaded flows stop updating conntrack counters, so its per-host totals would be arbitrarily low. |
| OTA via `easyupdate.sh` | `/usr/bin/easyupdate.sh -c` checks the newest GitHub release, `-u` downloads, sha256-verifies and flashes it. Release assets are fetched via github.com first and a list of mirrors as fallback. A commented weekly cron entry is shipped in `/etc/crontabs/root`. |

`files/etc/uci-defaults/` also lands timezone/NTP, the LAN domain, packet
steering, fullcone NAT, UPnP parameters and an apk mirror. Some settings are
filled only when missing or still at their factory values; others, including
flow offload and packet steering, are overwritten on each flash even though `/etc/config/` is on sysupgrade's keep list.

## Building it

1. Fork this repository.
2. Adjust `.config` (packages and partition sizes),
   `config-6.18` (kernel symbols), and `files/` (the rootfs overlay).
3. Run the **Build ImmortalWrt** workflow from the Actions tab.

Inputs worth knowing:

| Input | Default | Notes |
| --- | --- | --- |
| `build_goldmont-plus`, `build_tigerlake` | `true`, `true` | Select the J4125 v2 and Tiger Lake v4 builds independently; at least one is required. |
| `branch` | `master` | ImmortalWrt's rolling branch. `latest` resolves the newest `openwrt-YY.MM` stable branch instead. |
| `nocache` | `false` | Uses run- and attempt-specific keys and disables the `dl` fallback, so toolchain/ccache/dl genuinely miss, including on a rerun. Try this first when a result looks stale. |
| `ssh` | `false` | Opens an upterm session on the runner for interactive debugging. |
| `release` | `false` | Publishes both successful variants together as a prerelease; requires both build targets to be selected. |
| `artifact` | `true` | Uploads a separate firmware artifact for each variant. Also required internally when publishing a release. |
| `bindir` | `false` | Uploads the whole `bin/` tree plus packaged kmod/package archives. |
| `repo`, `name`, `config`, `kernel_config`, `feeds_conf` | -- | Point the build at a different source tree or a different set of config files. |

Each run resolves the upstream source commit once and builds the selected variants;
the default builds both in parallel when two runners are available. Each uses all available runner cores;
queue time, cold caches and GitHub's concurrency limit affect elapsed time. The
variants isolate toolchain and compiler caches, but share a weekly download
cache snapshot. The build log reports per-compile ccache statistics. Caches
compete for the repository's available quota, so eviction can cause cold builds.
Each artifact includes its image, checksum, final configuration and
build information. The v4 artifact is named `ImmortalWrt_tigerlake-x86-64_<version>`;
its build still uses the `x86-64-v4` instruction set baseline. Release publication checks that both builds succeeded and
that their feed revisions agree; it then packages both images with one checksum
file. Failed builds retain separate logs for seven days. The `intel` name marks
this project's variant; the x86-64 ISA levels are not exclusive to Intel CPUs.

**OTA migration:** existing images run an updater that cannot distinguish the
variants. New dual-variant releases are therefore prereleases and do not become
GitHub's `latest` release automatically. Disable any existing automatic updater,
verify CPU compatibility and each downloaded image's checksum, and manually
flash the matching image on every device. After confirming that every device
runs the new variant-aware updater, promote a complete prerelease to a regular
release. Until then, do not expose a dual-variant release as `latest`. Release
cleanup is disabled so it cannot evict the latest legacy release during migration.
The workflow continues to create prereleases after promotion; switch it to
regular releases only after migration is complete. The new updater refuses
missing, unknown, ambiguous or mismatched variants.

`update-checker.yml` watches upstream and dispatches both builds when it moves;
`lint.yml` runs `actionlint`, `shellcheck` and the regression tests.

## Repository layout

| Path | Feeds into |
| --- | --- |
| `.github/workflows/build-immortalwrt.yml` | The build itself: clone, cache, patch, `make`, publish. |
| `.github/workflows/update-checker.yml` | Watches upstream and dispatches a build on new commits. |
| `.github/workflows/lint.yml` | actionlint + shellcheck on this repo. |
| `.config` | The full OpenWrt build config: target, image format, package selection. |
| `configs/cpu/` | Per-variant CPU optimization settings applied to the common config. |
| `config-6.18` | Kernel fragment. Copied into the *subtarget* directory and renamed to the source tree's actual kernel version -- it replaces upstream's subtarget config rather than layering onto it. |
| `files/` | Copied into the image as-is: uci-defaults, sysctl, hotplug scripts, nftables snippets, `easyupdate.sh`, `podman-stack`. |
| `before-installing-feed.sh` | Runs in the cloned tree before `feeds update`: edits `feeds.conf.default`. |
| `after-installing-feed.sh` | Runs after `feeds install`: patches packages and build settings, including PPPoE multiqueue, qosify, miniupnpd, the LuCI theme, and image partition alignment; clones `luci-app-podman`. |
| `AGENTS.md` | Project guidance and links to detailed build and runtime notes under `docs/`. |

Both feed scripts run with `openwrt/` as their working directory, so their paths
are relative to the upstream tree, not to this repo.

## After flashing

- **podman storage is not configured by this repo.** `/etc/containers/storage.conf`,
  `containers.conf` and the network definition have to be written by hand, and
  the graphroot pointed at persistent non-rootfs storage before pulling any
  image -- the rootfs partition is small. If you put it on a mounted data disk,
  read the note in [runtime constraints](docs/runtime-constraints.md) about rc.d ordering
  first: podman starts before the mount is ready and fails in ways that look like nothing
  is wrong.
- **Bandwidth values are per-line.** qosify ships disabled with no rate set, and
  the speed UPnP advertises is likewise left empty. Measure the line, then fill
  them in.
- **`/etc/podman-stack.d/` ships empty** (README only), so `podman-stack update`
  does nothing until container definitions are written there. `watchdog` needs no
  definitions: it uses Podman restart policies and manual-stop state to decide
  whether to recover stopped containers. See `files/etc/podman-stack.d/README`.
- Other deliberate non-defaults: ULA, SSH port and auth, whether UPnP is enabled,
  dae's node configuration, any `/mnt` mount, and bypass access to an ONT's
  management page on a PPPoE uplink (that last one has a worked example in
  [factory defaults](docs/factory-defaults.md)).

## Before changing anything

Read [`AGENTS.md`](AGENTS.md) and its linked notes. They document constraints that are
not visible from the file you would be editing -- toolchain caching, the prebuilt LLVM-BPF
fetch ordering, why the kernel fragment must land in the subtarget directory, the
OTA version contract with routers already in the field, and the interactions
between flow offload, qosify and dae. Several of them fail silently.

## UPnP STUN and filtered NAT

The nftables build uses a dedicated fw4 input set for miniupnpd's temporary
STUN UDP sockets. Entries expire after 60 seconds even if the daemon crashes;
normal port-forwarding rules are not used for input. Firewall reload during a
probe can interrupt it; restart miniupnpd to retry. The STUN server must support
RFC 5780 filtering tests.

In LuCI's UPnP advanced settings, **Allow mappings when STUN detects filtering**
is off by default and only takes effect with STUN enabled. It emits
`ext_perform_stun=allow-filtered` instead of `yes`, allowing mapping requests
even when the probe reports filtering. It does not create an upstream mapping or
make an otherwise unreachable port reachable. Custom miniupnpd configuration
files must set `ext_perform_stun` themselves.

Firmware build and router tests remain outstanding; see
[the STUN status](docs/upnp-stun-status.md) for details.

## Credits

- [P3TERX/Actions-OpenWrt](https://github.com/P3TERX/Actions-OpenWrt)
- [GitHub Actions](https://github.com/features/actions)
- [ImmortalWrt](https://github.com/immortalwrt/immortalwrt)
- [sundaqiang/openwrt-packages](https://github.com/sundaqiang/openwrt-packages/tree/master/luci-app-easyupdate)
- [kenzok8/openwrt-daede](https://github.com/kenzok8/openwrt-daede)
- [softprops/action-gh-release](https://github.com/softprops/action-gh-release)
- [owenthereal/action-upterm](https://github.com/owenthereal/action-upterm)
- [peter-evans/repository-dispatch](https://github.com/peter-evans/repository-dispatch)
- [ophub/delete-releases-workflows](https://github.com/ophub/delete-releases-workflows)

## License

[MIT](https://github.com/uJZk/Actions-ImmortalWrt/blob/main/LICENSE) © [**uJZk**](https://github.com/uJZk)
