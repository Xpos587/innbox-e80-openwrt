# E80 passive fault records and WAN reconnect guard

The [recorder](../runtime/usr/libexec/e80-fault) is a separate procd service.
It does not run e80mon, issue firmware commands, send probes,
restart networking, arm reboot or load modules. Stop and disable it with
`/etc/init.d/e80-fault stop` and `/etc/init.d/e80-fault disable`. The
[stall detector](MT7663-STALL.md) remains independent and passive by default.

The main loop samples local kernel counters about every 15 seconds. The last eight
lines in `/var/run/e80-fault/history` live in RAM. For each interface the
fields are RX bytes/packets/errors/drops then TX bytes/packets/errors/drops.
Use uptime and boot ID to align records; wall time can jump during NTP sync.
IRQ is the single-CPU mt7615e count. AP names assume the normal cold boot.
Packet counts can disagree across interfaces due to software forwarding.

Read `/overlay/log/e80-fault/` for saved events. A missing directory is
normal. No raw logs, addresses or client identifiers are copied. Each class
gets one automatic attempt per boot with a RAM latch, a staged file, rename
and sync. Keep the latest and one previous report per class. Maintenance,
low space (<2 MiB free), a read-only overlay or a write error can prevent
capture. A sudden hard lock or power loss can leave no record. Do not infer
health from an absent event. No flash heartbeat is used.

* timeout / burst: one / four matching MCU timeouts in the last 120 s;
  stalled: a report from the stricter e80-stall detector.
  The updated source records the most recent eight-digit MCU command as
  `mcu_last=uptime:command`. With the warning bit set, `warn_site` can retain
  the first matching kernel function and offset in the last 120 s, without
  copying the raw warning or PID. It can be unrelated to the timeout. Older
  reports cannot be used to reconstruct these fields.
* After an MCU timeout, the main loop also records cached queue indices on the
  expected MT7663 PCI device. rx_rings records ifindex and both head/tail
  pairs; tx2 records queued/head/tail. Save rxflat after at least two recent
  timeout lines and 30 seconds of equal sampled RX indices, regardless of
  TX movement. Gaps over 25 s, unavailable data or changed RX reset the
  window. Idle rings, wrap and reset can mislead; this is evidence only.
  It cannot arm recovery. The December 5 archive had five equal RX samples
  spanning 20 s while TX changed, mostly **before** the first timeout. That
  short trace alone would not trigger rxflat. The first timeout still saves
  its own report if sampled. See the finer RAM trace below.
