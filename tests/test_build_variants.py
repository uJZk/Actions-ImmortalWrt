#!/usr/bin/env python3
"""Offline checks for release aggregation and x86 image selection."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent.parent
VARIANTS = ('goldmont-plus-x86-64', 'tigerlake-x86-64')
VERSION = '202612170814_123abcd'


class BuildVariantTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        workflow = (ROOT / '.github/workflows/build-immortalwrt.yml').read_text()
        self.release_script = (ROOT / 'scripts/assemble-release.sh').read_text()
        block = workflow.split('    - name: Organize firmware artifact\n', 1)[1].split('    - name: Upload firmware artifact\n', 1)[0]
        self.assertIn('      shell: bash\n', block)
        self.organize_script = textwrap.dedent(block.split('      run: |\n', 1)[1])
        for variant in VARIANTS:
            directory = self.work / 'firmware' / f'ImmortalWrt_{variant}_{VERSION}'
            directory.mkdir(parents=True)
            name = f'immortalwrt-{variant}-combined-efi.img.gz'
            contents = variant.encode()
            (directory / name).write_bytes(contents)
            (directory / 'sha256sums').write_text(f'{hashlib.sha256(contents).hexdigest()}  {name}\n')
            for name, value in {'feeds.buildinfo': 'feed-revision', 'version.buildinfo': 'source-version',
                                'luci-app-podman.commit': 'podman-revision', 'config.buildinfo': variant,
                                'build.config': variant, 'generic.manifest': variant}.items():
                (directory / name).write_text(value + '\n')

    def run_publish(self):
        return subprocess.run(['bash', '-e', '-o', 'pipefail'], input=self.release_script,
                              cwd=self.work, text=True, capture_output=True,
                              env={**os.environ, 'BUILD_TIME': '202612170814', 'BUILD_NUMBER': '123abcd'})

    def test_release_contains_both_images_and_checksums(self):
        result = self.run_publish()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        checksums = (self.work / 'release/sha256sums').read_text()
        for variant in VARIANTS:
            name = f'immortalwrt-{variant}-combined-efi.img.gz'
            self.assertTrue((self.work / 'release' / name).is_file())
            self.assertIn(name, checksums)
            self.assertTrue((self.work / 'release' / f'config-{variant}.full').is_file())
        subprocess.run(['sha256sum', '-c', 'sha256sums'], cwd=self.work / 'release', check=True, capture_output=True)

    def test_inflight_release_requires_matching_artifact_versions(self):
        bridge = (ROOT / '.github/workflows/publish-inflight-build.yml').read_text()
        block = bridge.split('    - name: Identify matching build version\n', 1)[1].split('    - name: Verify and assemble release\n', 1)[0]
        script = textwrap.dedent(block.split('      run: |\n', 1)[1])
        output, envfile = self.work / 'output', self.work / 'env'
        env = {**os.environ, 'GITHUB_OUTPUT': str(output), 'GITHUB_ENV': str(envfile)}
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=script, cwd=self.work,
                                text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('version=' + VERSION, output.read_text())
        self.assertIn('BUILD_TIME=202612170814', envfile.read_text())
        path = self.work / 'firmware' / f'ImmortalWrt_tigerlake-x86-64_{VERSION}'
        path.rename(path.with_name('ImmortalWrt_tigerlake-x86-64_202612180814_123abcd'))
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=script, cwd=self.work,
                                text=True, capture_output=True, env=env)
        self.assertNotEqual(result.returncode, 0)

    def test_missing_image_or_different_feed_refuses_release(self):
        for kind in ('missing', 'feed', 'podman', 'bad_checksum'):
            with self.subTest(kind=kind):
                directory = self.work / 'firmware' / f'ImmortalWrt_tigerlake-x86-64_{VERSION}'
                target = {'missing': 'immortalwrt-tigerlake-x86-64-combined-efi.img.gz',
                          'feed': 'feeds.buildinfo', 'podman': 'luci-app-podman.commit',
                          'bad_checksum': 'sha256sums'}[kind]
                path = directory / target
                original = path.read_bytes()
                if kind == 'missing':
                    path.unlink()
                else:
                    path.write_text('wrong\n')
                result = self.run_publish()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                path.write_bytes(original)
                shutil.rmtree(self.work / 'release')

    def test_standalone_rootfs_rule_is_disabled_idempotently(self):
        source = (ROOT / 'after-installing-feed.sh').read_text()
        snippet = source.split('# The combined EFI image uses', 1)[1].split('# luci-app-qbittorrent', 1)[0]
        snippet = '# The combined EFI image uses' + snippet
        image = self.work / 'Makefile'
        image.write_text('  IMAGES-y := rootfs.img.gz\n  IMAGES-y := rootfs.img\n  IMAGES-$(CONFIG_GRUB_EFI_IMAGES) += combined-efi.img.gz\n')
        for _ in range(2):
            result = subprocess.run(['bash', '-e', '-c', snippet], env={'img': str(image)},
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = image.read_text()
        self.assertEqual(result.count('standalone rootfs disabled'), 2)
        self.assertIn('combined-efi.img.gz', result)

    def test_organized_artifact_has_named_image_and_metadata(self):
        tree = self.work / 'openwrt'
        target = tree / 'bin/targets/x86/64'
        target.mkdir(parents=True)
        (target / 'immortalwrt-x86-64-generic-erofs-combined-efi.img.gz').write_bytes(b'image')
        for name in ('config.buildinfo', 'feeds.buildinfo', 'version.buildinfo', 'generic.manifest'):
            (target / name).write_text(name)
        (tree / '.config').write_text('final config')
        package = tree / 'package/luci-app-podman'
        package.mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(package)], check=True)
        subprocess.run(['git', '-C', str(package), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                        'commit', '-q', '--allow-empty', '-m', 'test'], check=True)
        output = self.work / 'outputs'
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=self.organize_script,
                                cwd=self.work, text=True, capture_output=True,
                                env={**os.environ, 'GITHUB_WORKSPACE': str(self.work),
                                     'GITHUB_OUTPUT': str(output), 'FIRMWARE_VARIANT': VARIANTS[0]})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        artifact = self.work / 'firmware'
        for name in ('immortalwrt-goldmont-plus-x86-64-combined-efi.img.gz', 'sha256sums', 'build.config',
                     'config.buildinfo', 'feeds.buildinfo', 'version.buildinfo', 'generic.manifest',
                     'luci-app-podman.commit'):
            self.assertTrue((artifact / name).is_file(), name)
        subprocess.run(['sha256sum', '-c', 'sha256sums'], cwd=artifact, check=True, capture_output=True)


if __name__ == '__main__':
    unittest.main()
