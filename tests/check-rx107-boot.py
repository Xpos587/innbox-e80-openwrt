#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run S09/S11 in an isolated PID/user/mount/network namespace. No host fallback."""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

src = Path(__file__).resolve().parents[1] / 'tools/e80-rx107'
script = (src / 'trial').read_text()
module = '/lib/modules/6.18.60/mt7615e.ko'
disk = '/overlay/e80-rx107'
pci = '/sys/bus/pci/devices/0001:01:00.0'
stock, trial = b'stock\n', b'trial\n'
openwrt = Path(sys.argv[1]) / 'package/base-files/files' if len(sys.argv) > 1 else None
if len(sys.argv) > 2:
    artifacts = Path(sys.argv[2])
    stock = (artifacts / 'stock/mt7615e.ko').read_bytes()
    trial = (artifacts / 'rx107/mt7615e.ko').read_bytes()
    assert 'stock=' + sha256(stock).hexdigest() in script
    assert 'trial=' + sha256(trial).hexdigest() in script


def digest(data):
    return sha256(data).hexdigest()


def put(path, data, mode=0o600):
    target = base / path.lstrip('/')
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(data if isinstance(data, bytes) else (data + '\n').encode())
    target.chmod(mode)
    return target


def link(path, dest):
    target = base / path.lstrip('/')
    target.parent.mkdir(exist_ok=True, parents=True)
    target.symlink_to(dest)


def fixture():
    # Only the synthetic root is writable. No host proc, devices, network, init or modules.
    bb = Path(shutil.which('busybox'))
    put('/bin/busybox', bb.read_bytes(), 0o755)
    for name in 'sh ash ls readlink ln cmp awk cat mkdir mv sha256sum grep wc mkfifo rm chmod touch basename'.split():
        link('/bin/' + name, 'busybox')
    link('/usr/bin/setsid', '/bin/busybox')
    link('/proc/self/mountinfo', '/live/self/mountinfo')
    link('/proc/1/ns/mnt', '/live/1/ns/mnt')
    link('/proc/self/ns/mnt', '/live/self/ns/mnt')
    link('/proc/1/exe', '/sbin/procd')
    put('/proc/mounts', '/dev/ubi0_0 /overlay ubifs rw,noatime 0 0\n'
        'overlayfs:/overlay / overlay rw,noatime 0 0\ntmpfs /tmp tmpfs rw,nosuid 0 0')
    put('/proc/uptime', '18.00 2.54')
    put('/proc/modules', '')
    put('/proc/sys/kernel/random/boot_id', 'fixture-boot')
    put('/proc/sys/kernel/tainted', '4096')
    put('/proc/net/route', 'pppoe-wan 00000000')
    put('/proc/vmstat', 'oom_kill 0')
    put('/sys/class/net/wan/carrier', '1')
    put('/tmp/sysinfo/board_name', 'iskratel,innbox-e80')
    put(pci + '/vendor', '0x14c3')
    put(pci + '/device', '0x7663')
    put('/sys/bus/pci/devices/0000:01:00.0/device', '0x7603')
    link('/etc/rc.d/S10boot', '../init.d/boot')
    for order, name in [('09', 'e80-rx107'), ('11', 'e80-rx107-stock')]:
        hook = (src / name).read_bytes()
        assert digest(hook) in script
        assert f'START={order}\n'.encode() in hook
        put('/etc/init.d/' + name, hook, 0o755)
        link('/etc/rc.d/S' + order + name, '../init.d/' + name)
    put(module, stock)
    put('/rom' + module, stock)
    put('/stock', stock)
    put('/trial', trial)
    put(disk + '/mt7615e.ko', trial).parent.chmod(0o700)
    put(disk + '/once', 'try-rx107-once ' + digest(trial))
    # Keep real hook digests and real hash verification. Substitute only fixture identities.
    text = script
    for key, data in [('trial', trial), ('stock', stock)]:
        text, count = re.subn('^' + key + '=[0-9a-f]{64}$', key + '=' + digest(data), text, flags=re.M)
        assert count == 1
    items = re.findall(r'^([0-9a-f]{64})  (/\S+)$', script, re.M)
    assert len(items) >= 20
    for original, path in items:
        data = ('test ' + path + '\n').encode()
        if path == '/etc/rc.common':
            data = b'#!/bin/sh\ninitscript=$1\n. "$1"\n"$2"\n'
        if path == '/sbin/kmodloader':
            data = b'#!/bin/sh\ncmp -s /trial /lib/modules/6.18.60/mt7615e.ko && echo loader >> /events\n'
        if openwrt and path in ('/etc/rc.common', '/etc/init.d/boot', '/lib/functions.sh', '/lib/functions/service.sh'):
            data = (openwrt / path.lstrip('/')).read_bytes()
            assert digest(data) == original, path
        put(path, data, 0o755 if path in ('/sbin/kmodloader', '/etc/init.d/boot') else 0o600)
        text = text.replace(original, digest(data))
    if openwrt:
        put('/proc/filesystems', '')
        put('/etc/board.json', '{}')
        put('/lib/functions/system.sh', ':')
        (base / 'etc/uci-defaults').mkdir()
        put('/sbin/wifi', '#!/bin/sh\n[ "$1" = config ] && echo wifi >> /events', 0o755)
        put('/sbin/reload_config', '#!/bin/sh\necho reload >> /events', 0o755)
        put('/bin/sync', '#!/bin/sh\n:', 0o755)
    # Real mount, umount, cmp, SHA checks and setsid. A FIFO releases the simulated clock.
    mocks = r'''
uname() { echo 6.18.60; }
pidof() { [ -e "/proc/running-$1" ]; }
dmesg() { cat /log; }
sync() {
    [ ! -e /overlay/e80-rx107/once ] && [ -e /overlay/e80-rx107/used ] || exit 90
    echo sync >> /events
    if [ -e /sync-once ]; then rm /sync-once; return 1; fi
    [ ! -f /fail-sync ]
}
sleep() {
    case "$1" in
        1) /bin/busybox sleep 0.08;;
        10) if [ "$elapsed" = 0 ]; then read -r tick < /clock; fi; echo tick >> /ticks;;
        5) echo retry >> /ticks; rm -f /proc/running-upgraded /fail-once;;
        *) exit 92;;
    esac
}
mount() {
    [ "$(cat /events)" = sync ] && [ -s /tmp/e80-rx107/ready ] || exit 93
    echo mount >> /events
    [ ! -f /fail-mount ] && /bin/busybox mount "$@"
}
umount() {
    echo umount >> /events
    [ ! -f /fail-umount ] && [ ! -f /fail-once ] && /bin/busybox umount "$@"
}
'''
    text = text.replace('export PATH\n', 'export PATH\n' + mocks)
    assert text.count('/sbin/reboot') == 2 and 'reboot -f' not in text
    put('/sbin/reboot', '#!/bin/sh\necho reboot >> /events\n[ ! -e /reboot-error ]', 0o755)
    put('/usr/libexec/e80-rx107', text, 0o755)
    put('/events', b'')
    put('/case', scenario)
    put('/run-test', harness, 0o755)


