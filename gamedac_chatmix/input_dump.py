#!/usr/bin/env python3
"""Dump Linux input events from SteelSeries GameDAC-related event nodes."""
from __future__ import annotations

import argparse
import os
import pathlib
import select
import struct
import time
from typing import Optional

STEELSERIES_VENDOR = "1038"
STEELSERIES_PRODUCT = "12cb"
EVENT_STRUCT = struct.Struct("llHHI")

EV_NAMES = {
    0x00: "SYN",
    0x01: "KEY",
    0x02: "REL",
    0x03: "ABS",
    0x04: "MSC",
    0x11: "LED",
}

REL_NAMES = {
    0x06: "HWHEEL",
    0x07: "DIAL",
    0x08: "WHEEL",
}

KEY_NAMES = {
    0x100: "BTN_0",
    0x101: "BTN_1",
    0x102: "BTN_2",
    0x103: "BTN_3",
    0x110: "BTN_LEFT",
    0x111: "BTN_RIGHT",
    0x112: "BTN_MIDDLE",
}


def _read_file(path: pathlib.Path) -> Optional[str]:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _parse_product_uevent(uevent: str) -> tuple[str, str]:
    product = ""
    for line in uevent.splitlines():
        if line.startswith("PRODUCT="):
            product = line.split("=", 1)[1]
            break
    parts = product.split("/")
    if len(parts) < 3:
        return "", ""
    return parts[1][-4:].lower(), parts[2][-4:].lower()


def _steelseries_event_nodes() -> list[str]:
    base = pathlib.Path("/sys/class/input")
    if not base.exists():
        return []

    nodes: list[str] = []
    for event in sorted(base.glob("event*")):
        uevent = _read_file(event / "device" / "uevent") or ""
        vendor, product = _parse_product_uevent(uevent)
        if vendor == STEELSERIES_VENDOR and product == STEELSERIES_PRODUCT:
            nodes.append(f"/dev/input/{event.name}")
    return nodes


def _format_event(ev_type: int, code: int, value: int) -> str:
    ev_name = EV_NAMES.get(ev_type, f"0x{ev_type:02x}")
    code_name = f"0x{code:03x}"
    if ev_type == 0x02:
        code_name = REL_NAMES.get(code, code_name)
    elif ev_type == 0x01:
        code_name = KEY_NAMES.get(code, code_name)
    return f"{ev_name:<3} {code_name:<12} value={value}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", help="/dev/input/eventX")
    parser.add_argument("--auto", action="store_true", help="pick first SteelSeries input event node")
    parser.add_argument("--all", action="store_true", help="listen on all SteelSeries input event nodes")
    parser.add_argument("--duration", type=float, default=0.0, help="seconds to read (0=forever)")
    args = parser.parse_args()

    nodes: list[str]
    if args.device:
        nodes = [args.device]
    else:
        candidates = _steelseries_event_nodes()
        if not candidates:
            print("No SteelSeries event nodes found.")
            return 1
        nodes = candidates if args.all else [candidates[0]]
        if not args.auto and not args.all:
            print("No device selected. Use --device /dev/input/eventX or --auto/--all.")
            return 2

    fds: dict[int, str] = {}
    for node in nodes:
        try:
            fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        except PermissionError:
            print(f"Permission denied opening {node}. Run with sudo or adjust input permissions.")
            continue
        except OSError as exc:
            print(f"Failed to open {node}: {exc}")
            continue
        fds[fd] = node

    if not fds:
        return 1

    print("Listening on:")
    for node in fds.values():
        print(f"  {node}")

    end = time.time() + args.duration if args.duration > 0 else None
    try:
        while True:
            if end is not None and time.time() >= end:
                break
            readable, _, _ = select.select(list(fds), [], [], 0.5)
            for fd in readable:
                try:
                    data = os.read(fd, EVENT_STRUCT.size)
                except OSError as exc:
                    print(f"read failed on {fds[fd]}: {exc}")
                    continue
                if len(data) != EVENT_STRUCT.size:
                    continue
                sec, usec, ev_type, code, value = EVENT_STRUCT.unpack(data)
                ts = f"{sec}.{usec:06d}"
                print(f"[{fds[fd]}] {ts} {_format_event(ev_type, code, value)}")
    finally:
        for fd in list(fds):
            try:
                os.close(fd)
            except OSError:
                pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
