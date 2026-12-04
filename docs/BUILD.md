# Reconstruct source; do not flash

Requires git and a separate OpenWrt checkout. Replace /path/to with actual
absolute paths. Do not apply to a working firmware tree containing local edits.


staged source commands:

	git clone https://github.com/openwrt/openwrt.git /path/to/openwrt-e80
	git -C /path/to/openwrt-e80 checkout 46e6335fbd3b825008a39758a45fa97a39814e3b
	git -C /path/to/openwrt-e80 apply --check /path/to/innbox-e80-openwrt/patches/0001-e80-research.patch
	git -C /path/to/openwrt-e80 apply /path/to/innbox-e80-openwrt/patches/0001-e80-research.patch

The base is public OpenWrt; the delta includes previously untracked/ignored
E80 research source, not a private Git history. Changed paths are listed in
[openwrt-changed-files.txt](openwrt-changed-files.txt).
The Ethernet package pins cjdelisle/econet_eth at
3ba0abe30cfa0dc1e76e41218140bc061be131fb; preserve that upstream attribution.
Feed/package revisions outside this patch must be selected independently.

## Host checks

Use Python 3 (uv), a C compiler and bubblewrap for tests requiring isolation.
Tests refuse unsafe fallbacks. TMPDIR must refer to disk-backed scratch space.

	uv run --offline --no-project /path/to/openwrt-e80/scripts/e80-image-test.py
	uv run --offline --no-project /path/to/openwrt-e80/target/linux/econet/tests/e80-userspace.py
	uv run --offline --no-project /path/to/openwrt-e80/target/linux/econet/tests/e80-buttons.py
	uv run --offline --no-project /path/to/innbox-e80-openwrt/tests/check-native.py

Other driver/kernel harnesses live under target/linux/econet/tests and
package/kernel/mt76/tests after applying the patch. Their docstrings specify
matched prepared-driver/kernel paths; do not point them at arbitrary versions.
Passing synthetic checks does not prove a real NAND write, cold boot or Wi-Fi
recovery will succeed.

## Build integration notes

There is intentionally no one-command flash/build installer or published
production .config. Configure the normal E80 profile explicitly; diagnostic
profiles contain disruptive workflows. Normal E80 fresh-install Wi-Fi
provisioning requires per-device rootfs and an external E80_WIFI_PROVISION
directory. scripts/e80-wifi.py can generate unique installation credentials;
keep its input, output, rootfs and generated images private. Never reuse a
published Wi-Fi key. Do not enable multiple profiles sharing its rootfs ID.

The image audit tool can check container/DTB/bank consistency without writing:

	uv run --offline --no-project /path/to/openwrt-e80/scripts/e80-image.py --bank B /path/to/private-image.trx

Its safe_to_flash output remains false by design. Bank selection here is an
inspection argument, not permission to change a physical router's boot bank.

## UDP helper build

	cd /path/to/innbox-e80-openwrt/tools/udpsend
	CGO_ENABLED=0 GOOS=linux GOARCH=mips GOMIPS=softfloat go build -trimpath -ldflags='-s -w' -o /path/to/private-output/udpsend .

Use mips (big endian), not mipsle. The runtime WoL helper expects this binary at
/usr/bin/udpsend. There is no new runtime service involved.
