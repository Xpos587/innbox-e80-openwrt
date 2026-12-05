# Passive E80 flight recorder

> **Deployment suspended, 5 December 2026.** A subsequent outage of both Wi-Fi
> bands required the owner to physically restart the router. The whole deployed
> `e80mon` service was stopped and disabled as a precaution. The incident bundle
> survived, but neither the sampler nor automatic recovery is cleared of
> involvement. Host/native fixture success below is not operational-safety proof.
> Do not re-enable this collector or recovery script on that basis.

Small Linux/libc daemon for the MT7663 at PCI `0001:01:00.0`. It reads cached
software queue/PM counters, uptime, interrupts and a bounded memory summary.
It does not issue MCU commands, access MMIO selectors, scan, reset a device,
restart Wi-Fi, or contact a network service. The control socket is local-only.

## Capture contract

- One independently supervised process; singleton `flock`.
- Completed samples every five seconds in `/var/run/e80-capture`: 24 slots,
  at most 8 KiB each, approximately two minutes. Target phy is resolved from
  the exact PCI endpoint, including after phy renumbering.
- Nonblocking `/dev/kmsg` keeps sequence numbers/timestamps in a 128 KiB RAM
  tail. Startup history, sequence gaps, reader failures and restart gaps are
  explicit. Historical boot messages do not become fresh incidents.
- The first exact target MCU timeout pins the completed prehistory and kernel
  tail in RAM, then commits them to
  `/overlay/log/e80-capture/event-<boot-uuid>-<first-kernel-sequence>`.
  File `fsync`, staging-directory `fsync`, atomic rename and parent-directory
  `fsync` precede a successful acknowledgement.
- `meta.txt`, `pre.txt` and `kernel.txt` are not modified after initial commit.
  `ready.txt` marks committed initial evidence. Absence of that marker means
  an interrupted/incomplete initial write, not success.
- A separate bounded 128 KiB posthistory is collected for 30 seconds and
  published once as `post.txt`. Its footer describes completion, early stop
  or restart gaps. Missing `post.txt` means posthistory is not finalized;
  the initial evidence remains valid and independently committed.
- Repeated timeouts coalesce. A new incident requires 300 seconds without a
  matching timeout and successful initial/post commits for the previous one.
  Persistence failures keep the earliest incident pinned instead of replacing
  its only remaining data. Retries have a 30-second backoff, including across
  process restarts. RAM cannot survive a router reboot or power loss.
- At most three published incidents plus one staging bundle, each at most
  512 KiB (about 2 MiB maximum payload). Replacement is fully staged before
  the oldest eligible bundle is retired. Incomplete recorder bundles are
  eligible too, so interrupted writes cannot permanently exhaust the quota.
  Only strict generated directory names containing known regular files are
  retired; symlinks, unknown entries and unrelated files are not removed.
  The filesystem must retain a 2 MiB free-space reserve.
- Healthy sampling does not write to the persistent capture directory. RAM
  samples/checkpoints and the process itself still consume memory and CPU.

`e80-capture --freeze` requests a durable-initial-evidence acknowledgement;
it does **not** invent an incident. It fails if no recent matching timeout
has been captured. The client waits at most 1.8 seconds. The watchdog also
wraps it in `timeout -k 1 2` (three-second worst-case kill bound), logs a
failure explicitly, and does not wait indefinitely. Capture runs independently
of recovery cooldown, exhausted retry budgets and blocked recovery operations.

## Build and checks

Use absolute paths for the checkout, compiler and output. For example:

```sh
PROJECT=/absolute/path/to/innbox-e80-openwrt
CC=/absolute/path/to/mips-openwrt-linux-musl-gcc
OUTPUT=/absolute/path/to/e80-capture
"$CC" -std=c11 -Os -Wall -Wextra -Werror -s \
  "$PROJECT/tools/e80-capture/e80-capture.c" -o "$OUTPUT"
uv run --offline --no-project "$PROJECT/tests/check-capture.py"
uv run --offline --no-project "$PROJECT/tests/check-native.py"
```

The host check uses `cc`, Python's standard library and isolated filesystem/FIFO
fixtures. It covers prehistory, ring wrap, first-trigger commit, posthistory,
immutable initial evidence, endpoint matching, concurrent acknowledgements,
restart/gap handling, ENOSPC recovery with pinned first data, incomplete
retention, saturated-post restart and injected directory-`fsync` failures.

For an already compiled target binary, the router-only fixture check is:

```sh
/bin/sh /absolute/path/to/tests/check-capture-router.sh \
  /absolute/path/to/e80-capture
```

That check uses a private fixture directory and FIFO, never real `/dev/kmsg`
or radio controls. Its temporary files default to disk-backed `/overlay/log`.
The source archive is not an installable firmware package: compile the daemon
for the target before using the procd instance in `/etc/init.d/e80mon`.
Do not copy the whole runtime tree onto a router.

## Observed validation and limits

On 5 December 2026 the MIPS big-endian soft-float build passed the native fixture
check. Binary size was 23,276 bytes; final fixture RSS was 828 KiB and initial live
RSS was 840 KiB. These are point measurements, not universal upper bounds.
Only the monitoring service was restarted for deployment; no new firmware,
network/wpad restart, PCI reset or synthetic live-radio failure was used.

The ring is bounded, not an unlimited archive or a firmware core dump. Samples
contain explicit read errors and truncation markers. A crash can lose data
since the last RAM checkpoint; reboot loses all RAM-only data. Read-only cached
getters were verified for the deployed driver; a future driver's getter must
be reviewed before reuse. These checks do not prove that the initiating
MCU/firmware/PCIe fault has been diagnosed or fixed.
