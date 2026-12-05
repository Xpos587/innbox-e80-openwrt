#!/usr/bin/env python3
"""Real-process flight-recorder checks; fixtures never access live devices."""
from pathlib import Path
import concurrent.futures
import os
import signal
import subprocess
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[1] / 'tools/e80-capture/e80-capture.c'
BOOT = '12345678-1234-1234-1234-123456789abc'

def wait_for(test, seconds=4):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if test(): return
        time.sleep(.01)
    raise AssertionError('condition deadline exceeded')

class Fixture:
    def __init__(self, base, binary, **options):
        self.base, self.binary = base, binary
        for name in ('dev','proc/sys/kernel/random','sys/bus/pci/devices/0001:01:00.0/ieee80211/phy7','sys/kernel/debug/ieee80211/phy7/mt76'):
            (base/name).mkdir(parents=True, exist_ok=True)
        (base/'proc/sys/kernel/random/boot_id').write_text(BOOT+'\n')
        for name in ('uptime','interrupts','meminfo'): (base/'proc'/name).write_text('baseline-'+name+'\n')
        self.counter = base/'sys/kernel/debug/ieee80211/phy7/mt76/xmit-queues'
        self.counter.write_text('BEFORE-FAULT\n')
        os.mkfifo(base/'dev/kmsg')
        self.writer = os.open(base/'dev/kmsg', os.O_RDWR | os.O_NONBLOCK)
        self.options = ['--root',str(base),'--sample-ms','20','--post-ms','140','--reserve-kib','1']
        for key,value in options.items(): self.options += ['--'+key.replace('_','-'),str(value)]
        self.log = (base/'stderr').open('ab')
        self.start()
        self.seq = 10
        self.usec = int(time.monotonic()*1e6)
    def start(self):
        self.process = subprocess.Popen([str(self.binary),*self.options],stderr=self.log,env=dict(os.environ,**getattr(self,'extra_env',{})))
        wait_for(lambda: (self.base/'var/run/e80-capture/pid').exists() and (self.base/'var/run/e80-capture/pid').read_text().strip()==str(self.process.pid))
        wait_for(lambda: (self.base/'var/run/e80-capture/status').exists())
        assert self.process.poll() is None
    def send(self, message='ordinary kernel message', jump=0):
        self.seq += 1
        self.usec += 1000+jump
        packet=f'6,{self.seq},{self.usec},-;{message}\n'.encode()
        until=time.monotonic()+2
        while packet:
            try: packet=packet[os.write(self.writer,packet):]
            except BlockingIOError:
                assert time.monotonic()<until,'fixture writer deadline: collector not draining'
                time.sleep(.002)
        return self.seq
    def fault(self, jump=0): return self.send('mt7615e 0001:01:00.0: Message 000049ed (seq 1) timeout',jump)
    def events(self): return sorted((self.base/'overlay/log/e80-capture').glob('event-*'))
    def freeze(self): return subprocess.run([str(self.binary),'--root',str(self.base),'--freeze'],capture_output=True,text=True,timeout=2.5)
    def stop(self, kill=False):
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGKILL if kill else signal.SIGTERM)
            self.process.wait(timeout=3)
    def close(self):
        self.stop();os.close(self.writer);self.log.close()

