#!/usr/bin/env python3
"""Probe HID feature/output reports for SteelSeries GameDAC devices."""
from __future__ import annotations

import argparse
import fcntl
import os
import pathlib
from typing import Iterable, Optional

STEELSERIES_VENDOR = "1038"
IOC_NRBITS = 8
IOC_TYPEBITS = 8
IOC_SIZEBITS = 14
IOC_NRSHIFT = 0
IOC_TYPESHIFT = IOC_NRSHIFT + IOC_NRBITS
IOC_SIZESHIFT = IOC_TYPESHIFT + IOC_TYPEBITS
IOC_DIRSHIFT = IOC_SIZESHIFT + IOC_SIZEBITS
IOC_WRITE = 1
IOC_READ = 2


def _ioc(direction: int, ioc_type: str, nr: int, size: int) -> int:
    return (
        (direction << IOC_DIRSHIFT)
        | (ord(ioc_type) << IOC_TYPESHIFT)
        | (nr << IOC_NRSHIFT)
        | (size << IOC_SIZESHIFT)
    )


def _hid_iocs_feature(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x06, length)


def _hid_iocg_feature(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x07, length)


def _hid_iocs_output(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x0B, length)


def _hid_iocg_output(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x0C, length)


def _read_file(path: pathlib.Path) -> Optional[str]:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _parse_hid_id(uevent: str) -> tuple[str, str]:
    hid_id = ""
    for line in uevent.splitlines():
        if line.startswith("HID_ID="):
            hid_id = line.split("=", 1)[1]
            break
    parts = hid_id.split(":")
    if len(parts) != 3:
        return "", ""
    return parts[1][-4:].lower(), parts[2][-4:].lower()


def _steelseries_hidraw_nodes() -> list[str]:
    base = pathlib.Path("/sys/class/hidraw")
    if not base.exists():
        return []
    nodes: list[str] = []
    for node in sorted(base.iterdir()):
        uevent = _read_file(node / "device" / "uevent") or ""
        vendor, _ = _parse_hid_id(uevent)
        if vendor == STEELSERIES_VENDOR:
            nodes.append(f"/dev/{node.name}")
    return nodes


def _pick_device(device: Optional[str], auto: bool) -> Optional[str]:
    if device:
        return device
    if not auto:
        return None
    candidates = _steelseries_hidraw_nodes()
    return candidates[0] if candidates else None


def _parse_hex_bytes(spec: str) -> bytes:
    cleaned = spec.replace(",", " ").replace(":", " ").strip()
    if not cleaned:
        return b""
    parts = cleaned.split()
    values = []
    for part in parts:
        p = part.lower()
        if p.startswith("0x"):
            p = p[2:]
        values.append(int(p, 16) & 0xFF)
    return bytes(values)


def _format_bytes(payload: bytes) -> str:
    return " ".join(f"{b:02x}" for b in payload)


def _feature_get(fd: int, report_id: int, length: int) -> bytes:
    buf = bytearray(length)
    buf[0] = report_id & 0xFF
    out = fcntl.ioctl(fd, _hid_iocg_feature(length), buf, True)
    if isinstance(out, int):
        return bytes(buf)
    return bytes(out)


def _feature_set(fd: int, payload: bytes) -> int:
    length = len(payload)
    buf = bytearray(payload)
    return int(fcntl.ioctl(fd, _hid_iocs_feature(length), buf, True))


def _output_get(fd: int, report_id: int, length: int) -> bytes:
    buf = bytearray(length)
    buf[0] = report_id & 0xFF
    out = fcntl.ioctl(fd, _hid_iocg_output(length), buf, True)
    if isinstance(out, int):
        return bytes(buf)
    return bytes(out)


def _output_set(fd: int, payload: bytes) -> int:
    length = len(payload)
    buf = bytearray(payload)
    return int(fcntl.ioctl(fd, _hid_iocs_output(length), buf, True))


def _iter_report_ids(spec: str) -> Iterable[int]:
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
                yield value & 0xFF
            continue
        yield int(token, 0) & 0xFF


