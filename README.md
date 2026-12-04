# Innbox E80: OpenWrt adaptation research

Community source archive for the Iskratel Innbox E80 (EcoNet EN751221,
big-endian MIPS/mips_24kc), including board/driver work and runtime LuCI adaptations.
**Experimental, unofficial, source-only. Not an installable firmware release.**

This work was developed with substantial AI assistance and testing on one E80.
AI assistance is disclosed, not presented as independent human review. Hardware
support, recovery and upstream acceptance remain separate questions.

## Contents

- [patches/0001-e80-research.patch](patches/0001-e80-research.patch): archival
  source delta against OpenWrt commit
  [46e6335fbd3b825008a39758a45fa97a39814e3b](https://github.com/openwrt/openwrt/commit/46e6335fbd3b825008a39758a45fa97a39814e3b).
  Includes DTS, NAND/BMT, Ethernet, mt76, build integration, diagnostic helpers,
  host tests and read-only image-audit tooling. This is an omnibus preservation
  patch, **not an upstream-ready patch series**.
- [runtime/](runtime/): allowlisted text-source snapshot from the working
  router's overlay, captured 2026-12-04. Includes LuCI views/styles/RPC code,
  ACL/menu definitions, Wi-Fi recovery monitoring and memory/AQM helpers.
  Many files are upstream dependencies, not original project code.
- [tools/udpsend/](tools/udpsend/): small static UDP sender used by the WoL shell
  helper; no prebuilt binaries or target credentials.
- [docs/STATUS.md](docs/STATUS.md): tested scope, experimental changes and gaps.
- [docs/BUILD.md](docs/BUILD.md): source reconstruction and host checks.
- [LICENSE.md](LICENSE.md): source origins and license boundaries.

## Safety first

**Do not copy the runtime tree wholesale onto a router.** It is a research
snapshot, not a package or installer. It includes access-control definitions
and services that can alter connectivity. Templates compiled into bytecode
and binary dependencies are deliberately omitted.

E80 normal sysupgrade is explicitly unsupported; the patch preserves that
refusal. Boot-selector and NAND code can destroy access or data. Do not execute
them without a device-specific recovery plan and verified partition layout.
Neither an image CRC nor a passing host test establishes safe flashing.

No firmware images, NAND/calibration dumps, SSH keys, passwords, production
configuration, private build receipts or original private Git history are
published here. Installation-specific Wi-Fi provisioning must remain private;
its generated rootfs/images contain the installation's password.

## Contributing / upstream

Issues and narrowly scoped improvements are welcome. State whether a result is
an offline test, a real boot, Ethernet traffic or a browser check. Do not infer
Wi-Fi reliability from uptime alone. Keep authorship and license notices and
disclose AI assistance. This publication does not open any upstream PRs.
LuCI has its own [AI contribution policy](https://github.com/openwrt/luci/blob/master/AI_POLICY.md):
a human must understand/test contributions and add their own sign-off;
autonomous upstream PRs are not permitted.
