#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the complete shell loop with a synthetic clock, filesystem and reboot."""
from pathlib import Path
import subprocess
import tempfile
import shutil
import sys

source = (Path(__file__).resolve().parents[1] / 'runtime/usr/libexec/e80-stall').read_text()
assert source.count('/sbin/reboot') == 1
assert 'unbind' not in source and 'ubus ' not in source
shell = ['busybox', 'sh'] if shutil.which('busybox') else ['sh']


def run(case, trace, start=1000):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        def put(name, value):
            p = base / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(value + '\n')
        pci = 'sys/bus/pci/devices/0001:01:00.0'
        net = 'sys/class/net/phy1-ap0'
        phy = 'sys/kernel/debug/ieee80211/phy1/mt76'
        (base / pci / 'net/phy1-ap0').mkdir(parents=True)
        driver = base / 'sys/bus/pci/drivers/mt7615e'
        driver.mkdir(parents=True)
        (base / pci / 'driver').symlink_to(driver)
        radio = base / 'sys/class/ieee80211/phy1'
        radio.mkdir(parents=True)
        (radio / 'device').symlink_to(base / pci)
        put(pci+'/vendor', '0x14c3')
        put(pci+'/device', '0x7603' if case == 'wrong' else '0x7663')
        put(net+'/operstate', 'up')
        put(net+'/ifindex', '10')
        put(net+'/statistics/rx_packets', '345')
        put('tmp/sysinfo/board_name', 'iskratel,innbox-e80')
        put(phy+'/xmit-queues', '2 | 147 | 147 | 0 |' if case != 'idle' else '2 | 0 | 0 | 0 |')
        put(phy+'/rx-queues', '0 | 511 | 0 | 1 |\n1 | 511 | 511 | 0 |')
        if case == 'malformed':
            put(phy+'/rx-queues', '0 | 511 | X | 1 |\n1 | 511 | 511 | 0 |')
        (base / 'var/run').mkdir(parents=True)
        put('proc/interrupts', '11: 1123 MSI mt7615e')
        if case != 'passive':
            put('etc/e80-stall.once', 'reboot-once')
        if case == 'upgrade':
            put('tmp/sysupgrade', '1')
        put('trace', trace)
        script = source.replace('/sbin/reboot', 'echo reboot >> actions')
        for prefix in ('/sys/', '/etc/', '/tmp/', '/proc/', '/var/'):
            script = script.replace(prefix, 'ROOT'+prefix[1:])
        script = script.replace('ROOT', tmp+'/')
        mocks = '''
logger() { echo "$*" >> events; }
pidof() { return 1; }
sync() { :; }
uci() {
    case "$*" in
        changes) if [ "$scenario" = dirty ]; then echo pending; fi;;
        *band) echo 5g;;
        *show*) echo wireless.radio1=wifi-device; if [ "$scenario" = disabled ]; then echo "wireless.radio1.disabled='1'"; fi;;
    esac
}
dmesg() { awk -v end="$clock" 'substr($1,2)+0<=end' trace; }
sleep() {
    i=$((i+1)); [ "$i" -le 6 ] || return 1
    clock=$((clock+30)); echo "$clock.50 0" > proc/uptime
    if [ "$scenario" = progress ]; then echo "$i" > sys/class/net/phy1-ap0/statistics/rx_packets; fi
    if [ "$scenario" = drain ]; then echo "2 | 147 | 147 | $i |" > sys/kernel/debug/ieee80211/phy1/mt76/xmit-queues; fi
}
i=0
'''
        put('watch', f'clock={start-30}\nscenario={case}\n'+mocks+script)
        def invoke():
            subprocess.run(shell+['watch', '--watch'], cwd=base, check=True, timeout=5)
        invoke()
        if case in ('wedged', 'replay'):
            assert (base/'actions').read_text() == 'reboot\n'
            assert not (base/'etc/e80-stall.once').exists()
            (base/'var/run/e80-stall-fired').rmdir()
            invoke()
            assert (base/'actions').read_text() == 'reboot\n'
        else:
            assert not (base/'actions').exists(), case
            assert (base/'events').exists() == (case in ('passive', 'upgrade', 'dirty', 'disabled')), case
            if case == 'passive':
                assert 'irq=1123' in (base/'var/run/e80-stall.last').read_text()
        print('PASS', case)


def log(t):
    return f'[{t}.123456] mt7615e 0001:01:00.0: Message 000049ed (seq 3) timeout'


series = '\n'.join(log(t) for t in range(900, 1180, 20))
for name in ('passive', 'wedged', 'wrong', 'malformed', 'upgrade', 'dirty', 'disabled', 'progress', 'drain', 'idle'):
    run(name, series)
run('one', log(995))
run('duplicate', (log(999)+'\n')*10)
run('stale', series, 2000)
run('other', series.replace('0001:01', '0000:01'))
run('quiet', '\n'.join(log(t) for t in range(920, 1001, 20)))
if len(sys.argv) == 3:
    run('replay', Path(sys.argv[1]).read_text(), int(sys.argv[2]))