def _open_rw(device: str) -> int:
    return os.open(device, os.O_RDWR | os.O_CLOEXEC)


def cmd_list() -> int:
    nodes = _steelseries_hidraw_nodes()
    if not nodes:
        print("No SteelSeries hidraw devices found.")
        return 1
    for node in nodes:
        print(node)
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    device = _pick_device(args.device, args.auto)
    if not device:
        print("No device selected. Use --device /dev/hidrawX or --auto.")
        return 2
    try:
        fd = _open_rw(device)
    except PermissionError:
        print(f"Permission denied opening {device}. Run with sudo or adjust udev permissions.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    try:
        if args.kind == "feature":
            payload = _feature_get(fd, args.report_id, args.length)
        else:
            payload = _output_get(fd, args.report_id, args.length)
        print(f"{device} {args.kind} report 0x{args.report_id:02x}: {_format_bytes(payload)}")
    except OSError as exc:
        print(f"{args.kind} get failed: {exc}")
        return 1
    finally:
        os.close(fd)
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    device = _pick_device(args.device, args.auto)
    if not device:
        print("No device selected. Use --device /dev/hidrawX or --auto.")
        return 2

    payload = _parse_hex_bytes(args.bytes)
    if not payload:
        print("Payload is empty. Pass --bytes like '06 01'.")
        return 2

    try:
        fd = _open_rw(device)
    except PermissionError:
        print(f"Permission denied opening {device}. Run with sudo or adjust udev permissions.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    try:
        if args.kind == "feature":
            written = _feature_set(fd, payload)
        else:
            written = _output_set(fd, payload)
        print(f"Wrote {written} byte(s) to {device} {args.kind}: {_format_bytes(payload)}")
    except OSError as exc:
        print(f"{args.kind} set failed: {exc}")
        return 1
    finally:
        os.close(fd)
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    device = _pick_device(args.device, args.auto)
    if not device:
        print("No device selected. Use --device /dev/hidrawX or --auto.")
        return 2

    try:
        fd = _open_rw(device)
    except PermissionError:
        print(f"Permission denied opening {device}. Run with sudo or adjust udev permissions.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    hits = 0
    try:
        for report_id in _iter_report_ids(args.report_ids):
            try:
                if args.kind == "feature":
                    payload = _feature_get(fd, report_id, args.length)
                else:
                    payload = _output_get(fd, report_id, args.length)
            except OSError:
                continue
            if args.nonzero_only and not any(payload[1:]):
                continue
            print(f"{args.kind} 0x{report_id:02x}: {_format_bytes(payload)}")
            hits += 1
    finally:
        os.close(fd)

    if hits == 0:
        print("No readable reports matched the filter.")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list SteelSeries hidraw nodes")

    p_get = sub.add_parser("get", help="read a single report")
    p_get.add_argument("--kind", choices=["feature", "output"], default="feature")
    p_get.add_argument("--report-id", type=lambda s: int(s, 0), required=True)
    p_get.add_argument("--length", type=int, default=64)
    p_get.add_argument("--device")
    p_get.add_argument("--auto", action="store_true")

    p_set = sub.add_parser("set", help="write a single report payload")
    p_set.add_argument("--kind", choices=["feature", "output"], default="feature")
    p_set.add_argument("--bytes", required=True, help="hex bytes, first byte must be report id")
    p_set.add_argument("--device")
    p_set.add_argument("--auto", action="store_true")

    p_scan = sub.add_parser("scan", help="try reading many report IDs")
    p_scan.add_argument("--kind", choices=["feature", "output"], default="feature")
    p_scan.add_argument("--report-ids", default="0-255", help="comma/range list, e.g. 0-31,64")
    p_scan.add_argument("--length", type=int, default=64)
    p_scan.add_argument("--nonzero-only", action="store_true")
    p_scan.add_argument("--device")
    p_scan.add_argument("--auto", action="store_true")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.cmd == "list":
        return cmd_list()
    if args.cmd == "get":
        return cmd_get(args)
    if args.cmd == "set":
        return cmd_set(args)
    if args.cmd == "scan":
        return cmd_scan(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
