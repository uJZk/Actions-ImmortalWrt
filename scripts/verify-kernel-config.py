#!/usr/bin/env python3
"""Verify project-critical settings in the compiled kernel configuration."""
import argparse
from pathlib import Path
import re
import sys

ENABLED = {
    'CONFIG_CPU_SUP_INTEL': 'y',
    'CONFIG_INTEL_IDLE': 'y',
    'CONFIG_X86_INTEL_PSTATE': 'y',
    'CONFIG_CPU_FREQ_DEFAULT_GOV_PERFORMANCE': 'y',
    'CONFIG_RPS': 'y',
    'CONFIG_RFS_ACCEL': 'y',
    'CONFIG_XPS': 'y',
    'CONFIG_NET_FLOW_LIMIT': 'y',
    'CONFIG_HZ': '1000',
    'CONFIG_DEFAULT_TCP_CONG': '"bbr"',
}
DISABLED = (
    'CONFIG_X86_NATIVE_CPU', 'CONFIG_HYPERV', 'CONFIG_HYPERV_NET', 'CONFIG_HYPERV_STORAGE',
    'CONFIG_HYPERV_UTILS', 'CONFIG_HID_HYPERV_MOUSE', 'CONFIG_VIRTIO', 'CONFIG_VIRTIO_PCI',
    'CONFIG_VIRTIO_MMIO', 'CONFIG_VIRTIO_NET', 'CONFIG_VIRTIO_BLK', 'CONFIG_VIRTIO_BALLOON',
    'CONFIG_VIRTIO_CONSOLE', 'CONFIG_DRM_VIRTIO_GPU', 'CONFIG_SCSI_VIRTIO',
    'CONFIG_F2FS_FS_COMPRESSION', 'CONFIG_CPU_FREQ_DEFAULT_GOV_SCHEDUTIL',
    'CONFIG_XEN', 'CONFIG_XEN_FBDEV_FRONTEND',
    'CONFIG_VMWARE_BALLOON', 'CONFIG_VMWARE_PVSCSI', 'CONFIG_VMWARE_VMCI',
    'CONFIG_VMWARE_VMCI_VSOCKETS', 'CONFIG_VMXNET3', 'CONFIG_PTP_1588_CLOCK_VMW',
)
PREEMPT = ('NONE', 'VOLUNTARY', 'RT', '')


def read_config(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        assignment = re.fullmatch(r'(CONFIG_[A-Za-z0-9_]+)=(.+)', line)
        disabled = re.fullmatch(r'# (CONFIG_[A-Za-z0-9_]+) is not set', line)
        if assignment:
            result[assignment.group(1)] = assignment.group(2)
        elif disabled:
            result[disabled.group(1)] = 'n'
    return result


def verify(kernel_path, openwrt_path):
    kernel = read_config(kernel_path)
    openwrt = read_config(openwrt_path)
    errors = []
    for name, expected in ENABLED.items():
        if kernel.get(name) != expected:
            errors.append(f'{name}: expected {expected}, got {kernel.get(name, "missing")}')
    for name in DISABLED:
        if kernel.get(name, 'n') != 'n':
            errors.append(f'{name}: expected disabled, got {kernel[name]}')
    cpus = openwrt.get('CONFIG_KERNEL_NR_CPUS')
    if not cpus or kernel.get('CONFIG_NR_CPUS') != cpus:
        errors.append(f'CONFIG_NR_CPUS: expected {cpus or "an OpenWrt value"}, got {kernel.get("CONFIG_NR_CPUS", "missing")}')
    preempt = [suffix for suffix in PREEMPT if openwrt.get('CONFIG_KERNEL_PREEMPT' + ('_' + suffix if suffix else '')) == 'y']
    if len(preempt) != 1:
        errors.append('expected exactly one OpenWrt preemption mode')
    else:
        name = 'CONFIG_PREEMPT' + ('_' + preempt[0] if preempt[0] else '')
        if kernel.get(name) != 'y':
            errors.append(f'{name}: expected y, got {kernel.get(name, "missing")}')
    if errors:
        raise ValueError('; '.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', required=True)
    parser.add_argument('--openwrt-config', required=True)
    args = parser.parse_args()
    try:
        matches = list(Path(args.build_root).glob('build_dir/target-*/linux-*/linux-*/.config'))
        if len(matches) != 1:
            raise ValueError(f'expected one generated kernel config, found {len(matches)}')
        verify(matches[0], args.openwrt_config)
        print(f'Kernel config verified: {matches[0]}')
    except (OSError, ValueError) as exc:
        sys.exit(f'::error::kernel config verification failed: {exc}')


if __name__ == '__main__':
    main()
