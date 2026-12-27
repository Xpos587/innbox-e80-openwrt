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
cached queue indices. The original path requires a nonempty TX queue 2,
both RX rings, interface index and received packet count to stay unchanged
for 90 seconds. The optional adaptive path below also covers drained TX.
Both require new timeouts at every poll. Missing or malformed samples,
a polling gap over 50 seconds or observed RX progress reset confirmation.

Default action: log a summary and overwrite one RAM record at
`/var/run/e80-stall.last`. `--check` verifies target identity only. Stop and
disable with `/etc/init.d/e80-stall stop` and `/etc/init.d/e80-stall disable`.

## Explicit one-shot opt-in

The test board was armed after the passive check on 17 December. The marker
was later consumed and was not rearmed. This is not a default or a successful
field test of automatic recovery.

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

## Limited recovery after a confirmed stall

The [21 December failure](VALIDATION.md#21-december-stall-on-the-trial-boot)
was detected but only reported. A spent one-shot is never an opt-in. The new
mode requires a separate root-owned 0700 directory at `/overlay/e80-stall`
and a root-owned 0600 regular file named `allow` containing one of the
following exact lines with a final newline. Neither is shipped. Remove the
file to disable limited recovery. Do not combine it with one-shot recovery.

* `confirmed-stall-reboot-12h`: original TX+RX path only.
* `confirmed-stall-rx-4h-12h`: also allow a previously receiving AP with
  unchanged packet count, interface index and both RX ring indices for at
  least 180 seconds of continuing MCU failures. TX may change or drain;
  queue 2 must still be readable and valid. The old policy and one-shot
  do not authorize this additional trigger. See [the incident](VALIDATION.md#22-december-two-stalls).

This requests a normal **whole-router reboot**, interrupting both bands,
Ethernet and PPP. It uses the same strict confirmation, not a timer, ping
failure, single warning or an RX plateau alone. Before requesting reboot it
reserves one attempt in RAM, saves the queue evidence as `last` on UBIFS,
syncs and rechecks the policy, maintenance, timeout and traffic state.
A reservation is not proof of a reboot. Do not remove `last`. Without any
record the first attempt has the normal ten-minute startup exclusion. With
a record, the default minimum uptime on the next boot is 12 hours. Only the
adaptive policy can reduce that to four hours, and only when the preceding
reservation was made after at least 12 hours of uptime. An early reservation
therefore restores the 12-hour minimum. Each boot starts its own uptime
clock, including manual restarts. Expiration alone never triggers a reboot.
A newer matching timeout during sync does not invalidate a fresh burst.
If the final checks veto a limited request before dispatch, the guard
restores the previous reservation only if its own record still matches.
After a successful rollback it requires a full new confirmation window.
Storage failures can leave the guard locked. One-shot tokens stay spent.
Once reboot is invoked there is no retry, even on error. If it returns,
`dispatch` in the policy directory records the result when possible. It
can be stale or absent and cannot establish that a reboot completed.
There is no forced reboot. A hard lock, hung shutdown,
changing queues or missing evidence can still prevent recovery. Stop the
service before maintenance; checks cannot eliminate all races.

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

## Timeout ownership probe (standalone, not installed)

[Patch 106](../patches/experimental/106-mt7663-timeout-rx.patch) targets
mt7615-common, independently of 104 and 105. It preserves the original
missing-response log and return code. For a running E80 MMIO MT7663 it
adds a rate-limited software snapshot without reading PCI registers or
changing interrupt state. In each pair the main RX ring comes first, MCU
second. DDONE 1 means the sampled coherent descriptor at the consumer tail
has the completion bit set; 0 means clear; -1 means unavailable or observed
tail movement. A completion might be an unrelated event, not the command
response. The IRQ mask is the software shadow. NAPI SCHED is a state bit,
not proof of execution. A reset can also wake a waiter without a response.
No observation here alone proves lost MSI or firmware failure. The reads
are not atomic and the state gates are not teardown synchronization.

Run `uv run --offline --no-project tests/check-timeout-rx.py /absolute/path/to/mt76`
on 0936617d. Synthetic tests cover byte order, bounds, moving tail and
skip conditions. Separate baseline and patched builds against 6.18.60
succeeded on big-endian MIPS32r2 without 104/105. Both emitted the same
missing MODULE_DESCRIPTION warnings. The two additional imports are in
kernel Module.symvers. This is not a hardware test. The matching recorder
source retains only the latest correctly formatted diagnostic within 120 s
when there is also a recent timeout. Check its timestamp and sequence; it
need not correspond to the most recent timeout. Do not hot-swap modules.

## Completed RX repoll (standalone, one boot)

[Patch 107](../patches/experimental/107-mt7663-repoll-rx.patch) tests one
specific possibility: DMA finished an RX descriptor but its normal NAPI
poller is idle. The [5 December trace](E80-FAULT.md) showed stationary RX
indices while TX changed. It did **not** record descriptor ownership. The
trace cannot distinguish this case from a stalled device or an idle ring.

On an E80 MT7663 without CONFIG_PM, a 250 ms timer checks the main and MCU
rings separately while the radio and V2 firmware are running. Two successive
idle samples must see DDONE set at the same tail with the same buffer and
control word. The timer then requests the existing NAPI poll once. It does
not follow the buffer address, read PCI registers, acknowledge interrupts,
reset the radio or resend a firmware command. Unregister shuts down the
timer synchronously before teardown. No shared mt76 structure is extended.

Even if another poll wins the race, the attempt is spent. A busy poller
alone cannot rearm it. Changed descriptor identity, an invalid observation
or an inactive radio clears the latch. A full wrap or a reset between
samples can still produce identical observations. A successful schedule
is not proof that the poll ran, that an IRQ was lost or that traffic
recovered. This cannot restart a dead MCU or DMA engine.

See the [build and boot checks](../tools/e80-rx107/) for the exact scope of
verification and the [passive recorder](E80-FAULT.md) for the event format.
The [physical trial](VALIDATION.md#one-physical-boot) used a normal reboot,
not hot replacement. Acceptance did not make the driver permanent.

## RX teardown follow-up (not a fix for the original stall)

[Patch 105](../patches/experimental/105-mt76-e80-disable-rx-napi.patch)
targets a separate fault. In the pinned driver, `dma.c:1126–1172` enables
RX NAPI for allocated non-WED-RRO queues. The normal removal paths in
`mt7603/init.c:565` and `mt7615/pci_init.c:112` reach `mt76_dma_cleanup`
without disabling those pollers. The stock cleanup disables TX only. Linux
6.18.60 checks `NAPI_STATE_SCHED` in `net/core/dev.c:7648` and
`net/core/dev.h:355`. The trace shows both warnings twice per radio.

The patch disables the matching RX pollers before TX resource teardown on
E80 MMIO MT7603/MT7663 only. Run `uv run --offline --no-project tests/check-rx-napi.py /absolute/path/to/mt76`
on pristine 0936617d. The harness executes the original and modified cleanup
with mock pollers, not concurrent kernel IRQs. It checks warning predicates,
double disable, sparse rings and scope. No physical unload was repeated.

Building 104 + 105 produced `mt76.ko` SHA-256
`9fb0c9b86acbface038f8fcfaf2128c31a1dd20447052cc562cf582cdc0c31c2`.
The other packaged modules, undefined symbol set and mt76 exports matched
the 104 build. The new cleanup runs only when removing the **new** module;
it cannot protect removal of the stock stack. Avoid hot replacement. A
future cold-start trial must consume its opt-in before loading any trial
code, preserve stock files and provide a tested independent rollback.
Compare MCU timeouts, IRQ progress, queue indices and real association on
both bands over multiple previous failure intervals; a short boot is not proof.

## 24 December: firmware recovery ordering (one trial boot)

The first retained timeout was beacon offload at uptime 80,607.578 s.
At 80,613 s the RX head/tail pairs were 486/487 and 6/7. By 80,644 s
both were 511/0. RX packets stayed at 22,251,228 across those samples.
This is consistent with ring reinitialization, not proof of a firmware
reset. The aggregation warning at 80,973 s came later. Neither event
identifies what stopped reception in the first place.

In mt76 0936617d, `mt7615/pci_mac.c:259–283` clears both reset flags,
restarts the TX worker and wakes queues before signalling RESET_DONE and
waiting for NORMAL_STATE. The worker is scheduled on enable. The reset
flags gate ordinary and raw MCU submissions in `dma.c:640,685`. This
leaves a window for TX while firmware readiness is unconfirmed. Whether
traffic actually entered that window on the device is unknown.

[Patch 108](../patches/experimental/108-mt7663-ser-tx.patch) keeps the
worker parked, queues stopped and flags set through the final bounded
wait on single-PHY V2 E80 MT7663 only. NAPI resumes as before. On timeout
it still releases the gates, not a guarantee of firmware readiness.
The patch does not initiate resets or replay failed commands. The recorder
retains the latest two independent observations in its 120 s window:
`ser_pre=time:main/mcu` samples descriptor completion after NAPI stops,
before PDMA acknowledgement (1 set, 0 clear, -1 unavailable), and
`ser=time:reset:recovery:normal` records wait successes (0 also covers a
skipped recovery wait). DMA can still change descriptors. These samples
need not belong to the same reset and are not independent save triggers.

Run `uv run --offline --no-project tests/check-ser-tx.py /absolute/path/to/mt76`
on the pinned source. The extracted worker tests cover 16 target combinations
and eight simulated wait outcomes each, before and after patching. They do
not model simultaneous interrupts or real firmware. An isolated 6.18.60
MIPS build against base patches 100–103 reproduced all five stock modules.
Adding only 108 changed only `mt7615e.ko`; module metadata and exports matched,
101 imports resolved. The existing RX107 loader is **not** compatible with
this artifact. Do not hot-unload the running stack.

A separately adapted one-shot loader passed 47 isolated boot cases with
stock and 108 module bytes. On the authorized trial boot the gap between
mt7615_mac_reset_work and mt7615_mmio_probe was 2,992 bytes as built for
108 (stock: 2,400). The stock path was restored before acceptance at
about 176 s. The guard exited and the hooks, token and trial file were
removed. The updated passive recorder and existing stall guard were running.
Both bands had authorized stations with leases and increasing RX/TX counts.
The 5 GHz client received 35/35 gateway replies in the final check. External
HTTPS was intermittent (8/9 in that check); no separate 2.4 GHz Internet
test was performed. At 275 s the retained log showed no SER report, MCU
timeout or kernel warning. This verifies startup, not recovery or stability.
The next normal boot is expected to use stock; it was not induced.

## 27 December: 108 recurrence and DMA configuration

The trial boot recorded a timeout at 206,917 s followed by a successful
three-stage handshake. Reception progressed subsequently. At 267,843 s
RX stopped advancing in the retained samples. Four distinct pre-reset
samples showed both completion bits clear, and all four reported successful
handshakes. Neither the RX packet count nor the subsequent timeouts support
successful recovery. The guard recorded a successful return from reboot at
268,321 s, not a completed reboot. The owner power-cycled the router; the
next inspection found stock. Do not treat 108 as a fix.

[109](../patches/experimental/109-mt7663-dma-config.patch) is an offline
candidate built with 108, not a default. The reference [MT7663 AP driver](https://github.com/MeIsReallyBa/MT7663_LinuxAP_V6.0.1.0)
was inspected on 27 December 2026. In mt_wifi/include/chip/mt7663_cr.h
(blob c20a4a38026765525f4b6f06507a1daf16e8be24, lines 19–83) bits 24:22
are reserved and bit 9 bypasses the firmware TX scheduler. In chips/mt7663.c
(blob 124097b1a044d1e6ff31b6814e8c7012d2465065, lines 1197–1313) DMA setup
selects burst size and multi-DMA prefetch. In embedded/hw_ctrl/hw_ctrl.c
(blob 2beab7da0f3ead89757a460f4e7989980100720d, lines 949–965) RESET_DONE
leads to HIF initialization. This is comparative evidence, not a hardware
specification or evidence that any field actually changed in this incident.

Pinned mt76 sets bit 22 at cold start and restarts DMA without checking
format, burst or prefetch after SER. On E80 MT7663 without PM, 109 skips
that bit-22 write. Before each start it restores missing bits in 0x10001c30
only if both engines appear disabled, idle and outside software reset.
It leaves bit 9 alone. The extra write is skipped on unsafe reads; the
existing engine start is unchanged. The recorder retains the latest
`dma109=time:before:after` for 120 s, not a new flash event. Readback is
not proof of packet delivery. The two changes are tested together, so even
a long run cannot isolate their individual effects.

Run `uv run --offline --no-project tests/check-dma109.py /absolute/path/to/mt76`.
The fixture tests the extracted C against simulated registers, not concurrent
hardware. The 6.18.60 build with 100–103, 108 and 109 changed only mt7615e
relative to stock. All 101 imports resolved. No hot replacement.
