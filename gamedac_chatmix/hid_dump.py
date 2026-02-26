#!/usr/bin/env python3
"""Read from hidraw and print report bytes; look for changes when turning the knob."""
from __future__ import annotations

import argparse
import os
import pathlib
import select
import time
from typing import Optional

STEELSERIES_VENDOR = "1038"


def _read_file(path: pathlib.Path) -> Optional[str]:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _list_hidraw_paths() -> list[pathlib.Path]:
    base = pathlib.Path("/sys/class/hidraw")
    if not base.exists():
        return []
    return sorted(base.iterdir())


def _match_vendor(path: pathlib.Path, vendor: str) -> bool:
    uevent = _read_file(path / "device" / "uevent") or ""
    hid_id = ""
    for line in uevent.splitlines():
        if line.startswith("HID_ID="):
            hid_id = line.split("=", 1)[1]
            break
    parts = hid_id.split(":")
    if len(parts) != 3:
        return False
    return parts[1][-4:].lower() == vendor.lower()


def _pick_device(auto: bool, device: Optional[str]) -> Optional[str]:
    if device:
        return device
    if not auto:
        return None
    for node in _list_hidraw_paths():
        if _match_vendor(node, STEELSERIES_VENDOR):
            return f"/dev/{node.name}"
    return None


def _read_loop(fd: int, duration: float, diff_only: bool) -> None:
    end_time = time.time() + duration if duration > 0 else None
    last: Optional[bytes] = None
    while True:
        if end_time is not None and time.time() >= end_time:
            break
        rlist, _, _ = select.select([fd], [], [], 0.5)
        if not rlist:
            continue
        try:
            data = os.read(fd, 64)
        except OSError as exc:
            print(f"read failed: {exc}")
            return
        if not data:
            continue
        if diff_only and last == data:
            continue
        last = data
        hex_bytes = " ".join(f"{b:02x}" for b in data)
        print(hex_bytes)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", help="/dev/hidrawX")
    parser.add_argument("--auto", action="store_true", help="pick first SteelSeries hidraw")
    parser.add_argument("--duration", type=float, default=0.0, help="seconds to read (0=forever)")
    parser.add_argument("--diff", action="store_true", help="only print when report changes")
    args = parser.parse_args()

    device = _pick_device(args.auto, args.device)
    if not device:
        print("No device selected. Use --device /dev/hidrawX or --auto.")
        return 2

    try:
        fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK)
    except PermissionError:
        print(f"Permission denied opening {device}. Try sudo or add user to input group.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    print(f"Reading from {device}. Turn the knob and watch for changes.")
    try:
        _read_loop(fd, args.duration, args.diff)
    finally:
        os.close(fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