harness = r'''#!/bin/sh
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
case=$(cat /case)
d=/overlay/e80-rx107
r=/tmp/e80-rx107
m=/lib/modules/6.18.60/mt7615e.ko
p=/sys/bus/pci/devices/0001:01:00.0
helper=/usr/libexec/e80-rx107
s09=/etc/rc.d/S09e80-rx107
s11=/etc/rc.d/S11e80-rx107-stock
mkfifo /clock
[ ! -e /home ] && [ ! -e /sys/module/mt7615e ] && cmp -s /stock "$m" || exit 85
[ "$(readlink /proc/1/exe)" = /sbin/procd ] || exit 86
# Check accepts a running reference without arming or consuming anything.
"$helper" check
[ ! -s /events ] && [ -f "$d/once" ] || exit 87
case "$case" in
    unarmed) rm "$d/once";;
    used) echo previous > "$d/used";;
    failsafe) export FAILSAFE=true;;
    diagnostic) echo diagnostic > /etc/e80-diagnostic.conf;;
    readonly) echo '/dev/ubi0_0 /overlay ubifs ro,noatime 0 0' > /proc/mounts;;
    unsafe-dir) chmod 755 "$d";;
    symlink-arm) mv "$d/once" "$d/old"; ln -s old "$d/once";;
    bad-arm) echo other > "$d/once";;
    wrong-mode) chmod 644 "$d/mt7615e.ko";;
    symlink) mv "$d/mt7615e.ko" "$d/old"; ln -s old "$d/mt7615e.ko";;
    changed) echo corrupt > "$d/mt7615e.ko";;
    bad-rom) echo other > "/rom$m";;
    wrong-stock) echo other > "$m";;
    kernel) echo other > /proc/version;;
    board) echo other > /tmp/sysinfo/board_name;;
    chip) echo 0x7615 > "$p/device";;
    offload) echo other > /lib/firmware/mediatek/mt7663pr2h.bin;;
    mismatch) echo other > /lib/modules/6.18.60/mt7615-common.ko;;
    late) echo '121.00 0' > /proc/uptime;;
    loaded) echo 'mt7615e 1 0 - Live 0' > /proc/modules;;
    maintenance) echo active > /proc/running-sysupgrade;;
    legacy) echo active > /etc/e80-stall.once;;
    missing-s11) rm "$s11";;
    altered-s11) echo altered >> /etc/init.d/e80-rx107-stock;;
    sync-failed) : > /fail-sync;;
    guard-failed) rm /usr/bin/setsid;;
    mount-failed) : > /fail-mount;;
    restore-failed) : > /fail-umount;;
    transient-restore) : > /fail-once;;
    foreign) /bin/busybox mount -o bind "/rom$m" "$m";;
esac
/etc/init.d/e80-rx107 boot
[ ! -s /events ] || exit 59
"$s09" boot
case "$case" in
    unarmed|used|failsafe|diagnostic|readonly|unsafe-dir|symlink-arm)
        [ ! -s /events ] && [ ! -e "$r" ] && cmp -s /stock "$m" || exit 60
        exit 0;;
esac
[ ! -e "$d/once" ] && [ -f "$d/used" ] || exit 61
case "$case" in
    bad-arm|wrong-mode|symlink|changed|bad-rom|wrong-stock|kernel|board|chip|offload|mismatch|late|loaded|maintenance|legacy|missing-s11|altered-s11|sync-failed|guard-failed|foreign)
        [ "$(cat /events)" = sync ] && [ ! -e "$r/exposing" ] || exit 62
        if [ "$case" = foreign ]; then [ "$m" -ef "/rom$m" ] || exit 63; fi
        exit 0;;
esac
[ -s "$r/ready" ] && [ -d "$r/exposing" ] || exit 64
if [ "$case" = mount-failed ]; then
    [ -d "$r/aborted" ] && cmp -s /stock "$m" || exit 65
else
    [ "$m" -ef "$d/mt7615e.ko" ] && cmp -s /trial "$m" || exit 66
    cmp -s /stock "/rom$m" && [ -d "$r/exposed" ] || exit 67
    "$s09" boot
    [ "$(grep -c '^mount$' /events)" = 1 ] || exit 68
    if [ "$case" != no-loader ]; then
        if [ -f /etc/board.json ]; then
            /etc/rc.d/S10boot boot
            [ "$(cat /events)" = "$(printf 'sync\nmount\nwifi\nloader\nreload')" ] || exit 91
        fi
        mkdir -p /sys/module/mt7615e /sys/bus/pci/drivers/mt7615e /sys/bus/pci/drivers/mt7603e
        echo live > /sys/module/mt7615e/initstate
        ln -s /sys/bus/pci/drivers/mt7615e "$p/driver"
        ln -s /sys/bus/pci/drivers/mt7603e /sys/bus/pci/devices/0000:01:00.0/driver
        mkdir -p "$p/net/phy3-ap0" /sys/bus/pci/devices/0000:01:00.0/net/phy2-ap0
        echo up > "$p/net/phy3-ap0/operstate"
        echo up > /sys/bus/pci/devices/0000:01:00.0/net/phy2-ap0/operstate
        echo 'abcd t mt7615_e80_rx_stop [mt7615e]' > /proc/kallsyms
        echo '[ 55.5] mt7615e 0001:01:00.0: E80 RX repoll v1 active' > /log
    fi
    [ "$case" = missing-restore ] || "$s11" boot
    case "$case" in
        restore-failed|missing-restore|transient-restore) cmp -s /trial "$m" && [ ! -e "$r/restored" ] || exit 70;;
        *) cmp -s /stock "$m" && [ ! "$m" -ef "$d/mt7615e.ko" ] || exit 71;;
    esac
fi
case "$case" in
    accepted) "$helper" status; "$helper" accept fixture-boot; ! "$helper" accept fixture-boot || exit 72;;
    wrong-boot) ! "$helper" accept previous-boot || exit 73;;
    taint) echo 4608 > /proc/sys/kernel/tainted;;
    warning) echo 'WARNING: CPU: 0' >> /log;;
    timeout) echo 'mt7615e 0001:01:00.0: Message 000049ed (seq 3) timeout' >> /log;;
    no-marker) : > /log;;
    no-symbol) : > /proc/kallsyms;;
    ap-down) echo down > "$p/net/phy3-ap0/operstate";;
    wan-down) : > /proc/net/route;;
    oom) echo 'oom_kill 1' > /proc/vmstat;;
    upgrade) : > /tmp/sysupgrade;;
    transient-maintenance) : > /proc/running-upgraded;;
    transient-sync) : > /sync-once;;
    reboot-error) : > /reboot-error;;
    no-accept) "$helper" status;;
esac
case "$case" in
    accepted|wrong-boot|no-accept|transient-maintenance|transient-sync|reboot-error) ;;
    *) ! "$helper" accept fixture-boot || exit 74;;
esac
# Real detached guard: release the FIFO, then use a bounded exit wait, not an arbitrary delay.
echo alarm > /clock
pid=$(cat "$r/ready")
for i in $(/bin/busybox seq 100); do
    [ -e "/live/$pid/stat" ] || break
    if grep -q ') Z ' "/live/$pid/stat"; then break; fi
    /bin/busybox sleep 0.02
done
if [ -e "/live/$pid/stat" ]; then grep -q ') Z ' "/live/$pid/stat" || exit 75; fi
case "$case" in
    accepted) [ "$r/decision" -ef "$r/yes" ] && ! grep -q reboot /events || exit 76;;
    mount-failed|upgrade) ! grep -q reboot /events || exit 77;;
    *) [ "$r/decision" -ef "$r/no" ] && [ "$(grep -c reboot /events)" = 1 ] || exit 78;;
esac
case "$case" in
    no-accept) [ "$(grep -c '^tick$' /ticks)" = 30 ] || exit 82;;
    missing-restore) [ "$(grep -c '^tick$' /ticks)" = 9 ] && cmp -s /stock "$m" || exit 83;;
    transient-restore|no-loader) [ "$(grep -c '^tick$' /ticks)" = 1 ] && cmp -s /stock "$m" || exit 84;;
    transient-maintenance|transient-sync) [ "$(grep -c '^retry$' /ticks)" = 1 ] || exit 88;;
    upgrade|reboot-error) grep -q 'physical recovery required' "$r/guard.log" || exit 89;;
esac
! "$helper" accept fixture-boot || exit 79
'''

