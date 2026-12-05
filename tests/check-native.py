#!/usr/bin/env python3
"""Offline behavior checks. Root/sysfs paths are redirected before execution."""
from pathlib import Path
import os
import subprocess
import tempfile

HERE = Path(__file__).resolve().parents[1] / "runtime/usr/bin"
SOURCE = (HERE / 'e80mon-watchdog').read_text()

def classify(lines, after=1000, now=1060):
    return int(subprocess.check_output(['sh', str(HERE / 'e80mon-watchdog'), '--classify', str(after), str(now)], input=lines, text=True))

def event(t, device='0001:01:00.0'):
    return f'[{t:.6f}] mt7615e {device}: Message 000049ed (seq 1) timeout\n'

assert classify(event(1010)+event(1040)) == 2
assert classify(event(990)+event(1000)+event(1061)) == 0
assert classify(event(1010, '0000:01:00.0')) == 0
assert classify('[1010.0] mt7615e 0001:01:00.0: Firmware init done\n') == 0
assert classify(event(1000), after=0, now=1201) == 0

with tempfile.TemporaryDirectory(prefix='e80-native-check-') as temporary:
    for scenario in ('healthy','storm','disabled','down_failed','pending','bad_status','net_present','detach_timeout','attach_timeout','guarded','cooldown','exhausted','expired_streak','state_failed'):
        base = Path(temporary)/scenario
        for d in ('overlay/log','var/run','proc/sys/kernel/random','sys/bus/pci/drivers/mt7615e','sys/bus/pci/devices/0001:01:00.0/net','sys/kernel/debug/ieee80211/phy1/mt76','usr/share/libubox','usr/sbin','bin'):
            (base/d).mkdir(parents=True, exist_ok=True)
        proc = base/'proc'
        (proc/'uptime').write_text('1000.00 0\n')
        (proc/'sys/kernel/random/boot_id').write_text('boot1\n')
        (proc/'meminfo').write_text('MemAvailable: 32000 kB\n')
        (proc/'interrupts').write_text('')
        passive = base/'sys/kernel/debug/ieee80211/phy1/mt76'
        for name in ('runtime-pm','runtime_pm_stats','xmit-queues','rx-queues'):
            (passive/name).write_text('passive-fixture-'+name+'\n')
        lines = '' if scenario=='healthy' else event(1010)+event(1020)+event(1040)+event(1050)
        if scenario=='expired_streak': lines=event(1040)
        (base/'mcu').write_text(lines)
        driver = base/'sys/bus/pci/drivers/mt7615e'
        (base/'sys/bus/pci/devices/0001:01:00.0/driver').symlink_to(driver)
        for name in ('bind','unbind'): (driver/name).write_text('')
        if scenario=='net_present': (base/'sys/bus/pci/devices/0001:01:00.0/net/phy1-ap0').touch()
        if scenario in ('cooldown','exhausted','expired_streak'):
            fields = {'cooldown':'1000 0 0 1 990','exhausted':'1000 0 0 3 0','expired_streak':'500 1 2 0 0'}[scenario]
            (base/'var/run/e80mon-state').write_text('boot1 '+fields+'\n')
        if scenario=='guarded': (base/'var/run/e80mon-recovery').mkdir()
        if scenario=='state_failed': (base/'var/run/e80mon-state.new').mkdir()
        (base/'usr/share/libubox/jshn.sh').write_text('''json_load() { mode="$1"; [ "$mode" != bad ]; }
json_select() { [ "$1" = radio1 ]; }
json_get_var() { case "$2" in up) [ "$mode" = up ] && v=1 || v=0;; pending) [ "$mode" = pending ] && v=1 || v=0;; esac; eval "$1=$v"; }
''')
        mocks = {
            'sleep':'n=$(cut -d. -f1 "$TEST_ROOT/proc/uptime"); echo "$((n+$1)).00 0" > "$TEST_ROOT/proc/uptime"',
            'dmesg':'cat "$TEST_ROOT/mcu"', 'logread':':', 'ps':':', 'sync':':',
            'uci':'case "$*" in *disabled) [ "$SCENARIO" = disabled ] && echo 1 || echo 0;; *path) echo 1fb83000.pcie/pci0001:00/0001:00:01.0/0001:01:00.0;; esac',
            'ubus':'''if [ "$3" = status ]; then
 case "$SCENARIO" in pending) echo pending;; bad_status) echo bad;; *) cat "$TEST_ROOT/radio-status";; esac; exit 0
fi
echo "$*" >> "$TEST_ROOT/actions"
[ -s "$TEST_ROOT/capture-actions" ] || exit 91
[ "$SCENARIO" != down_failed ] || exit 124
echo "$3" > "$TEST_ROOT/radio-status"''',
        }
        for name, body in mocks.items():
            p=base/'bin'/name; p.write_text('#!/bin/sh\n'+body+'\n'); p.chmod(0o700)
        helper=base/'usr/sbin/e80-capture'
        helper.write_text('#!/bin/sh\necho capture >> "$TEST_ROOT/capture-actions"\necho /overlay/log/e80-capture/event-fixture\n')
        helper.chmod(0o700)
        # Emulate kernel detach/attach; NEVER execute a real sysfs write.
        p=base/'bin/timeout'
        p.write_text('''#!/usr/bin/python3
import os,sys,subprocess
from pathlib import Path
args=sys.argv[1:]
if args[0]=='-k': args=args[2:]
args=args[1:]
b=Path(os.environ['TEST_ROOT']); mode=os.environ['SCENARIO']
if args[:2]==['sh','-c'] and '/sys/bus/pci/' in args[2]:
 assert str(b)+'/sys/bus/pci/' in args[2]
 link=b/'sys/bus/pci/devices/0001:01:00.0/driver'
 driver=b/'sys/bus/pci/drivers/mt7615e'
 if '/unbind' in args[2]:
  (driver/'unbind').write_text('0001:01:00.0'); link.unlink()
  sys.exit(124 if mode=='detach_timeout' else 0)
 (driver/'bind').write_text('0001:01:00.0'); link.symlink_to(driver)
 sys.exit(124 if mode=='attach_timeout' else 0)
sys.exit(subprocess.call(args))
'''); p.chmod(0o700)
        code=SOURCE.replace('while :; do','for _tick in 1 2 3; do')
        for prefix in ('/overlay/log','/var/run','/proc/','/sys/bus/pci','/sys/kernel/debug','/usr/share/libubox','/usr/sbin/e80-capture'):
            code=code.replace(prefix,str(base)+prefix)
        script=base/'watchdog'; script.write_text(code)
        env=dict(os.environ,PATH=str(base/'bin')+':'+os.environ['PATH'],TEST_ROOT=str(base),SCENARIO=scenario)
        result=subprocess.run(['sh',str(script)],env=env,timeout=6,capture_output=True,text=True)
        assert (result.returncode!=0)==(scenario=='state_failed'),(scenario,result.stderr)
        actions=(base/'actions').read_text() if (base/'actions').exists() else ''
        if scenario=='storm':
            assert actions.count('network.wireless down')==actions.count('network.wireless up')==1,actions
            assert not (base/'var/run/e80mon-recovery').exists()
            snapshot = (base/'overlay/log/wifi-fault.txt').read_text()
            for name in ('runtime-pm','runtime_pm_stats','xmit-queues','rx-queues'):
                assert snapshot.count('=== passive mt7663 '+name+' ===') == 2
                assert 'passive-fixture-'+name in snapshot
                assert (passive/name).read_text()=='passive-fixture-'+name+'\n'
        elif scenario in ('down_failed','pending','bad_status','net_present','detach_timeout','attach_timeout'):
            assert actions.count('network.wireless down')==1 and 'network.wireless up' not in actions,(scenario,actions)
            assert (base/'var/run/e80mon-recovery').exists()
        else: assert not actions,(scenario,actions)
        if scenario not in ('healthy','state_failed'):
            assert (base/'capture-actions').exists(), (scenario,'first-error capture suppressed by recovery policy')
        else:
            assert not (base/'capture-actions').exists()
        if scenario not in ('storm','attach_timeout'): assert not (driver/'bind').read_text(),scenario
        if actions:
            assert '"device":"radio1"' in actions and 'radio0' not in actions
            subprocess.run(['sh',str(script)],env=env,check=True,timeout=6,capture_output=True)
            assert (base/'actions').read_text()==actions
        print('PASS',scenario)

assert '/etc/init.d/e80mon restart' not in SOURCE
assert '/etc/init.d/wpad' not in SOURCE
assert '/sbin/reboot' not in SOURCE and '\n\treboot' not in SOURCE
assert 'wifi reload' not in SOURCE
assert '-F /overlay/log/syslog -S 1024' in (HERE/'e80mon-log').read_text()
print('PASS freshness/device/window; guarded asynchronous recovery; budget/state failure; replay/respawn; targeted-only actions')
