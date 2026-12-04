#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline BusyBox-ash WoL packet and malformed-input checks; no network send."""
from pathlib import Path
import subprocess

wol = Path(__file__).resolve().parents[1] / 'runtime/usr/bin/wol'
packet = b'\xff' * 6 + bytes.fromhex('aabbccddeeff') * 16
for mac in ('aabbccddeeff', 'AA:BB:CC:DD:EE:FF', 'aa-bb-cc-dd-ee-ff'):
    result = subprocess.run(['busybox', 'ash', str(wol), '--print', mac],
                            capture_output=True, check=True)
    assert result.stdout == packet, mac
for mac in ('xxxaa:bb:cc:dd:ee:ff', 'aa:bb:cc:dd:ee', 'aa::bb:cc:dd:ee:ff'):
    result = subprocess.run(['busybox', 'ash', str(wol), '--print', mac], capture_output=True)
    assert result.returncode == 2, mac
print('PASS: 102-byte magic packet, three MAC formats, three malformed-input rejections')
