#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the stock and 108 reset workers with simulated firmware events."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess as sp
import tempfile
import sys

patch = Path(__file__).resolve().parents[1] / 'patches/experimental/108-mt7663-ser-tx.patch'
source = (Path(sys.argv[1]) / 'mt7615/pci_mac.c').read_bytes()
assert sha256(source).hexdigest() == '8210523d448b57195080754e573e3834bcd28246d534f597fe921b627d52cb38'
pre = r'''
#include <assert.h>
#include <stdbool.h>
#include <string.h>
struct work_struct { int unused; };
struct desc { unsigned ctrl; };
struct mt76_queue { struct desc *desc; unsigned queued, tail, ndesc; };
#define MT_DMA_CTL_DMA_DONE (1U<<31)
#define le32_to_cpu(x) __builtin_bswap32(x)
static int snapshots;
struct mt76_phy { void *priv; int state; };
struct mt7615_phy { struct mt76_phy *mt76; };
struct mt7615_dev {
    struct { struct mt76_phy *phys[2]; struct mt76_queue q_rx[2]; } mt76;
    struct mt76_phy mphy;
    int reset_state, fw_ver;
};
static struct mt7615_dev d;
static int board, chip, stages, gated, stopped, parked, napi, done, ack, wakes, beacons;
#define container_of(...) (&d)
#define MT_BAND1 1
#define MT76_RESET 1
#define MT76_MCU_RESET 2
#define MT7615_FIRMWARE_V2 2
#define MT_MCU_CMD_STOP_PDMA 8
#define MT_MCU_CMD_RESET_DONE 1
#define MT_MCU_CMD_RECOVERY_DONE 2
#define MT_MCU_CMD_NORMAL_STATE 4
#define MT_MCU_INT_EVENT_RESET_DONE 3
#define MT_MCU_INT_EVENT_PDMA_STOPPED 1
#define MT_MCU_INT_EVENT_PDMA_INIT 2
#define READ_ONCE(x) (x)
#define is_mt7663(x) chip
#define of_machine_is_compatible(s) (board && !strcmp(s,"iskratel,innbox-e80"))
#define set_bit(b,p) (*(p) |= (b))
#define clear_bit(b,p) (*(p) &= ~(b))
#define ieee80211_stop_queues(...) (++stopped)
#define ieee80211_wake_queues(...) do { assert(done || !gated); ++wakes; --stopped; } while (0)
#define mt76_worker_disable(...) (++parked)
#define mt76_worker_enable(...) do { assert(done || !gated); --parked; } while (0)
#define mt76_for_each_q_rx(dev,i) for(i=0;i<2;i++)
#define napi_disable(...) (--napi)
#define napi_enable(...) (++napi)
#define napi_schedule(...) assert(napi==3)
#define mt7615_update_beacons(...) do { assert(done && !parked && !stopped && !d.mphy.state); ++beacons; } while (0)
#define mt7615_get_macwork_timeout(...) 1
#define ieee80211_queue_delayed_work(hw,w,t) assert((t)==1)
#define dev_info_ratelimited(dev,fmt,...) check_log(fmt, __VA_ARGS__, -1)
static inline void check_log(const char *fmt, int a, int b, int c, ...) {
    assert(gated);
    if (strstr(fmt,"pre=")) {
        assert(!napi && parked && !ack);
        assert(a==((stages&1)?1:0) && b==((stages&2)?-1:0));
        ++snapshots;
    } else {
        assert(a==!!(stages&1) && b==((stages&3)==3) && c==!!(stages&4));
    }
}
static void check_gate(void) {
    assert(napi==3);
    assert(d.mphy.state==(gated ? 3 : 0));
    assert(parked==gated && !!stopped==gated);
}
static void mt7615_hif_int_event_trigger(struct mt7615_dev *dev, int event) {
    if (event==3) { check_gate(); ++ack; }
    else assert(napi==0 && parked && dev->mphy.state==3);
}
static bool mt7615_wait_reset_state(struct mt7615_dev *dev, int stage) {
    if (stage==4) { assert(ack==1); check_gate(); ++done; }
    else assert(!napi && parked && dev->mphy.state==3);
    return stages & stage;
}
'''
post = r'''
int main(void) {
    struct mt76_phy ext = {0};
    struct mt7615_phy second = {&ext};
    ext.priv = &second;
    for (int scope=0; scope<16; scope++) for (stages=0; stages<8; stages++) {
        board=scope&1; chip=scope&2; d.fw_ver=(scope&4)?2:3;
        d.mt76.phys[1]=(scope&8)?&ext:NULL;
        gated=PATCHED && scope==7;
        struct desc main_desc = {(stages&1)?128:0}, mcu_desc = {0};
        d.mt76.q_rx[0]=(struct mt76_queue){&main_desc,1,0,1};
        d.mt76.q_rx[1]=(struct mt76_queue){&mcu_desc,1,!!(stages&2),1};
        snapshots=0;
        stopped=parked=done=ack=wakes=beacons=0; napi=3;
        d.reset_state=0; mt7615_mac_reset_work(NULL);
        assert(!ack && !wakes && !beacons);
        d.reset_state=8; mt7615_mac_reset_work(NULL);
        assert(snapshots==gated);
        assert(done==1 && ack==1 && beacons==1 && wakes==1+!!(scope&8));
        assert(napi==3 && !ext.state && !d.mphy.state && !parked && !stopped);
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src = root / 'mt7615/pci_mac.c'
    src.parent.mkdir()
    src.write_bytes(source)
    for patched in (0, 1):
        if patched:
            sp.run(['patch', '-s', '-F0', '-p1', '-i', patch], cwd=root, check=True)
        body = src.read_text().split('void mt7615_mac_reset_work(', 1)[1]
        # Ignore unrelated cleanup calls; keep both branches and all wait decisions.
        ignored = ('wake_up', 'cancel_delayed_work_sync', 'timer_delete_sync', 'cancel_work_sync',
                   re.search(r'(mt7615_\w+_put)\(dev\);', body)[1], 'idr_init', 'mt76_wr',
                   'local_bh_disable', 'local_bh_enable',
                   'mt76_txq_schedule_all', 'mt7615_mutex_acquire', 'mt7615_dma_reset',
                   'mt7615_mutex_release')
        mocks = ''.join(f'#define {name}(...) ((void)0)\n' for name in ignored)
        code = pre + mocks + 'void mt7615_mac_reset_work(' + body + post
        sp.run(['cc', '-std=c11', '-Wall', '-Werror', f'-DPATCHED={patched}', '-x', 'c',
                '-', '-o', root/'test'], input=code, text=True, cwd=root, check=True)
        sp.run([root/'test'], check=True)
        print('PASS', '108' if patched else 'stock', '16 scopes x 8 event combinations')
