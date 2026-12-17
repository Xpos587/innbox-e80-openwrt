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

## Explicit one-shot opt-in (not enabled on the test board)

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