with tempfile.TemporaryDirectory(prefix='e8-') as temporary:
    temp = Path(temporary)
    binary = Path(os.environ.get('E80_CAPTURE_BINARY',temp/'capture'))
    if 'E80_CAPTURE_BINARY' not in os.environ:
        subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror',str(SOURCE),'-o',str(binary)],check=True)
    f = Fixture(temp/'a',binary)
    try:
        time.sleep(.08)
        assert not (f.base/'overlay').exists(), 'healthy sampling wrote overlay'
        assert f.freeze().returncode != 0, 'invented a fault'
        another = subprocess.run([str(binary),*f.options],capture_output=True,timeout=2)
        assert another.returncode != 0, 'singleton lock failed'
        for i in range(35):
            f.counter.write_text(f'BEFORE-FAULT sample={i}\n');time.sleep(.023)
        f.counter.write_text('FROZEN-PRE\n');time.sleep(.04)
        f.send('mt7615e 0000:01:00.0: Message 000049ed (seq 1) timeout')
        time.sleep(.03);assert not f.events(), 'wrong PCI endpoint triggered capture'
        seq=f.fault();wait_for(lambda: len(f.events())==1)
        event=f.events()[0]
        wait_for(lambda: (event/'ready.txt').exists())
        original={n:(event/n).read_bytes() for n in ('pre.txt','kernel.txt','meta.txt')}
        assert b'FROZEN-PRE' in original['pre.txt']
        assert b'sample=0\n' not in original['pre.txt'], 'RAM ring did not wrap'
        assert original['pre.txt'].count(b'sample boot=') == 24
        assert f',{seq},'.encode() in original['kernel.txt']
        assert b'read-error' in original['pre.txt'], 'missing field was hidden'
        assert b'phy7' in original['pre.txt'], 'PCI-linked phy not resolved'
        f.counter.write_text('AFTER-FAULT\n')
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            assert all(x.returncode==0 for x in pool.map(lambda _: f.freeze(),range(4)))
        f.fault();f.send('after trigger')
        wait_for(lambda: (event/'post.txt').exists())
        assert b'AFTER-FAULT' in (event/'post.txt').read_bytes()
        assert original=={n:(event/n).read_bytes() for n in original}, 'initial evidence mutated'
        assert len(f.events())==1, 'same storm split into new incidents'
        assert sum(p.stat().st_size for p in event.iterdir())<=512*1024
        # Real crash/respawn, preserved RAM samples/cursor and immutable first event.
        f.stop(kill=True);f.start();f.fault();time.sleep(.06)
        assert len(f.events())==1
        assert original=={n:(event/n).read_bytes() for n in original}
        f.seq+=5;f.send('after intentional sequence gap')
        wait_for(lambda: b'sequence gap' in (f.base/'var/run/e80-capture/kernel').read_bytes())
        # Distinct incidents after a simulated quiet interval; retain only three.
        sentinel=event.parent/'do-not-delete';sentinel.write_text('owner data')
        for _ in range(3):
            before=f.events();newseq=f.fault(jump=301_000_000)
            wait_for(lambda: any(p.name.endswith('-'+str(newseq)) for p in f.events()))
            current=next(p for p in f.events() if p.name.endswith('-'+str(newseq)))
            wait_for(lambda: (current/'post.txt').exists())
            assert len(f.events())<=3
        assert sentinel.read_text()=='owner data'
        assert not event.exists(), 'oldest completed bundle not retired at quota'
        print('PASS prehistory/first fault/endpoint/paired post/immutability/wrap/respawn/gaps/singleton/concurrent ack/retention')
    finally: f.close()
    f=Fixture(temp/'b',binary,reserve_kib=4294967295,retry_ms=80)
    try:
        f.fault();wait_for(lambda: 'error=28' in (f.base/'var/run/e80-capture/status').read_text())
        assert f.freeze().returncode!=0
        assert not f.events(), 'ENOSPC claimed committed evidence'
        f.counter.write_text('TOO-LATE-TO-BE-PREHISTORY\n');time.sleep(.2)
        f.stop(kill=True)
        f.options=[('1' if x=='4294967295' else x) for x in f.options]
        f.start();wait_for(lambda: len(f.events())==1)
        event=f.events()[0];wait_for(lambda: (event/'ready.txt').exists())
        assert b'BEFORE-FAULT' in (event/'pre.txt').read_bytes()
        assert b'TOO-LATE-TO-BE-PREHISTORY' not in (event/'pre.txt').read_bytes()
        assert f.freeze().returncode==0
        print('PASS ENOSPC explicit failure, pinned first data and bounded retry after recovery/respawn')
    finally:f.close()
    # Saturated sources remain bounded; a non-readable FIFO must not hang reads.
    f=Fixture(temp/'c',binary)
    try:
        f.counter.write_text('x'*20000)
        fifo=f.counter.parent/'runtime-pm';os.mkfifo(fifo)
        time.sleep(.08);f.fault();wait_for(lambda: len(f.events())==1)
        event=f.events()[0];wait_for(lambda: (event/'ready.txt').exists())
        pre=(event/'pre.txt').read_bytes()
        assert b'truncated-or-exact-cap' in pre
        assert b'read-error' in pre or b'read-bytes=0' in pre
        assert len(pre)<=24*8192
        for i in range(75): f.send('k'*1900)
        time.sleep(.08)
        assert (f.base/'var/run/e80-capture/kernel').stat().st_size<=131072
        assert f.process.poll() is None
        print('PASS oversized inputs/read FIFO deadline/kernel and sample hard caps')
    finally:f.close()
    # Incomplete owned remnants must not permanently block all future capture.
    f=Fixture(temp/'d',binary)
    try:
        disk=f.base/'overlay/log/e80-capture';disk.mkdir(parents=True)
        for seq in range(1,4):
            event=disk/f'event-{BOOT}-{seq}';event.mkdir();(event/'meta.txt').write_text('interrupted initial write\n')
            time.sleep(.01)
        f.fault();wait_for(lambda: any((p/'ready.txt').exists() for p in f.events()))
        assert len(f.events())==3
        assert sum(1 for p in f.events() if not (p/'ready.txt').exists())==2
        print('PASS incomplete owned retention bounded without permanent capture lockout')
    finally:f.close()
    # Crash during a later post window must not reuse an earlier post checkpoint.
    f=Fixture(temp/'e',binary,post_ms=500,sample_ms=200)
    try:
        f.fault();f.counter.write_text('OLD-POST-ONLY\n');wait_for(lambda: len(f.events())==1)
        first=f.events()[0];wait_for(lambda: (first/'post.txt').exists())
        assert b'OLD-POST-ONLY' in (first/'post.txt').read_bytes()
        f.counter.write_text('NEW-POST-SAMPLE\n')
        seq=f.fault(jump=301_000_000)
        wait_for(lambda: any(p.name.endswith('-'+str(seq)) for p in f.events()))
        later=next(p for p in f.events() if p.name.endswith('-'+str(seq)))
        wait_for(lambda: (later/'ready.txt').exists())
        for _ in range(90):f.send('w'*1900)
        f.send('NEW-POST-TAIL');time.sleep(.22)
        f.stop(kill=True);f.start()
        wait_for(lambda: (later/'post.txt').exists())
        text=(later/'post.txt').read_text()
        assert 'OLD-POST-ONLY' not in text
        assert 'NEW-POST-TAIL' in text
        assert 'checkpoint missing/mismatched' not in text
        assert 'restarted' in text
        print('PASS crash during later post window: tagged checkpoint, explicit restart gap')
    finally:f.close()
    # More than one drain batch of cold-start backlog must remain historical.
    base=temp/'f';base.mkdir()
    for name in ('dev','proc/sys/kernel/random'): (base/name).mkdir(parents=True,exist_ok=True)
    (base/'proc/sys/kernel/random/boot_id').write_text(BOOT+'\n')
    lines=[f'6,{i},{i},-;old boot message\n' for i in range(1,4200)]
    lines.append('6,4200,4200,-;mt7615e 0001:01:00.0: Message 000049ed (seq 1) timeout\n')
    (base/'dev/kmsg').write_text(''.join(lines))
    process=subprocess.Popen([str(binary),'--root',str(base),'--sample-ms','20'],stderr=subprocess.DEVNULL)
    try:
        wait_for(lambda: (base/'var/run/e80-capture/kernel').exists())
        time.sleep(.15)
        assert not list((base/'overlay/log/e80-capture').glob('event-*'))
        assert b'historical timeout' in (base/'var/run/e80-capture/kernel').read_bytes()
        print('PASS large cold-start backlog does not masquerade as fresh fault')
    finally:process.terminate();process.wait(timeout=3)
    # A reboot after staging a fourth event cannot grow retention to four forever.
    f=Fixture(temp/'i',binary)
    try:
        f.stop();disk=f.base/'overlay/log/e80-capture';disk.mkdir(parents=True)
        for seq in range(1,4):
            event=disk/f'event-{BOOT}-{seq}';event.mkdir();(event/'meta.txt').write_text('prior incident\n')
        pending=disk/f'.pending-event-{BOOT}-4';pending.mkdir();(pending/'meta.txt').write_text('interrupted replacement\n')
        f.start();wait_for(lambda: not pending.exists())
        assert len(f.events())==3
        f.fault();wait_for(lambda: any((p/'ready.txt').exists() for p in f.events()))
        assert len(f.events())==3
        print('PASS interrupted fourth staging respects total retained-event quota across restart')
    finally:f.close()
    # Inject real directory-fsync failures into the dynamically linked host process.
    if 'E80_CAPTURE_BINARY' not in os.environ:
        hook=temp/'faults.c';library=temp/'faults.so'
        hook.write_text(r'''
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int fsync(int fd) {
    static int (*real)(int);if(!real)real=dlsym(RTLD_NEXT,"fsync");
    const char *flag=getenv("E8_FAIL_FLAG"),*target=getenv("E8_FAIL_PATH");
    char link[64],path[2048];snprintf(link,sizeof link,"/proc/self/fd/%d",fd);
    ssize_t n=readlink(link,path,sizeof path-1);if(n>=0)path[n]=0;
    if(flag && target && n>=0 && !strcmp(path,target) && !access(flag,F_OK)){errno=EIO;return -1;}
    return real(fd);
}
''')
        subprocess.run(['cc','-shared','-fPIC',str(hook),'-ldl','-o',str(library)],check=True)
        f=Fixture(temp/'g',binary,retry_ms=80,post_ms=400)
        try:
            f.stop();flag=f.base/'fail-sync';flag.write_text('fail parent directory sync')
            disk=f.base/'overlay/log/e80-capture'
            f.extra_env={'LD_PRELOAD':str(library),'E8_FAIL_FLAG':str(flag),'E8_FAIL_PATH':str(disk)}
            f.start();f.fault();wait_for(lambda: len(f.events())==1)
            event=f.events()[0];wait_for(lambda: (event/'ready.txt').exists())
            assert f.freeze().returncode!=0, 'acknowledged unsynced publication'
            time.sleep(.15);assert f.freeze().returncode!=0, 'retry skipped failed parent sync'
            flag.unlink();wait_for(lambda: f.freeze().returncode==0)
            print('PASS directory fsync failure: no false durability ack; retry re-syncs parent')
        finally:f.close()
        f=Fixture(temp/'h',binary,retry_ms=80)
        try:
            f.stop();flag=f.base/'fail-post-sync';flag.write_text('fail post directory sync')
            disk=f.base/'overlay/log/e80-capture'
            f.extra_env={'LD_PRELOAD':str(library),'E8_FAIL_FLAG':str(flag),'E8_FAIL_PATH':str(disk/f'event-{BOOT}-11')}
            f.start();f.fault();wait_for(lambda: len(f.events())==1)
            event=f.events()[0];wait_for(lambda: (event/'post.txt').exists())
            wait_for(lambda: 'error=5' in (f.base/'var/run/e80-capture/status').read_text())
            f.fault(jump=301_000_000);time.sleep(.12)
            assert len(f.events())==1, 'abandoned an uncommitted post checkpoint'
            flag.unlink();wait_for(lambda: 'error=0' in (f.base/'var/run/e80-capture/status').read_text())
            f.fault(jump=301_000_000);wait_for(lambda: len(f.events())==2)
            print('PASS failed post commit pinned until retry; later incident cannot silently replace it')
        finally:f.close()
print('PASS capture checks; no live radio/device operations')
