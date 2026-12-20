# E80 RX107: one-boot MT7663 experiment

**One [physical boot](../../docs/VALIDATION.md#one-physical-boot) accepted on
20 December 2026. No persistent driver change or remaining boot hooks.**
This is not an OpenWrt package, firmware image or unattended recovery service.
It targets one known build. Do not replace a running Wi-Fi stack: removing
its stock modules [already produced kernel warnings](../../docs/MT7663-STALL.md#reversible-ram-trial-18-december).

[Patch 107](../../patches/experimental/107-mt7663-repoll-rx.patch) asks the
existing poller to process a completed, apparently idle RX descriptor. See
[scope and limitations](../../docs/MT7663-STALL.md#completed-rx-repoll-standalone-one-boot).
It does not depend on patches 104–106. The separate 106 build is diagnostic
only; do not combine it with 107 for this comparison.

## Reproduce the comparison without contacting a router

Run from the repository root. Use a private disk-backed `TMPDIR`, a prepared
OpenWrt tree with the matching kernel, backport headers, symbol tables,
GCC 14.4.0 MIPS toolchain and cached `mt76-2026.10.28~0936617d.tar.zst`.
The reference directory must contain the five original packaged modules:
`mt76.ko`, `mt76-connac-lib.ko`, `mt7603e.ko`, `mt7615-common.ko` and
`mt7615e.ko`. Keep both the reference and output outside this checkout.

```sh
bash tools/e80-rx107/build /absolute/openwrt /absolute/stock-modules /absolute/private-output-parent
```

[build](build) verifies the archive digest and extracts three separate trees.
Only package patches 100–103 are common to all three. The stock build must
match both the supplied modules and the pinned digests in [trial](trial).
The script compares the unchanged modules after OpenWrt stripping, checks
107's metadata, exports and imports, and writes a new private directory with
seven modules and `SHA256SUMS`. No binary is distributed here.

On Linux 6.18.60, big-endian MIPS32r2, all five stock modules matched the
board files byte for byte. Only `mt7615-common.ko` changed for 106 and only
`mt7615e.ko` for 107. For 107, `.modinfo` and the export table matched stock;
all 104 undefined symbols were present in the build exports. All builds gave
the same five missing `MODULE_DESCRIPTION` warnings. The pinned `mt7615e.ko`
files were 17,860 bytes stock and 19,440 bytes with 107. Matching files and
symbols do not establish runtime safety.

## Offline checks

```sh
uv run --offline --no-project tests/check-repoll.py /absolute/mt76-0936617d
uv run --offline --no-project tests/check-fault.py
uv run --offline --no-project tests/check-rx107-boot.py
uv run --offline --no-project tests/check-rx107-boot.py /absolute/openwrt /absolute/private-build-result
```

The [timer harness](../../tests/check-repoll.py) applies 107 to hash-checked
source files and compiles the extracted functions with UBSan. It simulates
big-endian descriptors, activity gates, changes between samples, an already
busy poller, a lost scheduling race, the one-attempt latch and shutdown.
It does not execute concurrent kernel IRQ, DMA or teardown paths.

The [boot fixture](../../tests/check-rx107-boot.py) requires `bwrap`, user
namespaces and a standalone static BusyBox. Both invocations passed the same
47 cases. The optional arguments select the matching OpenWrt `rc.common`,
S10 boot script, shell libraries and exact stock/candidate module bytes.
Use the result directory printed by `build`, not its parent. File binds,
unmounts, hashing, the detached guard and the decision link are real inside
the sandbox. A new namespace models the next boot with the token consumed.
The clock is compressed. Kernel state, Wi-Fi, module loading, storage sync
and reboot are simulated. Neither invocation boots a router or inserts a
module. The [recorder test](../../tests/check-fault.py) uses synthetic logs.

## Boot contract, not an installation procedure

On the inspected build, procd `rcS.c` serializes boot scripts and the stock
`/etc/init.d/boot` invokes `/sbin/kmodloader` at S10. There is no installer,
arm command or opt-in file here. The helper's `check` verifies the running
reference without arming it. It does not establish early-boot conditions.

1. [S09](e80-rx107) requires a separate, private opt-in on writable UBIFS.
   It renames `once` to `used` in the same directory and syncs **before**
   exposing anything. An abnormal boot or unsafe path can refuse before
   consumption; never infer that a refused attempt cleared the token.
   The helper checks the board, kernel, boot scripts, modules, firmware,
   mount namespace, maintenance state and that the driver is not loaded.
2. A detached guard must be ready before S09 can bind the candidate over
   just the `mt7615e.ko` path for S10. [S11](e80-rx107-stock) detaches only
   that bind and verifies the stock file. The trial module can still be
   running in memory. No stock file is overwritten or module hot-unloaded.
3. The guard checks every 10 seconds. A reported S11 failure ends the wait
   at the next check; a missing restore ends it after 90 seconds. Otherwise
   there are 300 seconds from guard startup for explicit acceptance. A single
   RAM hard link decides between acceptance and rollback. There is no
   automatic acceptance or permanent installation.
4. On rollback the guard checks conditions up to four times, five seconds
   apart. It can request **one normal reboot**, never a forced one. A busy
   known bind may be left for reboot only on the last attempt with the ROM
   hash verified. Maintenance, an unexpected mount or a failed safety check
   can prevent rollback. A reboot request does not prove that reboot finished.

Acceptance requires the current boot ID, a restored stock path, the loaded
107 symbol and activation message, the expected PCI drivers and both APs up,
WAN carrier and PPP route, the expected taint, no recorded OOM kill and no
matching warnings or timeouts in the available kernel log. These checks
cannot substitute for independent client association, DHCP, DNS and traffic
on both bands. Acceptance lasts only for this boot. On a subsequent normal
boot the consumed token leaves the original module in use.

**A hard lock can stop the guard itself.** No independent hardware watchdog
or physical power-loss recovery was verified. Any real trial requires an
approved outage, independent recovery access and someone able to cycle power.
A short successful boot would not demonstrate that the recurring outage is fixed.
