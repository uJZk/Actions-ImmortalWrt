#!/usr/bin/env python3
"""Patch qosify's package and LuCI feed from the OpenWrt build tree."""
from pathlib import Path
import shutil
import sys

REPO = Path(__file__).resolve().parent.parent


def replace(path, pairs):
    text = path.read_text()
    for old, new in pairs:
        if old in text and text.count(old) == 1:
            text = text.replace(old, new, 1)
        elif new and new in text and text.count(new) == 1:
            continue
        else:
            raise ValueError(f'{path}: expected unique upstream text: {old!r}')
    path.write_text(text)


def main():
    package = Path('package/network/config/qosify')
    luci = Path('feeds/luci/applications/luci-app-qosify')
    for config in (package / 'files/qosify.conf', luci / 'root/usr/share/qosify-luci/qosify'):
        replace(config, [('\toption multiqueue 0\n', '\toption multiqueue 1\n')])
        text = config.read_text()
        if '\toption autorate_ingress 0\n' in text:
            config.write_text(text.replace('\toption autorate_ingress 0\n', '', 1))
        elif 'autorate_ingress' in text:
            raise ValueError(f'{config}: unexpected autorate_ingress default')
    init = package / 'files/qosify.init'
    text = init.read_text()
    option = '\tadd_option boolean autorate_ingress\n'
    if option in text:
        init.write_text(text.replace(option, '', 1))
    elif 'autorate_ingress' in text:
        raise ValueError(f'{init}: unexpected autorate_ingress handler')
    js = luci / 'htdocs/luci-static/resources/view/qosify/main.js'
    text = js.read_text()
    lines = [
        "\tautorate_ingress:_('Enable CAKE automatic rate estimation for ingress'),\n",
        '\t\tautorate:numBool(s.autorate_ingress,false),\n',
        "\t\t\t\t[_('Automatic download rate'),[chk('autorate',numBool(w.autorate_ingress,false)),desc(OPT_DESC.autorate_ingress)]],\n",
        "\t\tthis.qaSelect(qadIf,'autorate_ingress',['0','1']);\n",
        "\t\t\tautorate_ingress:chk('autorate')?'1':'0',\n",
    ]
    marker = '// autorate_ingress is disabled by the firmware build\n'
    patched = marker in text
    for line in lines:
        count = text.count(line)
        if not patched and count == 1:
            text = text.replace(line, '')
        elif not patched or count:
            raise ValueError(f'{js}: unexpected GUI control: {line!r}')
    text = text.replace('host_isolate/autorate_ingress/multiqueue', 'host_isolate/multiqueue')
    text = text.replace("'host_isolate','autorate_ingress','multiqueue'", "'host_isolate','multiqueue'")
    text = text.replace('host_isolate 1, autorate_ingress 0, multiqueue 0.', 'host_isolate 1, multiqueue 0.')
    if patched:
        text = text.replace(marker, '', 1)
    if 'autorate' in text:
        raise ValueError(f'{js}: unexpected autorate reference')
    js.write_text(marker + text)
    target = package / 'patches/100-disable-autorate-ingress.patch'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / 'patches/qosify/100-disable-autorate-ingress.patch', target)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f'::error::qosify patch failed: {exc}')
