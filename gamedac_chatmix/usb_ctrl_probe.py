#!/usr/bin/env python3
"""Probe vendor USB control transfers on SteelSeries GameDAC (1038:12cb)."""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import usb.core
import usb.util

VENDOR_ID = 0x1038
PRODUCT_ID = 0x12CB
REQ_TYPE_IN_VENDOR_DEV = 0xC0
REQ_TYPE_OUT_VENDOR_DEV = 0x40


@dataclass(frozen=True)
class CtrlSpec:
    request: int
    value: int
    index: int
    length: int


def _hex(data: bytes) -> str:
    return " ".join(f"{b:02x}" for b in data)


def _iter_values(spec: str) -> Iterable[int]:
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            start_s, end_s = token.split("-", 1)
            start = int(start_s, 0)
            end = int(end_s, 0)
            step = 1 if start <= end else -1
            for value in range(start, end + step, step):
                yield value & 0xFFFF
            continue
        yield int(token, 0) & 0xFFFF


def _find_device() -> Optional[usb.core.Device]:
    return usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)


def _claim_device(dev: usb.core.Device, interface: Optional[int]) -> int:
    try:
        dev.set_configuration()
    except usb.core.USBError:
        pass

    cfg = dev.get_active_configuration()
    intf = interface if interface is not None else 0

    if intf not in [i.bInterfaceNumber for i in cfg]:
        intf = cfg[(0, 0)].bInterfaceNumber

    if dev.is_kernel_driver_active(intf):
        try:
            dev.detach_kernel_driver(intf)
        except (NotImplementedError, usb.core.USBError):
            pass

    try:
        usb.util.claim_interface(dev, intf)
    except usb.core.USBError:
        pass

    return intf


def _release_device(dev: usb.core.Device, intf: int) -> None:
    try:
        usb.util.release_interface(dev, intf)
    except usb.core.USBError:
        pass
    try:
        dev.attach_kernel_driver(intf)
    except (NotImplementedError, usb.core.USBError):
        pass


def _ctrl_read(dev: usb.core.Device, spec: CtrlSpec, timeout_ms: int) -> bytes:
    data = dev.ctrl_transfer(
        REQ_TYPE_IN_VENDOR_DEV,
        spec.request,
        spec.value,
        spec.index,
        spec.length,
        timeout=timeout_ms,
    )
    return bytes(data)


def _ctrl_write(dev: usb.core.Device, spec: CtrlSpec, payload: bytes, timeout_ms: int) -> int:
    return int(
        dev.ctrl_transfer(
            REQ_TYPE_OUT_VENDOR_DEV,
            spec.request,
            spec.value,
            spec.index,
            payload,
            timeout=timeout_ms,
        )
    )


def cmd_read(args: argparse.Namespace) -> int:
    dev = _find_device()
    if dev is None:
        print("GameDAC USB device 1038:12cb not found.")
        return 1

    intf = _claim_device(dev, args.interface)
    spec = CtrlSpec(args.request, args.value, args.index, args.length)

    try:
        data = _ctrl_read(dev, spec, args.timeout_ms)
        print(
            f"read req=0x{spec.request:02x} val=0x{spec.value:04x} "
            f"idx=0x{spec.index:04x} len={spec.length}: {_hex(data)}"
        )
    except usb.core.USBError as exc:
        print(f"read failed: {exc}")
        return 1
    finally:
        _release_device(dev, intf)

    return 0