second = r'''#!/bin/sh
set -eu
[ ! -e /tmp/e80-rx107 ] && [ -f /overlay/e80-rx107/used ] || exit 80
/etc/rc.d/S09e80-rx107 boot
/etc/rc.d/S11e80-rx107-stock boot
[ ! -e /tmp/e80-rx107 ] && cmp -s /stock /lib/modules/6.18.60/mt7615e.ko || exit 81
'''


def sandbox():
    # Namespace-local mount capability only; no host root and no access to the real router.
    result = subprocess.run(['bwrap', '--unshare-all', '--new-session', '--die-with-parent',
        '--bind', str(base), '/', '--dev', '/dev', '--proc', '/live', '--uid', '0', '--gid', '0',
        '--cap-add', 'CAP_SYS_ADMIN', '--clearenv', '--setenv', 'PATH', '/bin', '/run-test'],
        capture_output=True, text=True, timeout=10)
    if result.returncode:
        for file in ['events', 'tmp/e80-rx107/guard.log']:
            if (base / file).exists():
                print(file, (base / file).read_text())
        raise RuntimeError((scenario, result.returncode, result.stdout, result.stderr))


cases = '''accepted no-accept wrong-boot mount-failed restore-failed missing-restore no-loader
unarmed used failsafe diagnostic readonly unsafe-dir symlink-arm bad-arm wrong-mode symlink changed
bad-rom wrong-stock kernel board chip offload mismatch late loaded maintenance legacy missing-s11
altered-s11 sync-failed guard-failed foreign taint warning timeout no-marker no-symbol ap-down wan-down oom upgrade
transient-restore transient-maintenance transient-sync reboot-error'''.split()
for scenario in cases:
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        fixture()
        sandbox()
        if (base / 'tmp/e80-rx107/exposing').exists():
            before = (base / 'events').read_bytes()
            shutil.rmtree(base / 'tmp/e80-rx107')
            put('/run-test', second, 0o755)
            sandbox()
            assert (base / 'events').read_bytes() == before, scenario
        if scenario != 'wrong-stock':
            assert (base / module.lstrip('/')).read_bytes() == stock, scenario
print(f'PASS {len(cases)} isolated boot cases: real file binds, one use, restore, guard, explicit acceptance, stock next boot')
