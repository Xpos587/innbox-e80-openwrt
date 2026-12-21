# Innbox E80, running OpenWrt

Board and driver adaptations, LuCI runtime sources, and the tests used while
working on one physical Innbox E80. This repository keeps the porting work
available for other owners to inspect and build on.

![The owner's Innbox E80 board during the November 2026 porting work](docs/images/e80-board.webp)

*The actual board, photographed on 19 November 2026. No stock render.*

[Photo gallery](docs/GALLERY.md) · [Porting notes](docs/PORTING.md) ·
[Source reconstruction](docs/BUILD.md) · [Test record](docs/VALIDATION.md)

> Experimental source archive. No firmware download or supported E80 sysupgrade
> path. Do not copy the runtime tree wholesale onto a router.
> **5 December safety update:** after a further reported outage of both Wi-Fi
> bands, the deployed `e80mon` service, including capture and automatic recovery,
> was stopped and disabled. Fixture tests did not establish runtime safety.
> Do not enable these experimental helpers on a working network based on this archive.
>
> **20 December:** the [stall detector](docs/MT7663-STALL.md) has consumed its
> one-shot marker and is not armed. The board now keeps the stock Ethernet
> queues on reconnect and [limits the per-CPU free-page cache](docs/E80-FAULT.md#memory-headroom-on-the-inspected-128-mib-e80).
> **21 December:** the [stall recurred on the trial boot](docs/VALIDATION.md#21-december-stall-on-the-trial-boot).
> The owner restarted the router manually. RX107 is not a fix. The separate
> [limited reboot policy](docs/MT7663-STALL.md#limited-recovery-after-a-confirmed-stall)
> is opt-in and does not repair the underlying radio fault.

## LuCI on the router

![LuCI displaying real system-load readings from the E80](docs/images/luci-load.png)

A browser capture from the running E80 on 4 December 2026. LuCI polls the load
graph every three seconds. The browser was using the router during capture;
these values are not an idle benchmark. Uncollected chart history starts as
zeros, so the flat left-hand section does not describe earlier activity.

The [gallery](docs/GALLERY.md#luci-on-the-running-e80) also shows the page at a
phone-sized viewport. The load view rendered; the overview still had missing
protocol modules, and the diagnostics trace workaround remains unconfirmed.

## A small memory budget

![Observed E80 memory, overlay, uptime and load snapshot](docs/images/runtime-snapshot.svg)

The [raw readings](docs/runtime-snapshot.txt) come from one SSH snapshot at
14:04:13 UTC on 4 December 2026. MemAvailable was 11,960 KiB. That leaves little
room for extra services. Uptime records time since the kernel booted, not a
promise that Wi-Fi had no outages.

## What the port touches

The E80 uses the EcoNet EN751221 platform and big-endian MIPS/mips_24kc. The
source includes the MT7530 switch path, MT7603/MT7663 calibration work and a
banked NAND layout. The [porting notes](docs/PORTING.md) explain where those
pieces meet and which experiments remain unresolved.

| Work | Where to start |
| --- | --- |
| Board DTS, calibration cells, NAND/BMT, Ethernet and mt76 | [Archival OpenWrt patch](patches/0001-e80-research.patch) |
| LuCI views, styles, RPC/ACL/menu code, memory and recovery helpers | [Runtime source snapshot](runtime/) |
| First-timeout flight recorder, bounded prehistory and host/native checks | [Passive capture source and contract](tools/e80-capture/) |
| Wake-on-LAN UDP sender and its host test | [udpsend source](tools/udpsend/) |
| Host checks, reconstruction steps and component status | [Build notes](docs/BUILD.md), [validation](docs/VALIDATION.md), [status](docs/STATUS.md) |

The archival patch applies to public OpenWrt commit
[46e6335fbd3b825008a39758a45fa97a39814e3b](https://github.com/openwrt/openwrt/commit/46e6335fbd3b825008a39758a45fa97a39814e3b).
It includes previously untracked research files and host harnesses. It is an
omnibus preservation patch with existing whitespace warnings, not an
upstream-ready commit series. Many runtime files are upstream dependencies,
not original project code; see [licensing and provenance](LICENSE.md).

## Before trying it on another E80

Normal E80 sysupgrade is blocked in the source. NAND and boot-selector helpers
can write flash or reboot. Establish your own partition layout and recovery
route before considering them. An image CRC and a passing host test do not
prove safe flashing.

The Wi-Fi watchdog is a mitigation for observed timeout symptoms. The
initiating MT7663 fault is unresolved. The captured LuCI Mobile ACL also grants
BusyBox execution, which can run a shell; it must not be used as a restricted
diagnostic role. Compiled templates, binary dependencies and installation
configuration are omitted, so the runtime tree is not an installable package.

There are no firmware images, NAND/calibration dumps, private keys, passwords
or private Git history here. Generate installation-specific Wi-Fi credentials
outside the repository and keep the resulting rootfs and images private.

## Contributing

Development used substantial AI assistance, disclosed here rather than
presented as independent human review. Reports should distinguish offline
tests, real traffic, a physical boot and a browser check. Small,
regression-backed corrections are easier to review than a new omnibus patch.

No upstream PRs have been opened by this publication. LuCI has its own
[AI contribution policy](https://github.com/openwrt/luci/blob/master/AI_POLICY.md):
a human must understand and test a contribution, disclose AI use and add their
own sign-off. Autonomous upstream PRs are not permitted.
