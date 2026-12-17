#!/usr/bin/env python3
"""Offline regression tests for qosify's command filter and UCI migration."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
PATCH = ROOT / 'patches/qosify/100-disable-autorate-ingress.patch'
DEFAULTS = ROOT / 'files/etc/uci-defaults/93-router-defaults'


class QosifyTests(unittest.TestCase):
    def test_final_command_filter(self):
        patch = PATCH.read_text()
        additions = '\n'.join(line[1:] for line in patch.splitlines()
                              if line.startswith('+') and not line.startswith('+++'))
        start = additions.index('static void\nfilter_autorate_option(')
        end = additions.index('\n}\n', start) + len('\n}')
        helper = additions[start:end]
        self.assertIn('+\tfilter_autorate_option(buf);\n \treturn qosify_run_cmd(buf, false);', patch)
        self.assertIn('-\t\t[IFACE_ATTR_AUTORATE_IN] = { "autorate_ingress", BLOBMSG_TYPE_BOOL },', patch)
        harness = r'''
#include <assert.h>
#include <string.h>
''' + helper + r'''
int main(void) {
    char cmd[] = "tc qdisc add dev 'pppoe-wan' root cake_mq bandwidth autorate-ingress ingress wash autorate-ingress nat";
    filter_autorate_option(cmd);
    assert(!strstr(cmd, "autorate-ingress"));
    assert(strstr(cmd, "tc qdisc add dev 'pppoe-wan' root cake_mq bandwidth"));
    assert(strstr(cmd, "ingress wash") && strstr(cmd, "nat"));
    char boundary[] = "autorate-ingress noautorate-ingress autorate-ingressx autorate-ingress";
    filter_autorate_option(boundary);
    assert(strspn(boundary, " ") == 17);
    assert(strstr(boundary, "noautorate-ingress autorate-ingressx"));
    assert(!strcmp(boundary + strlen(boundary) - 16, "                "));
    char exact[] = "autorate-ingress";
    filter_autorate_option(exact);
    assert(!strcmp(exact, "                "));
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / 'filter.c'
            binary = Path(td) / 'filter'
            source.write_text(harness)
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', str(source), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_upgrade_cleans_only_interface_and_device_options(self):
        script = DEFAULTS.read_text()
        start = script.index('# Remove obsolete keys from all sections')
        end = script.index('qos_oh=38', start)
        block = script[start:end]
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            log = td / 'calls'
            mock = td / 'functions.sh'
            mock.write_text('''
config_load() { [ "$1" = qosify ] || exit 1; }
config_foreach() {
    case "$2" in
        interface) "$1" wan; "$1" cfg0123;;
        device) "$1" cfg0456; "$1" dev_named;;
        *) exit 1;;
    esac
}
uci() {
    printf '%s\\n' "$*" >> "$CALL_LOG"
    # A missing option should not stop migration of later sections.
    case "$*" in *cfg0123*) return 1;; esac
}
''')
            self.assertEqual(block.count('. /lib/functions.sh'), 1)
            block = block.replace('. /lib/functions.sh', '. "$MOCK_FUNCTIONS"')
            subprocess.run(['sh', '-eu', '-c', block], check=True,
                           env={**os.environ, 'MOCK_FUNCTIONS': str(mock), 'CALL_LOG': str(log)})
            self.assertEqual(log.read_text().splitlines(), [
                '-q delete qosify.wan.autorate_ingress',
                '-q delete qosify.cfg0123.autorate_ingress',
                '-q delete qosify.cfg0456.autorate_ingress',
                '-q delete qosify.dev_named.autorate_ingress',
            ])


if __name__ == '__main__':
    unittest.main()
