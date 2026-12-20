#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the actual patch 107 timer and ring checks on synthetic big-endian RX state."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

patch = Path(__file__).resolve().parents[1] / 'patches/experimental/107-mt7663-repoll-rx.patch'
base = Path(sys.argv[1]) / 'mt7615'
inputs = {
    'mmio.c': '3153ef44a245c56807bde2639dae1dfde02523bec126a64544841fc6758550f6',
    'mt7615.h': '85d8c8694145c77c1bace13c95b66e151ec7f89278b01b0a0800282db88731de',
    'pci_init.c': '556106cef6cdab4de56913bb29b290f271d06f2f818411e8265e104e39657666',
}
mock = r'''
#include <assert.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint32_t __le32;
enum { MT_RXQ_MAIN, MT_RXQ_MCU };
enum { MT76_STATE_RUNNING, MT76_STATE_REGISTERED, MT76_STATE_INITIALIZED,
       MT76_STATE_MCU_RUNNING, MT76_STATE_SUSPEND, MT76_REMOVED, MT76_RESET,
       MT76_MCU_RESET, MT76_STATE_PM, MT76_STATE_POWER_OFF, MT76_RESTART,
       MT76_STATE_WED_RESET, STATE_COUNT };
#define BIT(n) (1UL << (n))
#define MT_DMA_CTL_DMA_DONE BIT(31)
#define MT7615_FIRMWARE_V2 2
#define READ_ONCE(x) (x)
#define atomic_read(p) (*(p))
#define container_of(p,type,field) ((type *)((char *)(p) - offsetof(type,field)))
#define timer_container_of(v,t,field) container_of(t,__typeof__(*(v)),field)
#define IS_ENABLED(x) (pm_build)
#define is_mt7663(d) ((d)->chip_ok)
#define of_machine_is_compatible(s) (board && !strcmp(s,"iskratel,innbox-e80"))
#define msecs_to_jiffies(ms) ((ms)/10)
struct mt76_desc { u32 ctrl, buf0; };
struct mt76_queue { struct mt76_desc *desc; u16 tail; int ndesc, queued; };
struct napi_struct { bool scheduled, disabling, lose; unsigned attempts; };
struct mt76_dev {
    unsigned long state;
    int chip_ok, bus_hung;
    struct mt76_queue q_rx[2];
    struct napi_struct napi[2];
};
struct mt7615_dev {
    union { struct mt76_dev mt76; struct { unsigned long state; } mphy; };
    unsigned char fw_ver;
};
struct timer_list { void (*fn)(struct timer_list *); unsigned expires; };
static unsigned jiffies, stops, active, notices;
static bool board=true, pm_build;
static char msg[96];
static struct mt76_queue *move;
#define dev_info(d,s) do { assert(!strcmp(s,"E80 RX repoll v1 active\n")); active++; } while (0)
#define dev_info_ratelimited(d,...) do { notices++; snprintf(msg,sizeof(msg),__VA_ARGS__); } while (0)
#define napi_is_scheduled(n) ((n)->scheduled)
#define napi_disable_pending(n) ((n)->disabling)
#define timer_setup(t,cb,f) ((t)->fn=(cb))
static bool napi_schedule(struct napi_struct *n) {
    assert(!n->scheduled && !n->disabling);
    n->attempts++;
    return !n->lose;
}
static u32 le32_to_cpu(u32 ctrl) {
    if (move) { move->tail++; move=NULL; }
    return __builtin_bswap32(ctrl);
}
static void mod_timer(struct timer_list *t, unsigned expires) {
    assert(t->fn && expires == jiffies + 25);
    t->expires=expires;
}
static void timer_shutdown_sync(struct timer_list *t) {
    assert(t->fn); t->fn=NULL; stops++;
}
static void tick(struct timer_list *t) {
    assert(t->fn && t->expires == jiffies + 25);
    jiffies=t->expires; t->fn(t);
}
'''
run = r'''
int main(void) {
    struct mt7615_mmio_priv p={0};
    struct mt7615_dev *dev=&p.dev;
    struct mt76_dev *d=&dev->mt76;
    struct timer_list *t=&p.rx_timer;
    struct mt76_queue *q=d->q_rx;
    struct napi_struct *n=d->napi;
    struct mt76_desc rx[2]={{0x80,1},{0x80,2}}, mcu[2]={{0,3},{0,4}};
    q[0]=(struct mt76_queue){rx,0,2,1}; q[1]=(struct mt76_queue){mcu,1,2,1};
    dev->fw_ver=2; d->state=15;
    mt7615_e80_rx_start(dev); mt7615_e80_rx_stop(dev); assert(!t->fn);
    d->chip_ok=1; board=false;
    mt7615_e80_rx_start(dev); mt7615_e80_rx_stop(dev); assert(!t->fn);
    board=true; pm_build=true;
    mt7615_e80_rx_start(dev); mt7615_e80_rx_stop(dev); assert(!t->fn && !stops);
    pm_build=false; mt7615_e80_rx_start(dev); assert(t->fn);
    for (int i=0;i<STATE_COUNT;i++) {
        d->state=15 ^ BIT(i); tick(t); tick(t);
    }
    d->state=15; d->bus_hung=1; tick(t); tick(t); d->bus_hung=0;
    dev->fw_ver=3; tick(t); tick(t); dev->fw_ver=0; tick(t); tick(t);
    assert(!active && !n->attempts);
    dev->fw_ver=2; tick(t); assert(active==1 && !n->attempts);
    d->state|=BIT(MT76_RESET); tick(t); d->state=15; tick(t);
    n->scheduled=true; tick(t); n->scheduled=false; tick(t);
    n->disabling=true; tick(t); n->disabling=false; tick(t);
    q->tail=1; tick(t); q->tail=0; tick(t);
    move=q; tick(t); assert(q->tail==1 && !move && !n->attempts);
    tick(t); assert(!n->attempts); tick(t);
    assert(n->attempts==1 && notices==1 && !strcmp(msg,"E80 RX repoll ring=0 tail=1 scheduled=1\n"));
    n->scheduled=true; tick(t); n->scheduled=false;
    for (int i=0;i<100;i++) tick(t);
    assert(n->attempts==1 && !n[1].attempts && active==1);
    mcu[1].ctrl=0x80; tick(t); assert(!n[1].attempts); tick(t);
    assert(n[1].attempts==1 && !strcmp(msg,"E80 RX repoll ring=1 tail=1 scheduled=1\n"));
    rx[1].ctrl=0x80000000; tick(t); tick(t); rx[1].ctrl=0x80; tick(t);
    assert(n->attempts==1); n->lose=true; tick(t); n->lose=false; tick(t); tick(t);
    assert(n->attempts==2 && notices==3 && !strcmp(msg,"E80 RX repoll ring=0 tail=1 scheduled=0\n"));
    q->tail=0; tick(t); tick(t); assert(n->attempts==3 && notices==4);
    q->desc=NULL; tick(t); tick(t); q->desc=rx;
    q->tail=2; tick(t); tick(t); q->tail=0;
    q->ndesc=0; tick(t); tick(t); q->ndesc=2;
    q->queued=-1; tick(t); tick(t); q->queued=0; tick(t); tick(t);
    q->queued=1; tick(t); assert(n->attempts==3); tick(t);
    assert(n->attempts==4 && n[1].attempts==1 && notices==5 && active==1);
    assert(rx[0].ctrl==0x80 && rx[1].ctrl==0x80 && q->tail==0 && q->queued==1);
    /* Same index after refill: a different buffer or control word starts over. */
    rx[0].buf0++; tick(t); rx[0].buf0++; tick(t); assert(n->attempts==4);
    tick(t); assert(n->attempts==5);
    rx[0].ctrl=0x180; tick(t); assert(n->attempts==5); tick(t); assert(n->attempts==6);
    d->state|=BIT(MT76_RESET); tick(t); d->state=15; tick(t); assert(n->attempts==6);
    tick(t); assert(n->attempts==7);
    mt7615_e80_rx_stop(dev); assert(stops==1 && !t->fn);
}
'''
with TemporaryDirectory() as tmp:
    work = Path(tmp)
    target = work / 'mt7615'
    target.mkdir()
    for filename, digest in inputs.items():
        data = (base / filename).read_bytes()
        assert sha256(data).hexdigest() == digest, filename
        (target / filename).write_bytes(data)
    subprocess.run(['patch', '-p1', '--fuzz=0', '-i', patch], cwd=work, check=True)
    code = (target / 'mmio.c').read_text()
    helpers = code[code.index('struct mt7615_e80_ring {'):code.index('static void\nmt7615_rx_poll_complete')]
    assert 'sizeof(struct mt7615_mmio_priv)' in code
    assert 'goto err_free_irq;\n\n\tmt7615_e80_rx_start(dev);' in code
    removal = (target / 'pci_init.c').read_text().split('void mt7615_unregister_device(')[1]
    assert removal.index('mt7615_e80_rx_stop(dev);') < removal.index('mt7615_wait_for_mcu_init(dev)')
    assert not any(s in helpers for s in ('mt76_rr(', 'mt76_wr(', 'readl(', 'writel(', 'mt76_mcu_', 'napi_disable('))
    (work / 'test.c').write_text(mock + helpers + run)
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', work / 'test.c', '-o', work / 'test'], check=True)
    subprocess.run([work / 'test'], check=True, timeout=5)
    print('PASS 107: gate, timer, two idle samples, big-endian DDONE, busy/reset, moving tail, bounds, race, latch, stop')
