# Publication validation — 2026-12-04

Checks performed on the publication workstation, not a new firmware/device boot:

| Check | Result |
| --- | --- |
| Base revision available in public openwrt/openwrt | GitHub commit API confirmed 46e6335fbd3b825008a39758a45fa97a39814e3b. |
| Archival patch on fresh base | git apply --check and git apply both passed on a new extraction of that commit; E80 DTS compared with prepared source. Git emits existing/nested-patch whitespace warnings; this archive is not lint-clean or upstream-ready. |
| scripts/e80-image-test.py | Passed synthetic container, CRC, DTB/bank, malformed-input and CLI rejection checks. |
| target/linux/econet/tests/e80-userspace.py | Passed 21 bubblewrap-isolated bank/unsupported-sysupgrade policy checks. |
| target/linux/econet/tests/e80-buttons.py | Passed 124 sandbox handler cases; does not prove physical buttons/reset recovery. |
| tests/check-native.py | Passed freshness/device/window classification and mocked healthy/storm/disabled/failure/guard/budget/state/replay cases. No real sysfs writes. |
| tests/check-wol.py | Passed BusyBox ash packet generation for three MAC formats and rejection of three malformed inputs; no packet sent. |
| tools/udpsend: go test -v . | Passed IPv4 validation, payload bounds and exact 102-byte localhost UDP reception. |
| tools/udpsend cross build | Built successfully with CGO_ENABLED=0 GOOS=linux GOARCH=mips GOMIPS=softfloat. ELF inspected as 32-bit MSB MIPS, static. Not run on the router. No binary committed. |
| Runtime JSON and shell source | JSON parsed; nine shell-source files passed syntax check. |
| Privacy checks | Allowlisted source selection; no images/config dumps/keys/private history. Exact comparison with four private configuration credential values found no matches. Targeted searches found no workstation paths, local SSIDs or observed device MAC prefixes. |
| Gitleaks | Directory scan found one generic-api-key hit, manually confirmed as C fixture code: q->napi.weight=8; q->napi.poll=en75_qdma_rx_napi_poll;. The full-history scan also finds the same fixture quoted in this report; both occurrences were reviewed. No actual credential identified. This false positive is not suppressed with a broad rule. |
| Passive fault capture update, 5 December | Regression rejects missing/single queue samples on the prior code; all 14 native-watchdog scenarios pass with two samples and unchanged fixture counters. Source-reviewed cached getters only. Live install matched its SHA256; monitoring-service-only restart kept boot/config unchanged, TV authorized and WAN reachable. This adds evidence, not a root-cause fix. |
| First-timeout flight recorder, 5 December | Host real-process fixtures passed prehistory/first trigger, post, immutable evidence, byte caps, coalescing, concurrent acknowledgement, crash/respawn, incomplete retention, pinned ENOSPC recovery and injected directory-fsync failures. The final MIPS binary passed isolated native FIFO checks; 14 watchdog integration scenarios passed. Separate procd capture respawn preserved its RAM ring without restarting Wi-Fi. Source, bounds and corrected durability/restart logic received read-only review. Native fixture is not a live-radio fault or power-loss test. See the [capture contract](../tools/e80-capture/). |
| Independent read-only review | Reviewed publication scope, source, safety and provenance. Corrected DTS license documentation and added this validation record; documented dangerous BusyBox ACL permission. Omitted QR dependency with incomplete installed notice provenance. |

**Subsequent safety correction, 5 December:** the owner reported a later outage of both Wi-Fi bands and physically restarted the router. The deployed `e80mon` service was then stopped and disabled, including capture and recovery. The saved incident bundle survived; the initiating fault and the mechanism affecting the second radio remain unresolved. The successful fixture checks and earlier connectivity snapshots above do not establish that the monitoring changes are safe under a real failure.

The public UDP/WoL input-validation edits are host-tested improvements over the
captured runtime, not replacements deployed on the user's router.

Not performed: full clean OpenWrt build, new router boot/flash, physical reset
or recovery, stress/concurrency qualification, end-to-end LuCI browser trace
verification, or comprehensive file-by-file upstream copyright audit.
No claim of upstream acceptance, stable hardware support or safe firmware
installation follows from the checks above. Automated secret scans are not an
absolute guarantee; please report suspected sensitive material privately.

## 20 December: MT7663 RX experiment

