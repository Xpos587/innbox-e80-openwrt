#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Apply the experimental patch to a pinned mt76 tree and test real wait code."""
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

patch = Path(__file__).resolve().parents[1] / 'patches/experimental/104-mt76-e80-recheck-mcu-irq.patch'
orig = (Path(sys.argv[1]) / 'mcu.c').read_bytes()
assert sha256(orig).hexdigest() == 'e0c3fc3323c0482afbd3a943676e5091e5832da4a1e2f711303183f886f4c79a'
pre = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <limits.h>
#define HZ 100
#define time_after(a,b) ((long)((b)-(a))<0)
#define time_before(a,b) time_after(b,a)
#define EXPORT_SYMBOL_GPL(x)
enum { MT76_STATE_INITIALIZED, MT76_STATE_RUNNING, MT76_STATE_MCU_RUNNING,
       MT76_MCU_RESET, MT76_RESET, MT76_REMOVED, MT76_STATE_SUSPEND };
struct mt76_dev { struct { unsigned state; } phy; int bus_hung; };
struct sk_buff { int dummy; } response;
static unsigned long jiffies;
static int kicks, mode, board, mmio, chip, ready;
#define mt76_is_mmio(dev) mmio
#define mt76_chip(dev) chip
#define of_machine_is_compatible(s) board
#define atomic_read(p) (*(p))
#define test_bit(bit,p) (*(p) & (1u<<(bit)))
#define skb_queue_empty(p) (!ready)
#define skb_dequeue(p) (ready ? &response : NULL)
#define tasklet_schedule(p) do { kicks++; if(mode==1) ready=1; } while(0)
#define wait_event_timeout(q,condition,t) do { \
    unsigned long dt=(t); assert(dt<=2000); \
    if (!(condition)) { \
        if (mode==2) { ready=1; jiffies++; } \
        else jiffies+=dt; \
        if (mode==3) dev->phy.state |= 1u<<MT76_MCU_RESET; \
        if (mode==4) dev->bus_hung=1; \
    } \
} while(0)
'''
post = r'''
static void check(unsigned long start, unsigned long budget, int scenario,
                  unsigned state, int expected, unsigned long duration) {
    struct mt76_dev d = { .phy.state=state };
    ready=kicks=0; mode=scenario; jiffies=start;
    struct sk_buff *skb=mt76_e80_wait_response(&d,start+budget);
    assert(kicks==expected && jiffies-start==duration);
    assert(!!skb == (scenario==2 || (scenario==1 && expected)));
}
int main(void) {
    board=mmio=1; chip=0x7663;
    check(0,2000,1,7,1,100); /* pending interrupt */
    check(ULONG_MAX-50,2000,1,7,1,100);
    check(ULONG_MAX-50,2000,0,7,1,2000); /* dead MCU */
    check(42,2000,2,7,0,1); /* quick reply */
    check(42,2000,3,7,0,100); /* reset during first wait */
    check(42,2000,4,7,0,2000); /* bus failure */
    check(42,100,0,7,0,100);
    check(42,0,0,7,0,0);
    for (unsigned i=0; i<128; ++i)
        if (i!=7) check(0,2000,0,i,0,(i & (1u<<MT76_MCU_RESET)) ? 0 : 2000);
    chip=0x7615; check(0,2000,0,7,0,2000);
    chip=0x7663; mmio=0; check(0,2000,0,7,0,2000);
    mmio=1; board=0; check(0,2000,0,7,0,2000);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'mcu.c'
    src.write_bytes(orig)
    sp.run(['patch', '-p1', '--fuzz=0', '-i', str(patch)], cwd=tmp, check=True)
    body = src.read_text()
    code = body[body.index('struct sk_buff *mt76_mcu_get_response'):body.index('void mt76_mcu_rx_event')]
    exe = Path(tmp) / 'test'
    sp.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', str(exe)],
           input=pre+code+post, text=True, check=True)
    sp.run([str(exe)], check=True)
    print('PASS: E80 wait gating, lost edge, deadline, wrap, reset and bus failure')
