# What had to change

The port touches several parts of OpenWrt that are easy to miss when looking
only at a board DTS. The archival patch keeps these changes together so they
can be inspected against a fixed base. It is not a proposed upstream commit.
Paths below refer to the reconstructed OpenWrt tree after applying that patch.

## Getting the radios their own calibration

The board stores calibration records in WlanE2pData. The new nvmem layout
parser checks the observed record format and checksums, then exposes EEPROM
cells to the radio drivers. The mt76 work uses chip-specific EEPROM lengths.
The DTS connects those cells and MAC providers to the two radios. No factory
calibration bytes or device MAC addresses are distributed in this repository.

Read target/linux/econet/files/drivers/nvmem/layouts/e80-wlan.c and the E80 DTS,
then package/kernel/mt76/patches/102-wifi-mt76-use-chip-specific-eeprom-data-lengths.patch.

## Getting Ethernet past initialization

The source preserves Clause-22 MDIO work, switch/conduit setup and TRGMII
experiments, followed by TX ownership, shared-ring flow control and RX
refill/reopen changes. Those are different failure paths. A quiet log does not
establish that DMA ownership, clocking or packet routing is correct.

Read package/kernel/econet-eth/patches and the matching harnesses under
target/linux/econet/tests. The 105 internal-TRGMII and 460 external-TRGMII
patches remain experimental. The 110 warning-policy patch is specific to the
observed single-conduit setup; it does not fix a Wi-Fi MCU failure.

## Keeping NAND mistakes expensive to make

The E80 work includes its bank layout, BMT handling and the observed F50 NAND
support. A CRC-valid TRX can still contain a DTB for the wrong rootfs bank.
The host image auditor checks that relationship and continues to report
safe_to_flash=false. Normal E80 sysupgrade remains blocked.

Read scripts/e80-image.py, target/linux/econet/base-files/lib/upgrade/platform.sh
and target/linux/econet/files/drivers/mtd/nand/en75_bmt.c. Diagnostic and selector
helpers can write flash or reboot. Their presence in the archive is not an
installation recommendation.

## Keeping a small router observable

The runtime snapshot includes LuCI source, bounded logging, memory inspection,
AQM experiments and a guarded Wi-Fi recovery watchdog. The measured kernel
MemTotal was 118,588 KiB; the public field snapshot had 11,960 KiB MemAvailable.
That is little room for extra services. These numbers describe one moment and
are not a memory-leak trend or a performance comparison.

The watchdog reacts to a narrow set of MCU timeout symptoms. It has guards and
retry limits because recovery can interrupt access. It remains a mitigation;
the initiating MT7663 fault is unresolved. The captured LuCI Mobile ACL also
grants BusyBox execution, which can run a shell. Do not copy it into a
restricted diagnostic role.

## Where someone else can help

A clean build from this public patch has not been booted. Useful next results
would be a reproducible build recipe with feed pins, read-only identification
of another E80 revision, or a small regression-backed correction to one of
the paths above. For LuCI, the overview's missing protocol modules and the
unconfirmed diagnostics trace need reproduction before calling either fixed.

[Reconstruct the source](BUILD.md) · [Status by component](STATUS.md)
