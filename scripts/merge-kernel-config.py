#!/usr/bin/env python3
"""Apply a validated project fragment on top of an upstream kernel config."""
import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ASSIGNMENT = re.compile(r'^(CONFIG_[A-Za-z0-9_]+)=(.+)$')
DISABLED = re.compile(r'^# (CONFIG_[A-Za-z0-9_]+) is not set$')


def symbols(text, *, fragment=False):
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        match = ASSIGNMENT.fullmatch(line)
        if match:
            name, value = match.groups()
        else:
            match = DISABLED.fullmatch(line)
            if match:
                name, value = match.group(1), 'n'
            elif line.startswith('# CONFIG_'):
                raise ValueError(f'malformed disabled config line {number}: {line!r}')
            elif not line.strip() or line.lstrip().startswith('#'):
                continue
            else:
                raise ValueError(f'unrecognized config line {number}: {line!r}')
        if fragment and name in result:
            raise ValueError(f'duplicate fragment symbol: {name}')
        result[name] = value
    if fragment and not result:
        raise ValueError('kernel fragment contains no config symbols')
    return result


def merge(tool, base, fragment):
    base = Path(base)
    fragment = Path(fragment)
    original = base.read_text()
    changes = symbols(fragment.read_text(), fragment=True)
    expected = symbols(original)
    expected.update(changes)
    result = subprocess.run([str(tool), '+', str(base), str(fragment)],
                            check=True, capture_output=True, text=True)
    if result.stderr:
        raise ValueError(f'OpenWrt kconfig merger reported an error: {result.stderr.strip()}')
    actual = symbols(result.stdout)
    if actual != expected:
        different = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
        raise ValueError(f'OpenWrt kconfig merge changed unexpected symbols: {", ".join(different[:10])}')
    fd, name = tempfile.mkstemp(prefix='.kernel-config-', dir=base.parent)
    try:
        with os.fdopen(fd, 'w') as out:
            out.write(result.stdout)
        os.chmod(name, stat.S_IMODE(base.stat().st_mode))
        os.replace(name, base)
    finally:
        Path(name).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool', required=True, help='OpenWrt scripts/kconfig.pl')
    parser.add_argument('--base', required=True, help='upstream subtarget kernel config to update')
    parser.add_argument('--fragment', required=True, help='project kernel fragment')
    args = parser.parse_args()
    try:
        merge(args.tool, args.base, args.fragment)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'::error::kernel config merge failed: {exc}')


if __name__ == '__main__':
    main()
