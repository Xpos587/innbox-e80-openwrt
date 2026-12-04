# E80 on the bench

These are the owner's photographs from the November 2026 porting work and
screenshots taken from the running router on 4 December. The PCB photos came
from the owner's Saved Messages; they are not stock product renders.

## The board

![Component side of the owner's Innbox E80, photographed during porting](images/e80-board.webp)

The Ethernet sockets sit along the upper edge. The main heatsink stays in
place in this photograph. The work in this repository covers the board's
EN751221 platform, the MT7530 switch path and the MT7603/MT7663 radios. A photo
cannot establish chip revisions hidden under the heatsink; use the source and
your own hardware identification before applying anything.

## LuCI on the running E80

![Real LuCI load graph captured from the E80 on 4 December 2026](images/luci-load.png)

The desktop capture shows the router's real load graph, collected at a
three-second interval. The browser was using the router during capture. This
is not an idle benchmark or a throughput test. LuCI fills uncollected history
with zeros; the flat section at the left is not evidence of earlier activity.

<details>
<summary>The same page at a phone-sized viewport</summary>

<img src="images/luci-load-mobile.png" alt="LuCI load page at an emulated 390 CSS pixel phone viewport, polling paused" width="390">

Browser emulation at 390 CSS pixels, not a physical-phone test. Polling was
paused before this capture. The chart and values are still the router's data;
no illustrative traffic was injected.

</details>

The load page rendered during this session. The overview page also exposed
missing DHCPv6/PPP protocol JavaScript modules in the current installation;
that page remains incomplete. Neither screenshot establishes that every LuCI
view works. The separate trace workaround is still unconfirmed.

## What fits in memory

![Single observed memory, overlay, uptime and load snapshot](images/runtime-snapshot.svg)

[Raw readings](runtime-snapshot.txt), taken at 14:04:13 UTC on 4 December 2026.
The figure converts KiB to MiB and rounds to one decimal place. The bars use
the raw ratios. The screenshot and this snapshot were taken at different
moments. Five days of uptime means the kernel had not rebooted in that window;
it does not prove that Wi-Fi had no outages or recovery attempts.

## The small connector that sent us looking for UART

<img src="images/e80-j1059.webp" alt="Close-up of the J1059 four-pin header on the owner's E80 board" width="470">

The four-pin J1059 header on the owner's board. This crop deliberately has no
TX/RX pin labels: an earlier annotated picture is not enough to establish a
safe pinout for another unit. Check voltage and continuity before connecting
anything. A photograph is not a wiring instruction.

<img src="images/usb-ttl-adapter.webp" alt="Owner's red USB-to-TTL serial adapter with several voltage and signal pins" width="270">

The USB-to-TTL adapter used in the hardware work. Its power pins are not an
instruction to power the router from the adapter. The board's USB host socket
and a TTL serial header are different interfaces.

[Porting notes](PORTING.md) · [Test record](VALIDATION.md) · [Media provenance](MEDIA.md)
