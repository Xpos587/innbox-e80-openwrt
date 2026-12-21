#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the complete shell loop with a synthetic clock, filesystem and reboot."""
from pathlib import Path
import os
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
        limited = case.startswith('limited')
        if limited:
            put('proc/mounts', 'ubi /overlay ubifs rw,noatime 0 0')
            put('overlay/e80-stall/allow', 'confirmed-stall-reboot-12h')
            policy = base / 'overlay/e80-stall'
            policy.chmod(0o700)
            (policy/'allow').chmod(0o600)
            if case in ('limited-early','limited-again','limited-cross'): put('overlay/e80-stall/last', 'reserved')
            if case == 'limited-bad': put('overlay/e80-stall/allow', 'wrong')
            if case == 'limited-mode': (policy/'allow').chmod(0o644)
            if case == 'limited-link':
                (policy/'allow').rename(policy/'other')
                (policy/'allow').symlink_to('other')
            if case == 'limited-ro': put('proc/mounts', 'ubi /overlay ubifs ro 0 0')
            if case == 'limited-trial': put('overlay/e80-rx107/once','trial')
            if case == 'limited-spent': (base/'var/run/e80-stall-fired').mkdir()
            if case == 'limited-stale': put('etc/e80-stall.once','invalid')
        elif case != 'passive':
            put('etc/e80-stall.once', 'reboot-once')
        if case == 'upgrade':
            put('tmp/sysupgrade', '1')
        put('trace', trace)
        script = source.replace('/sbin/reboot', 'echo reboot >> actions')
        # Model root ownership without requiring privileges; keep real file modes.
        script = script.replace('$3==0 && $4==0', f'$3=={os.getuid()} && $4=={os.getgid()}')
        script = script.replace('"/overlay"', '"MOUNTPOINT"')
        for prefix in ('/sys/', '/etc/', '/tmp/', '/proc/', '/var/', '/overlay/'):
            script = script.replace(prefix, 'ROOT'+prefix[1:])
        script = script.replace('ROOT', tmp+'/').replace('MOUNTPOINT', '/overlay')
        assert '/sbin/reboot' not in script
        mocks = '''
logger() { echo "$*" >> events; }
pidof() { return 1; }
sync() {
    echo sync >> syncs
    case "$scenario" in
        limited-sync) return 1;;
        limited-race) echo 888 > sys/class/net/phy1-ap0/statistics/rx_packets;;
        limited-disarm) rm overlay/e80-stall/allow;;
        limited-upgrade) touch tmp/sysupgrade;;
    esac
    return 0
}
uci() {
    case "$*" in
        changes) if [ "$scenario" = dirty ]; then echo pending; fi;;
        *band) echo 5g;;
        *show*) echo wireless.radio1=wifi-device; if [ "$scenario" = disabled ]; then echo "wireless.radio1.disabled='1'"; fi;;
    esac
}
dmesg() { awk -v end="$clock" 'substr($1,2)+0<=end' trace; }
sleep() {
    limit=6; if [ "$scenario" = limited-cross ]; then limit=10; fi
    i=$((i+1)); [ "$i" -le "$limit" ] || return 1
    clock=$((clock+30)); echo "$clock.50 0" > proc/uptime
    case "$scenario" in limited|limited-first|limited-again|limited-cross)
        echo '2 | 19 | 19 | 0 |' > sys/kernel/debug/ieee80211/phy1/mt76/xmit-queues
        printf '0 | 511 | 1 | 2 |\\n1 | 511 | 511 | 0 |\\n' > sys/kernel/debug/ieee80211/phy1/mt76/rx-queues
        echo 41499442 > sys/class/net/phy1-ap0/statistics/rx_packets
    ;; esac
    if [ "$scenario" = progress ]; then echo "$i" > sys/class/net/phy1-ap0/statistics/rx_packets; fi
    if [ "$scenario" = drain ]; then echo "2 | 147 | 147 | $i |" > sys/kernel/debug/ieee80211/phy1/mt76/xmit-queues; fi
}
i=0
'''
        put('watch', f'clock={start-30}\nscenario={case}\n'+mocks+script)
        def invoke():
            subprocess.run(shell+['watch', '--watch'], cwd=base, check=True, timeout=5)
        invoke()
        if limited:
            assert (base/'events').exists()
            if case in ('limited', 'limited-first', 'limited-again', 'limited-cross'):
                assert (base/'actions').read_text() == 'reboot\n'
                assert (base/'syncs').read_text() == 'sync\n'
                assert 'queues=10:41499442:19:19:0:1:2:511:0' in (policy/'last').read_text()
                decision_start = 43200 if case == 'limited-cross' else start
                assert f'uptime={decision_start+90} first_sample={decision_start}' in (policy/'last').read_text()
                assert (policy/'allow').is_file()
                invoke()
                assert (base/'actions').read_text() == 'reboot\n'
                # A new boot clears RAM, not the reservation, even if NTP is wrong.
                (base/'var/run/e80-stall-fired').rmdir()
                put('trace', '\n'.join(log(t) for t in range(900, 1180, 20)))
                put('watch', (base/'watch').read_text().replace(f'clock={start-30}', 'clock=970', 1))
                invoke()
                assert (base/'actions').read_text() == 'reboot\n'
            else:
                assert not (base/'actions').exists(), case
        elif case in ('wedged', 'replay'):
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
# Dec 21 final plateau: measured queue/netdev values, synthetic dmesg times.
for case in ('limited', 'limited-bad', 'limited-mode', 'limited-link', 'limited-ro',
             'limited-spent', 'limited-trial', 'limited-stale', 'limited-sync',
             'limited-race', 'limited-disarm', 'limited-upgrade', 'limited-early',
             'limited-first', 'limited-again', 'limited-cross'):
    start = {'limited-early': 43000, 'limited-first': 1000, 'limited-again': 43200,
             'limited-cross': 43050}.get(case, 94067)
    run(case, '\n'.join(log(t) for t in range(start-100, start+310, 20)), start)
if len(sys.argv) == 3:
    run('replay', Path(sys.argv[1]).read_text(), int(sys.argv[2]))
