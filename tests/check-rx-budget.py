#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise real RX poll/process functions with simulated outstanding refill."""
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

patch = Path(__file__).resolve().parents[1]/'patches/experimental/111-econet-rx-zero-budget.patch'
source = (Path(sys.argv[1])/'econet_qdma.c').read_bytes()
assert hashlib.sha256(source).hexdigest() == '9a9583194a4636b35c24fb4bb82161d4719ab04e9cde4a6dc89d1e5f9c9b369e'

mock = r'''
#include <assert.h>
#include <stdbool.h>
typedef unsigned u32;
enum dma_data_direction { RX };
struct napi_struct { int dummy; };
struct en75_q_rx {
    struct napi_struct napi;
    struct en75_qdma *qdma;
    int ndesc, cpu_i, next_to_clean;
};
struct en75_qdma { struct en75_q_rx q_rx[1]; };
union en75_irq_purpose { int word; };
union irq_bit { int word; };
static int hw, fills, reads, packets, completes, masks, fail;
#define container_of(p,t,f) ((t *)(p))
#define page_pool_get_dma_dir(p) (reads++, RX)
#define en75_rreg(r) hw
#define IRQ_PURPOSE(a,b,c) ((union en75_irq_purpose){c})
#define en751221_irq_bit(p) ((union irq_bit){(p).word})
#define en75_qdma_set_irqmask(q,b,v) do {assert(!(b).word && (v)); masks++;} while(0)
#define napi_complete(n) (++completes)
#define en75_qdma_rx_process_one(q,i,d) do { assert((d)==RX); packets++; } while(0)
static void en75_fill_rx_queue(struct en75_q_rx *q, int end) {
    fills++;
    if (!fail) q->cpu_i=(end+q->ndesc-1)%q->ndesc;
}
'''
main = r'''
int main(void) {
    struct en75_qdma dev={0};
    struct en75_q_rx *q=dev.q_rx;
    q->qdma=&dev; q->ndesc=128; q->cpu_i=125; hw=q->next_to_clean=127;
    assert(en75_qdma_rx_napi_poll(&q->napi,0)==0);
    assert(!completes && !packets && !masks);
    assert(fills==OLD && reads==OLD && q->cpu_i==125+OLD);
    hw=1; fail=1;
    assert(en75_qdma_rx_napi_poll(&q->napi,2)==2);
    assert(packets==2 && !completes && !masks && q->next_to_clean==1);
    assert(en75_qdma_rx_napi_poll(&q->napi,8)==8);
    assert(packets==2 && !completes && !masks);
    fail=0;
    assert(en75_qdma_rx_napi_poll(&q->napi,8)==0);
    assert(packets==2 && completes==1 && masks==1 && q->cpu_i==0);
}
'''
with TemporaryDirectory() as tmp:
    base = Path(tmp)
    src = base/'econet_qdma.c'
    src.write_bytes(source)
    for old in (1, 0):
        if not old:
            subprocess.run(['patch', '-p1', '--fuzz=0', '-i', patch], cwd=base, check=True)
        code = src.read_text()
        def function(name):
            start = code.index('static int en75_qdma_rx_'+name+'(')
            return code[start:code.index('\n}', start)+2]+'\n'
        (base/'test.c').write_text(mock+function('process')+function('napi_poll')+main)
        subprocess.run(['cc','-Wall','-Werror',f'-DOLD={old}',base/'test.c','-o',base/'test'],check=True)
        subprocess.run([base/'test'],check=True,timeout=3)
        print('PASS', 'original zero-budget refill reproduced' if old else 'zero-budget isolation, wrap, retry and rearm')
