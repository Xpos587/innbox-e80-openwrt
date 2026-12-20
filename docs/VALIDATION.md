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
