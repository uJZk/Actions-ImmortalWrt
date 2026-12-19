#!/usr/bin/env python3
"""Check that essential kernel options and OpenWrt overrides survive Kconfig."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('kernel_verify', ROOT / 'scripts/verify-kernel-config.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class KernelConfigVerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name)
        self.path = path
        self.kernel = path / 'kernel.config'
        self.openwrt = path / 'openwrt.config'
        self.openwrt.write_text('CONFIG_KERNEL_NR_CPUS=512\nCONFIG_KERNEL_PREEMPT_NONE=y\n')
        lines = [f'{name}={value}' for name, value in module.ENABLED.items()]
        lines += [f'# {name} is not set' for name in module.DISABLED]
        lines += ['CONFIG_NR_CPUS=512', 'CONFIG_PREEMPT_NONE=y']
        self.good = '\n'.join(lines) + '\n'
        self.kernel.write_text(self.good)

    def test_valid_config_and_missing_disabled_symbols(self):
        module.verify(self.kernel, self.openwrt)
        self.kernel.write_text('\n'.join(line for line in self.good.splitlines()
                                          if not line.startswith('# CONFIG_')) + '\n')
        module.verify(self.kernel, self.openwrt)

    def test_rejects_disabled_required_features(self):
        for name in module.ENABLED:
            with self.subTest(name=name):
                self.kernel.write_text(self.good.replace(f'{name}={module.ENABLED[name]}', f'# {name} is not set'))
                with self.assertRaisesRegex(ValueError, name):
                    module.verify(self.kernel, self.openwrt)

    def test_rejects_guest_driver_compression_cpu_and_preempt_changes(self):
        changes = [('# CONFIG_HYPERV is not set', 'CONFIG_HYPERV=y'),
                   ('# CONFIG_VIRTIO_PCI is not set', 'CONFIG_VIRTIO_PCI=m'),
                   ('# CONFIG_XEN is not set', 'CONFIG_XEN=y'),
                   ('# CONFIG_XEN_FBDEV_FRONTEND is not set', 'CONFIG_XEN_FBDEV_FRONTEND=y'),
                   ('# CONFIG_VMWARE_VMCI is not set', 'CONFIG_VMWARE_VMCI=m'),
                   ('# CONFIG_VMWARE_PVSCSI is not set', 'CONFIG_VMWARE_PVSCSI=y'),
                   ('# CONFIG_VMXNET3 is not set', 'CONFIG_VMXNET3=y'),
                   ('# CONFIG_F2FS_FS_COMPRESSION is not set', 'CONFIG_F2FS_FS_COMPRESSION=y'),
                   ('CONFIG_NR_CPUS=512', 'CONFIG_NR_CPUS=4'),
                   ('CONFIG_PREEMPT_NONE=y', '# CONFIG_PREEMPT_NONE is not set')]
        for old, new in changes:
            with self.subTest(change=new):
                self.kernel.write_text(self.good.replace(old, new))
                with self.assertRaises(ValueError):
                    module.verify(self.kernel, self.openwrt)

    def test_cli_finds_exactly_one_compiled_kernel_config(self):
        kernel_dir = self.path / 'build_dir/target-x86_64_musl/linux-x86_64/linux-6.18.67'
        kernel_dir.mkdir(parents=True)
        (kernel_dir / '.config').write_text(self.good)
        command = [sys.executable, str(ROOT / 'scripts/verify-kernel-config.py'),
                   '--build-root', str(self.path), '--openwrt-config', str(self.openwrt)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        other = self.path / 'build_dir/target-x86_64_musl/linux-x86_64/linux-6.18.68'
        other.mkdir()
        (other / '.config').write_text(self.good)
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('found 2', result.stderr)


if __name__ == '__main__':
    unittest.main()
