# E80 passive fault records and WAN reconnect guard

The [recorder](../runtime/usr/libexec/e80-fault) is a separate procd service.
It does not run e80mon, read radio debugfs, query firmware, send probes,
restart networking, arm reboot or load modules. Stop and disable it with
`/etc/init.d/e80-fault stop` and `/etc/init.d/e80-fault disable`. The
[stall detector](MT7663-STALL.md) remains independent and passive by default.

Every 15 seconds the recorder samples local kernel counters. The last eight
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

## Ethernet queue setup

On the inspected boot the AQM helper reached leaf 200 and rolled back to
stock mq with 256 fq_codel leaves of 1024 flows. No failed predicate was
logged; this is not evidence of the cause of an earlier outage. Previously
an ifup could retry the whole operation on every WAN reconnect. The
[hook](../runtime/etc/hotplug.d/iface/95-e80-aqm) now skips an existing
attempt pointer and reserves one automatic launch per boot in RAM. This
preserves the original first attempt and its safety checks. After a failed
attempt stock queues use more flow-table memory than the tuned layout.
The hook never forces a live retry; manual invocation is a separate action.