def cmd_write(args: argparse.Namespace) -> int:
    dev = _find_device()
    if dev is None:
        print("GameDAC USB device 1038:12cb not found.")
        return 1

    intf = _claim_device(dev, args.interface)
    spec = CtrlSpec(args.request, args.value, args.index, len(args.payload))

    try:
        wrote = _ctrl_write(dev, spec, bytes(args.payload), args.timeout_ms)
        print(
            f"wrote={wrote} req=0x{spec.request:02x} val=0x{spec.value:04x} "
            f"idx=0x{spec.index:04x} data={_hex(bytes(args.payload))}"
        )
    except usb.core.USBError as exc:
        print(f"write failed: {exc}")
        return 1
    finally:
        _release_device(dev, intf)

    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    dev = _find_device()
    if dev is None:
        print("GameDAC USB device 1038:12cb not found.")
        return 1

    intf = _claim_device(dev, args.interface)
    hits = 0

    requests = list(_iter_values(args.requests))
    values = list(_iter_values(args.values))
    indexes = list(_iter_values(args.indexes))

    try:
        for req in requests:
            for value in values:
                for index in indexes:
                    spec = CtrlSpec(req & 0xFF, value, index, args.length)
                    try:
                        data = _ctrl_read(dev, spec, args.timeout_ms)
                    except usb.core.USBError:
                        continue
                    if args.nonzero_only and not any(data):
                        continue
                    print(
                        f"req=0x{spec.request:02x} val=0x{spec.value:04x} "
                        f"idx=0x{spec.index:04x}: {_hex(data)}"
                    )
                    hits += 1
    finally:
        _release_device(dev, intf)

    if hits == 0:
        print("No successful control reads matched the filter.")
        return 1
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    dev = _find_device()
    if dev is None:
        print("GameDAC USB device 1038:12cb not found.")
        return 1

    intf = _claim_device(dev, args.interface)
    spec = CtrlSpec(args.request, args.value, args.index, args.length)

    print(
        f"watching req=0x{spec.request:02x} val=0x{spec.value:04x} "
        f"idx=0x{spec.index:04x} every {args.interval_ms}ms"
    )

    prev: Optional[bytes] = None
    deadline = time.time() + args.duration if args.duration > 0 else None

    try:
        while True:
            if deadline is not None and time.time() >= deadline:
                break
            try:
                data = _ctrl_read(dev, spec, args.timeout_ms)
            except usb.core.USBError as exc:
                print(f"read failed: {exc}")
                return 1
            if prev != data:
                print(f"{time.time():.3f}: {_hex(data)}")
                prev = data
            time.sleep(args.interval_ms / 1000.0)
    finally:
        _release_device(dev, intf)

    return 0


def _parse_payload(spec: str) -> bytes:
    parts = spec.replace(",", " ").replace(":", " ").split()
    out = bytearray()
    for part in parts:
        p = part.lower()
        if p.startswith("0x"):
            p = p[2:]
        out.append(int(p, 16) & 0xFF)
    return bytes(out)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--interface", type=int, help="USB interface number to claim")
    parser.add_argument("--timeout-ms", type=int, default=1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_read = sub.add_parser("read", help="single vendor control read")
    p_read.add_argument("--request", type=lambda s: int(s, 0), required=True)
    p_read.add_argument("--value", type=lambda s: int(s, 0), default=0)
    p_read.add_argument("--index", type=lambda s: int(s, 0), default=0)
    p_read.add_argument("--length", type=int, default=64)
    _add_common(p_read)

    p_write = sub.add_parser("write", help="single vendor control write")
    p_write.add_argument("--request", type=lambda s: int(s, 0), required=True)
    p_write.add_argument("--value", type=lambda s: int(s, 0), default=0)
    p_write.add_argument("--index", type=lambda s: int(s, 0), default=0)
    p_write.add_argument("--payload", type=_parse_payload, required=True, help="hex bytes")
    _add_common(p_write)

    p_scan = sub.add_parser("scan", help="scan vendor control reads")
    p_scan.add_argument("--requests", default="0-255", help="request list/range")
    p_scan.add_argument("--values", default="0", help="wValue list/range")
    p_scan.add_argument("--indexes", default="0", help="wIndex list/range")
    p_scan.add_argument("--length", type=int, default=64)
    p_scan.add_argument("--nonzero-only", action="store_true")
    _add_common(p_scan)

    p_watch = sub.add_parser("watch", help="poll a control read and print diffs")
    p_watch.add_argument("--request", type=lambda s: int(s, 0), required=True)
    p_watch.add_argument("--value", type=lambda s: int(s, 0), default=0)
    p_watch.add_argument("--index", type=lambda s: int(s, 0), default=0)
    p_watch.add_argument("--length", type=int, default=64)
    p_watch.add_argument("--interval-ms", type=int, default=100)
    p_watch.add_argument("--duration", type=float, default=0.0)
    _add_common(p_watch)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.cmd == "read":
        return cmd_read(args)
    if args.cmd == "write":
        return cmd_write(args)
    if args.cmd == "scan":
        return cmd_scan(args)
    if args.cmd == "watch":
        return cmd_watch(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
