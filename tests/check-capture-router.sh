#!/bin/sh
# Run on OpenWrt with a target-architecture binary. ALL devices are fixture files.
set -eu
BINARY=${1:-/usr/sbin/e80-capture}
case "$BINARY" in /*) ;; *) echo 'absolute binary path required' >&2; exit 2;; esac
ROOT=$(mktemp -d "${TMPDIR:-/overlay/log}/e8-check.XXXXXX")
pid=
cleanup() {
	if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; pid=; fi
	[ ! -f "$ROOT/.fixture-owned" ] || rm -rf -- "$ROOT"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
printf '%s\n' "$$" >"$ROOT/.fixture-owned"
mkdir -p "$ROOT/dev" "$ROOT/proc/sys/kernel/random" \
	"$ROOT/sys/bus/pci/devices/0001:01:00.0/ieee80211/phy9" \
	"$ROOT/sys/kernel/debug/ieee80211/phy9/mt76"
printf '%s\n' 12345678-1234-1234-1234-123456789abc >"$ROOT/proc/sys/kernel/random/boot_id"
for f in uptime interrupts meminfo; do printf 'fixture-%s\n' "$f" >"$ROOT/proc/$f"; done
counter="$ROOT/sys/kernel/debug/ieee80211/phy9/mt76/xmit-queues"
echo BEFORE-NATIVE-FAULT >"$counter"
mkfifo "$ROOT/dev/kmsg"
exec 3<>"$ROOT/dev/kmsg"
start() {
	"$BINARY" --root "$ROOT" --sample-ms 100 --post-ms 1500 >"$ROOT/stdout" 2>>"$ROOT/stderr" &
	pid=$!
	for n in 1 2 3 4 5 6 7 8 9 10; do
		[ ! -S "$ROOT/var/run/e80-capture/control" ] || break
		sleep 1
	done
	kill -0 "$pid"
}
start
sleep 1
[ ! -d "$ROOT/overlay" ]
stamp=$(awk '{printf "%.0f", $1*1000000}' /proc/uptime)
printf '6,11,%s,-;mt7615e 0001:01:00.0: Message 000049ed (seq 1) timeout\n' "$stamp" >&3
saved=$("$BINARY" --root "$ROOT" --freeze)
case "$saved" in /overlay/log/e80-capture/event-*) ;; *) cat "$ROOT/stderr"; exit 1;; esac
event="$ROOT$saved"
grep -q BEFORE-NATIVE-FAULT "$event/pre.txt"
grep -q phy9 "$event/pre.txt"
sha256sum "$event/meta.txt" "$event/pre.txt" "$event/kernel.txt" >"$ROOT/initial.sha256"
echo AFTER-NATIVE-FAULT >"$counter"
sleep 2
grep -q AFTER-NATIVE-FAULT "$event/post.txt"
sha256sum -c "$ROOT/initial.sha256"
grep -E 'VmRSS:|VmData:' "/proc/$pid/status"
kill "$pid"; wait "$pid"; pid=
start
sleep 1
stamp=$(awk '{printf "%.0f", $1*1000000}' /proc/uptime)
printf '6,12,%s,-;mt7615e 0001:01:00.0: Message 000049ed (seq 2) timeout\n' "$stamp" >&3
[ "$("$BINARY" --root "$ROOT" --freeze)" = "$saved" ]
[ "$(find "$ROOT/overlay/log/e80-capture" -maxdepth 1 -type d -name 'event-*' | wc -l)" -eq 1 ]
sha256sum -c "$ROOT/initial.sha256"
echo 'PASS native fixture: prehistory, first-timeout commit/ack, post, immutable evidence, restart dedup; no live radio operations'