* repoll: the latest valid [107](MT7663-STALL.md#completed-rx-repoll-standalone-one-boot)
  attempt in the last 120 s, even without an MCU timeout. The field is
  `repoll=uptime:ring:tail:scheduled` (0 main, 1 MCU; tail 0–511). A final
  1 means NAPI accepted the request, not that RX resumed. A final 0 means
  the scheduling attempt did not win. Logs are rate limited; the first
  sample to see an attempt gets one save attempt per boot. The 20 December
  board still ran the recorder from `01d919c`, without the 106/107 parsers.
* pressure: two samples below 6144 KiB available; oom: nonzero oom_kill;
  warning: kernel taint bit 9; conntrack: count at or above the limit.
* After 180 s uptime: wan / ap for three consecutive bad samples of carrier
  or PPP default route / either AP operational state; silent for three
  intervals with at least ten WAN TX packets each and no RX progress.
* For a reachable router during a partial outage, `/usr/libexec/e80-fault --mark`
  requests a separate manual snapshot once per boot. `--check` only prints.

A live carrier and default route do not prove Internet reachability. Partial
external loss and a hung AP with normal operstate can evade these triggers.
Synthetic BusyBox coverage: `uv run --offline --no-project tests/check-fault.py`
from the checkout. A native RAM fixture also exercised a fake timeout and
manual capture. Neither a physical power cut nor recovery was tested.

## Before and after a radio failure

On 27 December the recorder was updated without replacing the running 109
module. Every ~5 seconds it keeps up to 48 samples in RAM at
`/var/run/e80-fault/ticks`. Check tick uptime gaps before inferring continuity.
Each tick includes ifindex, 5 GHz RX/TX packets, MT7663/MT7603 interrupt
counts, system NET_RX/TASKLET softirqs, endpoint PCIe AER totals (correctable,
nonfatal, fatal), RX main/MCU and TX software queues (queued:head:tail).
These debugfs readers in pinned mt76 debugfs.c:57–96 read cached values,
not hardware indices. A question mark means unavailable. A missing or invalid
queue sample can leave a gap. Zero AER counts cannot rule out PCIe faults.

For timeout, burst, rxflat, warning, stalled, manual and the two delayed
reports the tick ring precedes up to 64 allowlisted kernel events from the
last 240 seconds, then the ordinary eight history rows. Align tick, event_up
and up by uptime within the same boot. Timeout records include command and
sequence, which can wrap. SER pre, DMA109 and SER result retain kernel order;
printing may be rate limited and events can be missing. Compare reception
and IRQ progress before and after each reset. A DMA109 readback covers only
the sampled register at engine start, not a continuous hardware trace.

* follow: first sample at least 60 s after observing a first timeout.
* late: independently, at least 90 s after observing a first burst.
  These timers restart with the process. Both still obey per-boot latches.
* shutdown: the K10 shutdown hook attempts a two-line marker only with the
  stall latch and report present. It does not sample the radio during shutdown.
  The helper has a 2 s timeout plus 1 s kill grace. A marker shows procd
  reached this hook, not why shutdown started or whether it finished. Its
  absence is inconclusive. The hook is not invoked on ordinary service restart.

## RX observations and driver check

The recorder reads only the cached interrupt table for QDMA0, not descriptor
or register dumps. In [econet_eth 3ba0abe](https://github.com/cjdelisle/econet_eth/tree/3ba0abe30cfa0dc1e76e41218140bc061be131fb)
see en75_irq_handler and en75_qdma_interrupts. Bit 3 counts RX chain 0
NO_DSCP interrupt observations, not lost packets. GDM1 en75_update_hw_stats
combines error, flow-control, rate-control and overflow drops. These totals
cannot be subtracted from each other. The last 32 changed intervals are in
RAM only at `/var/run/e80-fault/rx.log`. No file until a change. The two
reads are sequential, not atomic. Missing values, resets and gaps longer
than 30 seconds break continuity. The history also reports SUnreclaim and
AnonPages in KiB. None of these counters alone triggers a flash write.

On 20 December, the observed RX drop / NO_DSCP deltas included 8/1, 16/1
and 18/1. The 15 s interval ending at uptime 47,932 s showed **0/3**.
These observations do not support a fixed drop count per interrupt or
identify a cause of the Wi-Fi outages.

[Experimental patch 111](../patches/experimental/111-econet-rx-zero-budget.patch)
is **not installed**. Apply only after Ethernet patches 100–110. Linux 6.18
Documentation/networking/napi.rst forbids page-pool access with budget zero.
A pending refill can reach the allocator even when the packet loop is skipped.
Run `uv run --offline --no-project tests/check-rx-budget.py /absolute/path/to/econet-eth`
from the checkout against the pre-111 tree. The fixture uses the real poll
and process functions but mocks the allocator and hardware. Both modules
built for big-endian MIPS32r2 against 6.18.60 with the same missing
MODULE_DESCRIPTION warning. The inspected build lacks CONFIG_NETPOLL, so
its explicit zero-budget call in net/core/netpoll.c is not a demonstrated
path on this router. This is not a diagnosis of the outage or RX drops.

## Ethernet queue setup

On the inspected boot the AQM helper reached leaf 200 and rolled back to
stock mq with 256 fq_codel leaves of 1024 flows. No failed predicate was
logged; this is not evidence of the cause of an earlier outage. Previously
an ifup could retry the whole operation on every WAN reconnect. The
[hook](../runtime/etc/hotplug.d/iface/95-e80-aqm) now leaves the stock
queues intact on boot and reconnect. A single maintenance attempt requires
an explicit RAM-only opt-in; a previous attempt pointer still blocks it.
This removes the boot dependency on a particular Wi-Fi peer answering ping.
Direct manual execution of the old helper is not protected by this hook.

## Memory headroom on the inspected 128 MiB E80

The [PCP limit](../runtime/etc/sysctl.d/90-e80-pcp.conf) targets this board,
not a general OpenWrt default. Linux 6.18.60 mm/page_alloc.c:6018–6062,
6135–6146 uses the zone low watermark for the default per-CPU free-page
cache minimum and managed pages divided by eight for its maximum. With one
CPU online, 29,647 managed normal pages and OpenWrt's 16 MiB minimum reserve,
zoneinfo reported high_min=5120, high_max=3705 and count=3371. Setting the
fraction to 32 made both limits 926, retaining batch=7 and the same reserve.
Five seconds later count was 832 and MemAvailable rose from 11,096 to
20,988 KiB. The detached guard restored the default 0 and the original
bounds; the setting was then applied and saved. No forced cache eviction,
network restart or traffic stress was used. This redistributes free pages,
not a measurement of leaked memory or proof of an OOM cure. It was not a
stress test. To revert, remove the dedicated file and
restore vm.percpu_pagelist_high_fraction to 0; do not lower min_free_kbytes.

After reapplying the limit, 61 retained readings in `/var/run/e80-memory/history.log`
spanned uptime 45,356.33–48,995.28 s. MemAvailable was 21,756–22,076 KiB in
those samples. A later reading at 49,491 s was 20,408 KiB. These are sampled
values, not a minimum for the whole boot or a guarantee under load.

At uptime 244 s after the [subsequent reboot](VALIDATION.md#one-physical-boot),
the fraction was still 32 and min_free_kbytes was 16,384. The router reported
stock mq with 256 fq_codel leaves of 1024 flows and no AQM attempt pointer.
