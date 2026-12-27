#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the actual BusyBox loops against disposable fixtures, never real tc."""
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess

root = Path(__file__).resolve().parents[1] / 'runtime'
source = (root/'usr/libexec/e80-fault').read_text()
hook = (root/'etc/hotplug.d/iface/95-e80-aqm').read_text()
source = re.sub(r'(?<![a-z])/(?=sys/|proc/|tmp/|var/run/|overlay/log/)', './', source)
assert not any(token in source for token in ('reboot', 'ubus', 'uci ', 'ifdown', 'iw ', 'regval', 'reset_test', '/dev/mem'))


def put(name, value):
    path = base/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(value)+'\n')


def run(count=12, free=8192, extra=':'):
    put('watch', f'i=0; count={count}; space={free}\n'+r'''
dmesg() { cat ring; }
df() { echo "ubi 20000 1000 $space 5% /overlay"; }
sync() { echo write >> writes; }
sleep() {
    [ "$1" = 5 ] || exit 9
    step=$((${step:-0}+1))
    if [ $((step%3)) -ne 0 ]; then
        echo "$((500+step*5)).00 0" > proc/uptime
        return 0
    fi
    i=$((i+1)); [ "$i" -lt "$count" ] || return 1
    echo "$((500+i*15)).00 0" > proc/uptime
    echo "wan: 123 12345678 0 0 0 0 0 0 111 $((23456789+i*12)) 0 0" > proc/net/dev
    '''+extra+r'''
}
'''+source)
    put('proc/uptime', '500.00 0')
    put('proc/net/dev', 'wan: 123 12345678 0 0 0 0 0 0 111 23456789 0 0')
    subprocess.run(['busybox','sh','watch','--watch'], cwd=base, check=True, timeout=10)


