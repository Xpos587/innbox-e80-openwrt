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

An experimental [flight recorder](../tools/e80-capture/) was implemented with a five-second RAM sample ring, first-timeout persistence and separate posthistory. Host and isolated native fixture checks passed, but a subsequent owner-reported outage of **both** Wi-Fi bands required a physical restart. The complete deployed `e80mon` service, including capture, logging forwarder and automatic recovery, has now been **stopped and disabled**. The incident archive retained 24 pre-event and six post-event samples. Saved logs show an initial receive/IRQ stall and MCU timeouts before the automatic teardown, followed by prolonged teardown warnings. This does not establish why both bands disappeared, or exonerate the new instrumentation. Do not treat the earlier fixture/connectivity checks as proof of operational safety. No further live-radio experiments were performed in this containment step.

For the later independent passive recorder and WAN reconnect guard see [E80-FAULT.md](E80-FAULT.md). This is not a reactivation of e80mon.

Public source reconstruction has not been used to build/boot a new image.
Existing private images are deliberately not published. Safe installation and
upgrade instructions remain open work, not an invitation to bypass guards.
