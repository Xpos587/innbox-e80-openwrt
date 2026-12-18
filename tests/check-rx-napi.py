#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run pinned mt76_dma_cleanup before/after 105 with instrumented queue mocks."""
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

patch = Path(__file__).resolve().parents[1] / 'patches/experimental/105-mt76-e80-disable-rx-napi.patch'
orig = (Path(sys.argv[1]) / 'dma.c').read_bytes()
assert sha256(orig).hexdigest() == 'e07630bbc96b237c4696186b1e9ff30776404ac32401f8566c5165c9db61458e'
pre = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
struct poller { int enabled, deleted; };
struct mt76_queue { int ndesc, rro; struct poller *page_pool; };
struct mt76_phy { int q_tx[1]; };
struct mt76_dev {
    struct mt76_phy *phys[1]; int q_mcu[1];
    struct poller napi[4], tx_napi;
    struct mt76_queue q_rx[4];
};
static int board, mmio, chip, warnings, drains, expected;
#define ARRAY_SIZE(x) ((int)(sizeof(x)/sizeof(*(x))))
#define mt76_for_each_q_rx(dev,i) for(i=0;i<4;i++) if((dev)->q_rx[i].ndesc)
#define mt76_queue_is_wed_rro(q) ((q)->rro)
#define mt76_is_mmio(dev) mmio
#define mt76_chip(dev) chip
#define of_machine_is_compatible(s) board
#define mt76_worker_disable(p) ((void)0)
#define mt76_dma_tx_cleanup(...) assert(drains==expected+1)
#define mt76_dma_rx_cleanup(d,q) assert((q)->page_pool->deleted)
#define mtk_wed_device_active(p) 0
#define mtk_wed_device_detach(p) ((void)0)
#define mt76_free_pending_txwi(p) ((void)0)
#define mt76_free_pending_rxwi(p) ((void)0)
#define free_netdev(p) ((void)0)
static void napi_disable(struct poller *p) {
    assert(p->enabled && !p->deleted);
    p->enabled=0; drains++;
}
static void netif_napi_del(struct poller *p) {
    assert(!p->deleted); p->deleted=1; warnings+=p->enabled;
}
static void page_pool_destroy(struct poller *p) {
    assert(p->deleted); warnings+=p->enabled;
}
'''
post = r'''
static void check(int id, int e80, int pci, int target) {
    struct mt76_dev d={0};
    board=e80; mmio=pci; chip=id; warnings=drains=0;
    expected=target && PATCHED ? 2 : 0;
    d.tx_napi.enabled=1;
    for(int i=0;i<4;i++) {
        d.q_rx[i].ndesc=i!=1; /* sparse */
        d.q_rx[i].rro=i==3; /* no NAPI enabled */
        d.q_rx[i].page_pool=&d.napi[i];
        d.napi[i].enabled=target && (i==0 || i==2);
    }
    mt76_dma_cleanup(&d);
    assert(d.tx_napi.deleted && !d.napi[1].deleted);
    assert(d.napi[0].deleted && d.napi[2].deleted);
    assert(warnings==((target && !PATCHED) ? 4 : 0));
}
int main(void) {
    check(0x7603,1,1,1); check(0x7663,1,1,1);
    check(0x7663,0,1,0); check(0x7663,1,0,0); check(0x7915,1,1,0);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'dma.c'
    src.write_bytes(orig)
    for patched in (0, 1):
        if patched:
            sp.run(['patch', '-p1', '--fuzz=0', '-i', str(patch)], cwd=tmp, check=True)
        body = src.read_text()
        code = body[body.index('void mt76_dma_cleanup('):body.index('EXPORT_SYMBOL_GPL(mt76_dma_cleanup)')]
        exe = Path(tmp) / 'test'
        sp.run(['cc', '-std=c11', '-Wall', '-Werror', f'-DPATCHED={patched}', '-x', 'c', '-', '-o', str(exe)],
               input=pre+code+post, text=True, check=True)
        sp.run([str(exe)], check=True)
        print('PASS:', 'patched teardown order and scope' if patched else 'stock warning predicates')