The [offline build and boot checks](../tools/e80-rx107/) cover three separate
module builds, the extracted C timer logic and 47 isolated boot scenarios.
The same scenarios also passed with the matching OpenWrt boot scripts and
packaged module bytes. The kernel did not load either module in these tests.
The [recorder checks](E80-FAULT.md) used synthetic repoll messages, not an
observed repoll on the router. Neither recovery during a real outage nor
safe recovery after a power cut has been demonstrated.

### One physical boot

After the offline checks, the owner authorized one normal reboot. The boot
ID changed. The kernel logged `E80 RX repoll v1 active` at 54.58 s. The
loaded `mt7615e` exported no new API; its private `mt7615_e80_rx_stop` symbol
was visible in kallsyms. The one-shot token had been consumed, S11 had
restored the stock path, and the packaged file matched the stock SHA-256.

The workstation initially joined another network. Its results are excluded.
After reconnecting to the E80 at 5180 MHz, the client had a DHCP lease,
resolved a name through the router, received 8/8 gateway replies and got
HTTP 200, 204 and 302 over verified HTTPS via its normal routing policy.
This does not isolate direct ISP access. Both APs had authorized stations,
matching leases and increasing packet counts in both directions. There was
no separate client-side Internet test on 2.4 GHz.

The operator accepted this boot at about 152 s. The guard exited without
requesting rollback. The temporary hooks, helper, token and candidate file
were removed; the trial symbol remained in memory. At 244 s the retained
kernel log showed activation but no repoll attempt, MCU timeout or warning.
The [queue and memory settings](E80-FAULT.md#memory-headroom-on-the-inspected-128-mib-e80)
survived the reboot. The next boot is expected to use stock; it was not
induced for this test. This verifies startup, not recovery from the original
stall or sustained reliability.

## 21 December: stall on the trial boot

**107 did not prevent recurrence.** Five retained reports matched the trial
boot ID. At uptime 93,657 s the recorder saw its first MCU timeout. The
5 GHz RX packet count stayed unchanged across the retained samples from
93,642 to 94,173 s, with gaps. The TX queue and RX indices changed during
that period. By 93,718 s the burst and RX plateau had triggered. The kernel
warning bit appeared at 94,021 s. At 94,173 s the recorder saw the detector's
stall report. Both APs still reported up. WAN carrier and route were present;
no OOM kill was recorded. These are not end-to-end connectivity tests.

The owner later power-cycled the board. The new boot had the stock driver.
The old recorder did not retain the warning site or repoll attempts. Queue
changes alone do not establish which firmware recovery stages ran, whether
107 fired or what triggered the stall. Do not promote 107 to a default.

The updated BusyBox fixture uses the final observed queue and packet counts
with **synthetic** timeout timestamps. The optional limited policy requested
one mock reboot, not a real one. Tests also cover the next boot, cooldown,
maintenance, revocation, storage failures and progress during sync. See the
[recovery contract](MT7663-STALL.md#limited-recovery-after-a-confirmed-stall).

## 22 December: two stalls

The first reservation at uptime 66,506 s was followed by a new boot about
23 seconds later, consistent with a normal automatic reboot. The second
boot recorded another timeout burst after about six hours. The previous
12-hour limit still applied. In the final retained window the 5 GHz RX
packet count and both ring positions remained fixed while TX queue 2
emptied. The old detector required a nonempty TX queue. Both incidents
recorded a warning in `__ieee80211_stop_tx_ba_session` after MCU timeouts.
This does not establish the initial cause. Reports have gaps and do not
explain the entire night. The owner restarted the router in the morning.

On 23 December the [adaptive policy](MT7663-STALL.md#limited-recovery-after-a-confirmed-stall)
was installed without a router reboot. The BusyBox fixture uses observed
queue positions and packet count with synthetic continuing timeouts, not
a complete incident replay. It checks zero and changing TX, RX progress,
missing evidence, policy revocation and the alternating cooldown. Native
checks used a temporary copy of the prior reservation and simulated uptime;
no live outage or recovery was induced.

## 24 December: timeout during the final check

The reservation at uptime 80,866 s named the timeout at 80,846 s. Another
matching timeout arrived at 80,866.157553 s. A warning 112 seconds after
the reservation was still on the same boot. The old guard did not record
whether it invoked reboot, so the precise failure path is unknown.

With the recorded timeout times and fixed RX state, simulated checks at
80,866.10 and 80,866.20 s passed then failed on the old guard. Both passed
on the replacement. The shell fixture also checks resumed RX, missing or
regressing evidence, a fresh confirmation window after cancellation and
no repeat after a failed reboot command. Only the guard was restarted on
the device. No radio failure or reboot was induced; the cause of the
underlying MT7663 stall remains unresolved.
