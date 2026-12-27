#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Execute the pinned WPDMA setup and restart code with a synthetic register."""
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

src = Path(sys.argv[1]) / 'mt7615'
patch = Path(__file__).resolve().parents[1] / 'patches/experimental/109-mt7663-dma-config.patch'
original = (src / 'dma.c').read_bytes()
assert sha256(original).hexdigest() == 'bf5cdf550f6bfb753fbffd1949f0d10c951c3bc503133c11d2749e20b5bcb232'
regs = '\n'.join(line for line in (src / 'regs.h').read_text().splitlines()
                 if line.startswith('#define MT_WPDMA_GLO_CFG'))
pre = r'''
#include <stdbool.h>
#include <assert.h>
#include <string.h>
typedef unsigned int u32;
struct mt7615_dev { int unused; };
static unsigned reg, writes, reads, logs, logged_before, logged_after;
static int pm, chip, board, refuse;
#define IS_ENABLED(x) pm
#define is_mt7663(x) chip
#define of_machine_is_compatible(s) (board && !strcmp(s,"iskratel,innbox-e80"))
#define BIT(x) (1U<<(x))
#define GENMASK(h,l) ((~0U<<(l)) & (~0U>>(31-(h))))
#define mt76_rr(dev,r) (++reads,reg)
#define mt76_wr(dev,r,val) do { ++writes; if (!refuse) reg=(val); } while (0)
#define mt76_rmw_field(dev,r,mask,v) (reg=(reg&~(mask))|((v)<<__builtin_ctz(mask)))
#define dev_info_ratelimited(d,fmt,a,b) do { ++logs; logged_before=(a); logged_after=(b); } while (0)
#define mt76_set(dev,r,val) (reg|=(val))
'''
main = r'''
int main(void) {
    struct mt7615_dev d={0};
    const unsigned bits[]={4,5,10,11,12,28,0,1,2,3,24,9,22,23,6,31};
    for (unsigned scope=0; scope<8; ++scope) {
        pm=scope&1; chip=scope&2; board=scope&4;
        bool target=scope==6;
        refuse=0; reg=~0U; cold(&d);
        assert(reg==(target ? 0x10001e70 : 0x10401e70));
        for (unsigned i=0;i<65536;++i) {
            reg=0;
            for(int j=0;j<16;++j) if(i & BIT(j)) reg|=BIT(bits[j]);
            unsigned initial=reg;
            bool change=target && !(initial&0x0100000f) && (initial&0x10001c30)!=0x10001c30;
            for(refuse=0;refuse<2;++refuse) {
                reg=initial; writes=reads=logs=0;
                restart(&d);
                unsigned expected=change&&!refuse ? initial|0x10001c30 : initial;
                assert(writes==change && reads==target+change && logs==target);
                assert(!target || (logged_before==initial && logged_after==expected));
                assert(reg==(expected|0x45));
            }
        }
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / 'mt7615/dma.c'
    path.parent.mkdir()
    path.write_bytes(original)
    sp.run(['patch', '-s', '-F0', '-p1', '-i', patch], cwd=root, check=True)
    s = path.read_text()
    helper = s[s.index('static bool mt7663_e80_dma'):s.index('void mt7615_dma_start')]
    start = s[s.index('void mt7615_dma_start'):s.index('int mt7615_dma_init')]
    init = s[s.index('int mt7615_dma_init'):]
    cold = init[init.index('mt76_wr(dev, MT_WPDMA_GLO_CFG'):init.index('if (is_mt7615(')]
    code = pre + regs + '\n' + helper + 'void cold(struct mt7615_dev *dev) {\n' + cold + '}\n'
    code += start[:start.index('if (is_mt7622(')].replace('mt7615_dma_start','restart') + '}\n' + main
    sp.run(['cc','-std=c11','-Wall','-Werror','-fsanitize=undefined','-x','c','-',
            '-o',root/'test'], input=code, text=True, check=True, cwd=root)
    sp.run([root/'test'],check=True,cwd=root)
    print('PASS cold configuration and 1,048,576 mocked restart/readback combinations')
