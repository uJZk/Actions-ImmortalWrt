# Build verification


There is no local build. The verification loop is running the workflow under
[`act`](https://github.com/nektos/act), which is not installed here -- run it via the
[`efrecon/act`](https://hub.docker.com/r/efrecon/act) image on podman, pointed at the
podman socket. In this unprivileged-LXC environment podman's default systemd cgroup manager
makes `crun` fail with `sd-bus call: ... Input/output error`, so the run needs
`--cgroup-manager=cgroupfs --cgroups=disabled`. `-P ubuntu-latest=...` is required too:
without it act prompts for a runner image size and fails with EOF, since there is no TTY.

```bash
podman run --rm \
  --network=host \
  --cgroup-manager=cgroupfs \
  --cgroups=disabled \
  -v "$(pwd)":"$(pwd)":Z \
  -v "$XDG_RUNTIME_DIR/podman/podman.sock":/var/run/docker.sock \
  -w "$(pwd)" \
  docker.io/efrecon/act:latest \
  workflow_dispatch -W .github/workflows/build-immortalwrt.yml \
  -P ubuntu-latest=ghcr.io/catthehacker/ubuntu:act-latest
```

Lint first -- it catches YAML and shell mistakes in seconds instead of after a long build:

```bash
SHELLCHECK_OPTS="-e SC2086,SC2046,SC2206,SC2128,SC2178,SC2154" actionlint
shellcheck -S warning before-installing-feed.sh after-installing-feed.sh \
  files/usr/bin/easyupdate.sh files/usr/bin/podman-stack files/usr/libexec/arm-xps-flowlimit \
  files/etc/hotplug.d/net/20-rps-xps files/etc/hotplug.d/iface/20-rps-xps \
  files/etc/uci-defaults/9*
```

`actionlint` extracts each `run:` block to a temp dir and so never reads `.shellcheckrc` --
its exclusions must be passed via `SHELLCHECK_OPTS`, and the two lists have to be kept in
sync (see `.github/workflows/lint.yml`).

## Kernel fragment migration

The migration from the full `config-6.18` replacement to a fragment was checked against
ImmortalWrt commit `78eb1c4aeb24ef3f48676a682255beb7fa31bc8b` and its Linux `6.18.67`.
With the same installed feed/package metadata, OpenWrt `make defconfig` generated the same
configuration before and after the initial migration for each CPU variant. For both variants, the
generic/board/subtarget merge, `CONFIG_KERNEL_*` and package overrides, initramfs handling,
and patched Linux `olddefconfig` yielded the same 4,347 final kernel settings. The host
compiler was Debian GCC 14.2; this comparison did not compile or boot firmware. The test
environment lacked `pahole`, so BTF and dependent options such as `SCHED_CLASS_EXT` were
disabled during this comparison. It does not verify those options in the CI environment.
The fragment subsequently disabled Xen guest support and VMware guest drivers, so those
settings now intentionally differ from the compared baseline.

The fragment explicitly retains intended overrides, including disabled Hyper-V and virtio
transports, disabled F2FS compression, and RPS/RFS/XPS and flow-limit support. OpenWrt's
normalized prior defaults `CONFIG_KERNEL_NR_CPUS=512` and `CONFIG_KERNEL_PREEMPT_NONE=y`
are now explicit in `.config`; the old fragment's `CONFIG_NR_CPUS=4` and
`CONFIG_PREEMPT_VOLUNTARY=y` were overwritten by OpenWrt's generated options. The
`CONFIG_GENERIC_CPU` line previously present in the fragment is not recognized by this
Linux Kconfig. The generated kernel has `CONFIG_X86_NATIVE_CPU` disabled.

The comparison validates this particular source and dependency snapshot, not future
upstream revisions. CI also checks critical options in the compiled kernel config, but a
successful firmware build and tests on both devices remain necessary.

When a build result looks stale or inexplicable, re-run with the `nocache` input before
debugging anything else: it suffixes the cache keys with the run ID *and* blanks `dl`'s
`restore-keys`, so all three layers genuinely miss. The `ssh` input opens an upterm session
on the runner for interactive debugging.

