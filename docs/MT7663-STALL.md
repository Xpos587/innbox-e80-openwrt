# MT7663 stall detection on the E80

On 17 December 2026 the board still forwarded traffic over Ethernet, but
5 GHz association timed out. An isolated MCU timeout at about 69 ks uptime
was followed much later by a persistent burst at 99 ks. In short samples
TX queue 2 had 147 outstanding descriptors and stationary indices. IRQs
alone are not decisive: the count advanced slightly despite continued
failures. A normal reboot restored association, DHCP, DNS and external ICMP
on both bands. Router-originated IPv4 HTTPS passed, but interface-bound
HTTPS on the dual-homed client timed out. Neither a permanent driver fix
nor long-term availability has been established.

## Behavior

[The new helper](../runtime/usr/libexec/e80-stall) is independent of the
[disabled historical recovery service](STATUS.md). It does not issue MCU
commands, detach devices, restart hostapd or use Internet reachability as a
failure signal. The [procd service](../runtime/etc/init.d/e80-stall) polls
kernel messages every 30 seconds after the first ten minutes of uptime.
It requires four distinct matching events spanning at least 45 seconds in
120 seconds, the latest no older than 35 seconds. Only then does it read
cached queue indices. A nonempty TX queue 2, both RX rings, interface index
and received packet count must remain unchanged for at least 90 seconds
with fresh failures at every poll. Missing inputs or progress cancel the
candidate. An idle queue, different queue layout, missing debugfs or a
silent failure can prevent detection. This is intentionally conservative.

Default action: log a summary and overwrite one RAM record at
`/var/run/e80-stall.last`. `--check` verifies target identity only. Stop and
disable with `/etc/init.d/e80-stall stop` and `/etc/init.d/e80-stall disable`.

## Explicit one-shot opt-in

The test board was armed after the passive check on 17 December. This is
not a default or a successful field test of automatic recovery.

**A reboot interrupts the entire network, including Ethernet and PPPoE.**
The operator must have independent recovery access. Only a regular file
`/etc/e80-stall.once` containing `reboot-once` arms this behavior. Remove it
to disarm before detection. The helper checks for pending UCI changes,
known upgrade processes and legacy recovery, then checks the sample again.
These checks cannot exclude races: stop the service before maintenance.
It consumes the file by renaming it to `.used`, saves a compact report and
syncs before requesting a normal reboot. It does not force a hung shutdown,
retry a failed reboot or rearm itself. Do not put an arm file in an image.

Run `uv run --no-project tests/check-stall.py` from the repository root.
The test uses synthetic queues, clock and recovery commands. Optional
arguments are a local dmesg file and the first sample uptime in seconds.
A private replay with the December burst and synthetic stalled queues
triggered the mock once; no real reboot was induced by this test. The live
board check used a synthetic TX row and real RX counters to validate BusyBox
parsing. No private captures are included.

## Driver experiment

The [standalone patch](../patches/experimental/104-mt76-e80-recheck-mcu-irq.patch)
is **not** in the OpenWrt patch series. Its base is [mt76 0936617d](https://github.com/openwrt/mt76/tree/0936617dc529ff9da0385221d3fa6de732231177),
matching the installed package revision. Run `uv run --offline --no-project tests/check-mcu-recheck.py /absolute/path/to/mt76` on that unpatched tree.
The test checks the input digest, applies the patch to a temporary copy and
compiles the wait functions with fake time and IRQ delivery.

`mt7615/mcu.c` sets a 20-second deadline. The observed extended commands
0x49, 0x3e and 0x25 are beacon offload, protection and station update.
A lost MSI could leave a pending completion unprocessed. After one second
of silence, request one pass through the normal `mt7615/mmio.c` IRQ tasklet
without resending the command. No direct MMIO writes or PCI reset are added.
Chip, board, bus and runtime state gate the recheck. The generic time check
and subtraction now share a single jiffies sample, including on other chips.
A nonmatching first response bypasses the extra probe. A dead MCU or stuck
DMA can still exhaust the original deadline. Scheduling is not synchronized
against concurrent teardown by the state tests alone; review suspend/removal
races before hardware trials.

On 18 December the OpenWrt MIPS32 R2 big-endian build for 6.18.60 reproduced
all five installed modules byte for byte before patching (`mt76`,
`mt76-connac-lib`, `mt7603e`, `mt7615-common`, `mt7615e`). Compare packaged
modules after stripping, not the unstripped Kbuild objects. Adding the 104
patch to `package/kernel/mt76/patches/` and rebuilding changed only `mt76.ko`.
The mt76 symbol table stayed identical and all 181 undefined symbols were
present in the kernel and mac80211 build exports. This checks linkage, not
runtime safety. SHA-256 for this board build:

- Stock: `943f98d2d3dd8842b7a0aa5f5853032378177bbc5ff6492d19ce72ae15ef5d00`
- Experimental: `ba75d83abd48c759b0a46947fcdeaeaa74a94741971386ab311eecb8648f7a3f`

The one-shot marker was consumed: the recorded first and final sample
uptimes were 9421 and 9511 seconds. This does not identify the cause of the
subsequent boot.

## Reversible RAM trial, 18 December

The existing Wi-Fi management connection was interrupted for an owner-approved
RAM-only test with a detached three-minute reboot guard. The loaded MCU send
symbol offset changed from `0xca4c` to `0xcb20` relative to module text, as
expected for the experimental build. Both APs returned as `phy2-ap0` and
`phy3-ap0`, not the original `phy0-ap0` and `phy1-ap0`. A 5 GHz client
reconnected and obtained an HTTPS redirect. No 2.4 GHz client test or
reproduction of the original stall occurred during this interval.

The trial failed acceptance. Removing the **stock** stack produced eight
kernel warnings in NAPI deletion and page-pool cleanup via `mt76_dma_cleanup`
before the replacement was loaded. The kernel warning bit was set. The guard
was not cancelled. A new boot restored offset `0xca4c`, the original AP names,
WAN and 5 GHz HTTPS, with no warning bit at verification. Do not repeat hot
unload as a routine recovery method. The probe did not establish that the IRQ
change cures a stall. Future checks must map PHYs by PCI device, not index,
and independently reject new kernel warnings.
Compare MCU timeouts, IRQ progress, queue indices and real association on
both bands over multiple previous failure intervals; a short boot is not proof.