with TemporaryDirectory() as tmp:
    base = Path(tmp)
    disk = base/'overlay/log/e80-fault'
    ram = base/'var/run/e80-fault'
    put('tmp/sysinfo/board_name', 'iskratel,innbox-e80')
    put('proc/mounts', 'ubi /overlay ubifs rw,noatime 0 0')
    put('proc/sys/kernel/random/boot_id', 'first')
    put('proc/sys/kernel/tainted',4096)
    put('proc/sys/net/netfilter/nf_conntrack_count',500)
    put('proc/sys/net/netfilter/nf_conntrack_max',1000)
    put('proc/meminfo','MemAvailable: 12000 kB')
    put('proc/vmstat','oom_kill 0')
    put('proc/net/route','pppoe-wan 00000000')
    put('proc/interrupts','11: 456 MSI mt7615e')
    put('sys/class/net/wan/carrier',1)
    put('sys/class/net/wan/carrier_changes',1)
    for i in (0,1):
        put(f'sys/class/net/phy{i}-ap0/operstate','up')
    msg='[{}.123456] mt7615e 0001:01:00.0: Message 000049ed (seq 3) timeout'
    put('ring',msg.format(200))
    run(3)
    assert not disk.exists()
    put('proc/net/route','')
    put('sys/class/net/phy1-ap0/operstate','down')
    run(2)
    assert not disk.exists()
    dma = '[497.333] mt7615e 0001:01:00.0: E80 DMA109 before=00000000 after=10001c30'
    pre = '[497.222] mt7615e 0001:01:00.0: E80 SER pre=1/-1'
    ser = '[498.123] mt7615e 0001:01:00.0: E80 SER dma=1 recovery=0 normal=1'
    site = '__ieee80211_stop_tx_ba_session+0x284/0x2a4'
    warning = '[  498.555] WARNING: CPU: 0 PID: 123 at net/mac80211/agg-tx.c:399 ' + site + ' [mac80211] PRIVATE'
    put('ring','\n'.join([*(msg.format(t) for t in range(420,501,20)),
                          dma, dma+'0', dma+' extra', dma.replace('497','300'), dma.replace('497','501'),
                          dma.replace('0001:', '0000:').replace('10001c30','ffffffff'),
                          pre, pre+' extra', pre.replace('1/-1','0/2'), pre.replace('497','300'),
                          ser, ser+' extra', ser.replace('498','999'), ser.replace('498','300'),
                          ser.replace('0001:', '0000:').replace('dma=1','dma=0'), ser.replace('normal=1','normal=2'),
                          warning.replace('498', '200'), warning.replace('498','999'),
                          warning.replace(site,'PRIVATE'), warning, msg.format(999)]))
    put('proc/vmstat','oom_kill 1')
    put('proc/meminfo','MemAvailable: 5000 kB')
    put('proc/sys/kernel/tainted',4608)
    put('proc/sys/net/netfilter/nf_conntrack_count',1000)
    put('var/run/e80-stall.last','fixture')
    run()
    expected=set('timeout burst stalled oom warning conntrack pressure wan ap silent follow late'.split())
    assert {f.name for f in disk.iterdir()} == expected, expected ^ {f.name for f in disk.iterdir()}
    assert len((ram/'history').read_text().splitlines()) == 8
    assert 'irq=456' in (disk/'timeout').read_text()
    saved = (disk/'warning').read_text()
    assert 'warn_site=498.555:' + site in saved and 'PRIVATE' not in saved and 'PID:' not in saved
    assert 'mcu_last=500.123456:000049ed' in saved and 'mcu120=5 ' in saved
    assert 'dma109=497.333:00000000:10001c30' in saved
    assert 'ser_pre=497.222:1/-1' in saved
    assert 'ser=498.123:1:0:1' in saved
    print('PASS bounded warning site and command ID without raw task or warning text')
    assert 'uptime=545' in (disk/'silent').read_text()
    for i, space in enumerate([8192,100,8192,8192]):
        ram.rename(base/f'old{i}')
        if i: put('proc/sys/kernel/random/boot_id',f'boot{i}')
        if i==2: put('tmp/sysupgrade',1)
        if i==3: (base/'tmp/sysupgrade').unlink()
        run(free=space)
        assert len((base/'writes').read_text().splitlines()) == (24 if i==3 else 12)
    assert 'boot=first' in (disk/'oom.prev').read_text()
    assert 'boot=boot3' in (disk/'oom').read_text()
    print('PASS thresholds, 12 event classes, history cap, duplicate, space, upgrade, rotation')

    pci = 'sys/bus/pci/devices/0001:01:00.0'
    phy = 'sys/kernel/debug/ieee80211/phy1/mt76'
    put(pci+'/device','0x7663')
    put(pci+'/net/phy1-ap0/ifindex',10)
    device = base/'sys/class/ieee80211/phy1/device'
    device.parent.mkdir(parents=True)
    device.symlink_to(base/pci)
    put('sys/class/net/phy1-ap0/operstate','up')
    put(phy+'/xmit-queues','2 | 115 | 355 | 240 |')
    rx = '0 | 511 | 25 | 26 |\n1 | 511 | 229 | 230 |'
    put(phy+'/rx-queues',rx)
    put('ring',msg.format(490))
    run(4)
    assert not (disk/'rxflat').exists()
    diag = '[490.124] mt7615e 0001:01:00.0: E80 RX seq=3 ddone=-1/1 irqmask=20000003 napi=0/1'
    put('ring','\n'.join([msg.format(470),msg.format(490),diag,diag+' EXTRA']))
    for invalid in (rx+'\n'+rx, rx.replace('229','X')):
        put(phy+'/rx-queues',invalid)
        run(4)
        assert not (disk/'rxflat').exists()
    put(phy+'/rx-queues',rx)
    run(4,extra=f'echo "0 | 511 | $i | 26 |" > {phy}/rx-queues; echo "1 | 511 | 229 | 230 |" >> {phy}/rx-queues')
    assert not (disk/'rxflat').exists()
    put(phy+'/rx-queues',rx)
    run(4,extra=f'echo "2 | $i | $i | 0 |" > {phy}/xmit-queues')
    flat = (disk/'rxflat').read_text()
    assert 'diag='+diag in flat and 'EXTRA' not in flat
    assert 'uptime=530' in flat and 'rx_rings=10:25:26:229:230 tx2=2:2:0' in flat
    print('PASS report-only RX plateau with moving TX, progress, malformed and single timeout')

    repoll = '[499.123456] mt7615e 0001:01:00.0: E80 RX repoll ring=1 tail=511 scheduled=0'
    invalid = [repoll+' extra', repoll.replace('511','512'), repoll.replace('499','300'),
               repoll.replace('0001:', '0000:'), repoll.replace('ring=1','ring=2'),
               repoll.replace('scheduled=0','scheduled=2')]
    put('ring','\n'.join(invalid))
    run(2)
    assert not (disk/'repoll').exists()
    put('ring','\n'.join([repoll,*invalid]))
    run(2)
    first = (disk/'repoll').read_text()
    assert 'repoll=499.123456:1:511:0' in first.splitlines()[-1]
    assert 'mcu120=0' in first.splitlines()[-1] and 'rx_rings=' not in first.splitlines()[-1]
    put('ring', repoll.replace('scheduled=0','scheduled=1'))
    run(2)
    assert 'repoll=499.123456:1:511:1' in (ram/'history').read_text().splitlines()[-1]
    assert first == (disk/'repoll').read_text() and not (disk/'repoll.prev').exists()
    print('PASS 107: first scheduling result retained without a timeout, range, device and age checks')

    qd = 'sys/kernel/debug/econet_eth/qdma0/interrupts'
    assert not (ram/'rx.log').exists()
    put(qd, '54 0 0 3 RX 0 NO_DSCP')
    run(45, extra=f'''
    echo "eth0: 1 2 0 $((i*5)) 0 0 0 0 3 4 0 0" >> proc/net/dev
    echo "$((54+i)) 0 0 3 RX 0 NO_DSCP" > {qd}
    case $i in
        37) echo "1 0 0 3 TX 0 NO_DSCP" > {qd};;
        39) echo "1 0 0 3 RX 0 NO_DSCP" > {qd};;
        41) echo 900.0 > proc/uptime;;
    esac''')
    rows = (ram/'rx.log').read_text().splitlines()
    assert len(rows) == 32 and rows[-1].startswith('up=1160 dt=15 rx_drop_delta=5 no_dscp_delta=1 ')
    assert not any(row.startswith(f'up={t} ') for t in (1055,1070,1085,900,1130) for row in rows)
    print('PASS paired QDMA counters, malformed, reset, time gaps and ring bound')
    # New boot: quiet baseline, isolated failure and a separate later burst.
    ram.rename(base/'old-trace')
    put('proc/sys/kernel/random/boot_id','trace')
    put('proc/sys/kernel/tainted',4096)
    put('proc/vmstat','oom_kill 0')
    put('proc/net/route','pppoe-wan 00000000')
    put('proc/meminfo','MemAvailable: 12000 kB')
    put('proc/sys/net/netfilter/nf_conntrack_count',10)
    put('proc/softirqs','NET_RX: 876\nTASKLET: 987')
    for name, key in [('correctable','COR'), ('nonfatal','NONFATAL'), ('fatal','FATAL')]:
        put(pci+'/aer_dev_'+name,'TOTAL_ERR_'+key+' 4')
    put('ring','')
    put('first',msg.format(560))
    put('later','\n'.join([msg.format(560), *(msg.format(t) for t in (820,840,860,880)),
        pre.replace('497','880'),dma.replace('497','880'),ser.replace('498','880'),
        ser+' PRIVATE',msg.format(9999),dma.replace('0001:', '0000:'),msg.format(881)+' EXTRA']))
    run(35,extra='''
    echo "phy1-ap0: 123 $i 0 0 0 0 0 0 111 300 0 0" >> proc/net/dev
    [ "$i" != 5 ] || cp first ring
    [ "$i" != 26 ] || cp later ring
    :''')
    first = (disk/'timeout').read_text()
    assert 'tick=505.00' in first and 'tick=575.00' in first
    assert 'soft=876:987 aer=4:4:4' in first and 'r0=511:25:26' in first
    assert 'event_up=560.123456 timeout=000049ed:3' in first
    assert 'uptime=635' in (disk/'follow').read_text()
    late = (disk/'late').read_text()
    assert 'uptime=980' in late and 'packets=32:300' in late
    assert len([l for l in late.splitlines() if l.startswith('tick=')]) == 48
    assert len((ram/'ticks').read_text().splitlines()) == 48
    assert late.count('event_up=') == 7 and 'PRIVATE' not in late and 'EXTRA' not in late
    assert late.index('event_up=820.') < late.index('E80 SER pre=') < late.index('E80 DMA109') < late.index('E80 SER dma=')
    print('PASS prehistory, per-command sequence, AER, reset order, independent delayed snapshots')


    def shutdown():
        subprocess.run(['busybox','sh','watch','--shutdown'], cwd=base, check=True, timeout=3)
    shutdown()
    assert not (disk/'shutdown').exists()
    (base/'var/run/e80-stall-fired').mkdir()
    shutdown()
    stamp = (disk/'shutdown').read_text()
    assert stamp.startswith('boot=trace\nevent=shutdown ') and len(stamp.splitlines()) == 2
    shutdown()
    assert not (disk/'shutdown.prev').exists()
    print('PASS shutdown stamp only with reservation, no history required, once per boot')

    put('hook',hook.replace('/var/run/', './var/run/').replace('/usr/bin/setsid /usr/libexec/e80-aqm start', 'echo launched >> launches').replace('>/dev/null 2>&1 &','').replace('>./var/run/e80-aqm-start.log 2>&1 &',''))
    def notify(action='ifup', iface='wan'):
        subprocess.run(['busybox','sh','hook'],cwd=base,check=True,
                       env={'ACTION':action,'INTERFACE':iface,'PATH':'/usr/bin:/bin'})
    notify(); notify()
    put('var/run/e80-aqm.allow-once','no')
    notify()
    assert not (base/'launches').exists()
    put('var/run/e80-aqm.allow-once','replace-queues')
    notify('ifdown'); notify(iface='lan')
    put('var/run/e80-aqm.current','attempt')
    notify()
    assert not (base/'launches').exists()
    (base/'var/run/e80-aqm.current').unlink()
    notify(); notify()
    assert (base/'launches').read_text()=='launched\n'
    assert not (base/'var/run/e80-aqm.allow-once').exists()
    print('PASS stock queues by default, explicit RAM opt-in, WAN-only, one attempt')
