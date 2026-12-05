# Status and evidence limits

Snapshot: 2026-12-04. One physical Innbox E80; no multi-device certification.
See [VALIDATION.md](VALIDATION.md) for checks actually rerun for publication.

| Area | Preserved work | Scope / caution |
| --- | --- | --- |
| Board | EN751221 DTS, partition layout, ASCII MAC providers, radio calibration cell parser | Layout and parsing are based on the observed unit; no calibration bytes are shipped. |
| Ethernet | Clause-22 MDIO, skb/DMA ownership, ring flow control, RX refill/reopen, BQL | Source and host harnesses; not a new hardware/concurrency certification. |
| TRGMII/tagging | Internal/external cold-path register programming, stock tag controls | Experimental; register observations alone do not prove PLL lock or routed traffic. |
| RX logging | Single-conduit source-port warning policy, rate limiting, log budget | Reduces symptoms/log pressure; does not establish root cause of Wi-Fi MCU failures. |
| mt76 | Chip-specific EEPROM lengths; MT7603 failed-channel-switch lock fix | Patch/test material; does not establish MT7663 fault elimination. |
| NAND | BMT handling, F50 device support, short-write handling | Flash-sensitive research; no blanket NAND-write safety claim. |
| Recovery | Diagnostic mode, bank selector, failsafe/reset/WPS handling | Offline isolation tests are not physical recovery proof; diagnostic helpers can write bank flags/reboot. |
| Filesystem | Hidden-directory overlay cleanup regression work | Source/harness preserved; do not run cleanup outside the test sandbox. |
| Wi-Fi monitoring | e80mon guarded, bounded recovery of the affected PCI/radio path | Mitigation, not a fix for the initiating firmware/driver failure; may interrupt Wi-Fi. |
| Memory/AQM | Inspection and queue-management helpers | e80-aqm needs /usr/libexec/e80-tc; that binary/source is not supplied here. No performance gains claimed. |
| LuCI | Views, styling, RPC/ACL/menu and dispatcher source snapshots | Router snapshot, not an upstream-ready LuCI package; must review ACL scope before any deployment. |
| LuCI trace | diagnostics.js and diagnostics.js.orig | Max-hop=12 workaround remains UNCONFIRMED; shell/ubus worked, browser/CGI root cause not established. |
| WoL | Shell magic-packet sender + udpsend source | Packet generation/reception verified earlier; waking a particular sleeping server was not established. Public source now validates MAC syntax and IPv4/payload bounds; the deployed binary was not replaced. |
| DDNS/UPnP | Operational findings only | Third-party implementations are not republished. DDNS can publish externally detected IP, but neither DDNS nor local UPnP bypasses ISP CGNAT. |

## Deliberate publication changes

The public source patch omits a private legacy Wi-Fi password fingerprint from
the provisioning tool and removes a hard-coded RU regulatory-country default.
Set the lawful country for the installation yourself. The public UDP helper uses stdlib IPv4 parsing and bounded reads; WoL rejects malformed MACs. These validation changes were tested on the host, not deployed to the router. No private provision
JSON, generated receipts or .config snapshots are included.

The runtime snapshot omits compiled templates listed in
[omitted-compiled-templates.txt](omitted-compiled-templates.txt), all executable
binaries (including cgi-io, luci-peeraddr and e80-tc), and device configuration.
The unmodified QR dependency uqr.js is also omitted because its installed minified copy did not preserve enough licensing provenance. Thus it is not sufficient to reproduce every installed component as-is. The
LuCI feed checkout used locally was 256f69627d97f63e9173e2ef213a339e70b4b7a3;
runtime files can include later package updates or local edits, so that pin is
provenance context, not a claim that every runtime byte derives from it.

The captured luci-mobile-extra ACL grants /bin/busybox execution: this can run a shell or mutate the system, despite its old read-only description. Do not deploy it as a restricted diagnostic role.

On 5 December 2026, a normal remote router reboot restored MT7663 service after targeted driver rebind and an isolated PCI reset had failed. The first retained MCU timeout preceded watchdog intervention. The initiating fault is still unknown; a patch-semaphore timeout during later firmware reload is not proof of the original cause.

The separate [passive flight recorder](../tools/e80-capture/) now maintains a five-second RAM sample ring and kernel-sequence history, committing the prehistory at the first matching MCU timeout independently of recovery thresholds or blocked recovery. Initial evidence is immutable; posthistory is published separately. Bounded retention, persistence failures and restart gaps are explicit. Host failure-injection checks and isolated native MIPS checks passed; the monitoring-only deployment preserved boot/config and connectivity. The older two-sample recovery snapshot remains supplementary. None of these telemetry changes claims to cure the initiating driver/firmware fault.

Public source reconstruction has not been used to build/boot a new image.
Existing private images are deliberately not published. Safe installation and
upgrade instructions remain open work, not an invitation to bypass guards.
