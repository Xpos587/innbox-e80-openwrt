#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the diagnostic functions from patch 106 against synthetic RX rings."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import subprocess
import sys

patch = Path(__file__).resolve().parents[1]/'patches/experimental/106-mt7663-timeout-rx.patch'
source = (Path(sys.argv[1])/'mt7615/mcu.c').read_bytes()
assert hashlib.sha256(source).hexdigest() == '24bda94137d47d52cce25e6e1848a5cb6bd1e1775aa04ba5841d069ceb2e3013'
mock = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint16_t u16;
typedef uint32_t u32;
enum { MT76_STATE_RUNNING, MT76_STATE_INITIALIZED, MT76_STATE_MCU_RUNNING,
       MT76_STATE_SUSPEND, MT76_REMOVED, MT76_RESET, MT76_MCU_RESET, MT76_STATE_PM };
enum { MT_RXQ_MAIN, MT_RXQ_MCU };
#define BIT(i) (1U << (i))
#define MT_DMA_CTL_DMA_DONE BIT(31)
#define NAPI_STATE_SCHED 0
#define test_bit(i,p) (!!(*(p) & BIT(i)))
#define atomic_read(p) (*(p))
#define READ_ONCE(x) (x)
#define mt76_is_mmio(d) ((d)->mmio_ok)
#define is_mt7663(d) ((d)->chip_ok)
#define of_machine_is_compatible(name) (board && !strcmp(name,"iskratel,innbox-e80"))
struct mt76_desc { u32 ctrl; };
struct mt76_queue { struct mt76_desc *desc; u16 tail; int ndesc,queued; };
struct mt76_dev {
    struct {unsigned long state;} phy,napi[2];
    struct {u32 irqmask;} mmio;
    int mmio_ok,chip_ok,bus_hung;
    struct mt76_queue q_rx[2];
};
static int board=1, calls;
static struct mt76_queue *moving;
static char line[160];
#define dev_info_ratelimited(d,...) do { calls++; snprintf(line,sizeof(line),__VA_ARGS__); } while (0)
static u32 le32_to_cpu(u32 val) {
    if (moving) moving->tail++;
    return __builtin_bswap32(val);
}
'''
main = r'''
int main(void) {
    struct mt76_desc desc[2]={{0},{0x80}};
    struct mt76_dev d={.phy={7},.mmio={3},.mmio_ok=1,.chip_ok=1,
      .napi={{1},{0}},.q_rx={{desc,0,2,1},{desc,1,2,1}}};
    mt7615_e80_timeout(&d,3);
    assert(calls==1 && !strcmp(line,"E80 RX seq=3 ddone=0/1 irqmask=00000003 napi=1/0\n"));
    for (int i=0;i<8;i++) { d.phy.state=7^BIT(i); mt7615_e80_timeout(&d,3); }
    d.phy.state=7; d.bus_hung=1; mt7615_e80_timeout(&d,3);
    d.bus_hung=0; d.chip_ok=0; mt7615_e80_timeout(&d,3);
    d.chip_ok=1; d.mmio_ok=0; mt7615_e80_timeout(&d,3);
    d.mmio_ok=1; board=0; mt7615_e80_timeout(&d,3);
    assert(calls==1);
    struct mt76_queue *q=&d.q_rx[0];
    moving=q; assert(mt7615_e80_ddone(q)==-1); moving=NULL;
    q->tail=2; assert(mt7615_e80_ddone(q)==-1);
    q->tail=1; q->queued=0; assert(mt7615_e80_ddone(q)==-1);
    q->queued=1; q->desc=NULL; assert(mt7615_e80_ddone(q)==-1);
}
'''
with TemporaryDirectory() as tmp:
    base=Path(tmp)
    (base/'mt7615').mkdir()
    src=base/'mt7615/mcu.c'
    src.write_bytes(source)
    subprocess.run(['patch','-p1','--fuzz=0','-i',patch],cwd=base,check=True)
    code=src.read_text()
    helpers=code[code.index('static int mt7615_e80_ddone'):code.index('int mt7615_mcu_parse_response')]
    assert 'mt7615_e80_timeout(mdev, seq);' in code
    assert not any(s in helpers for s in ('mt76_rr(', 'mt76_wr(', 'schedule(', 'writel(', 'readl('))
    (base/'test.c').write_text(mock+helpers+main)
    subprocess.run(['cc','-Wall','-Werror',base/'test.c','-o',base/'test'],check=True)
    subprocess.run([base/'test'],check=True,timeout=3)
    print('PASS big-endian DDONE, queue bounds, moving tail, lifecycle and board gates')
