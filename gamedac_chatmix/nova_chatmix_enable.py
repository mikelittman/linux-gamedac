#!/usr/bin/env python3
"""Enable Nova Pro ChatMix mode and print decoded knob events."""
from __future__ import annotations

import argparse
import fcntl
import os
import pathlib
import select
import time
from typing import Optional

STEELSERIES_VENDOR = "1038"
STEELSERIES_PRODUCT = "12cb"

PARAM_CHATMIX_STATE = 0x49
PARAM_SONAR_ICON = 0x8D
PARAM_CHATMIX_CONTROLS = 0x45
REPORT_ID = 0x03
CMD_SET_PARAMETER = 0x06
IOC_NRBITS = 8
IOC_TYPEBITS = 8
IOC_SIZEBITS = 14
IOC_NRSHIFT = 0
IOC_TYPESHIFT = IOC_NRSHIFT + IOC_NRBITS
IOC_SIZESHIFT = IOC_TYPESHIFT + IOC_TYPEBITS
IOC_DIRSHIFT = IOC_SIZESHIFT + IOC_SIZEBITS
IOC_WRITE = 1
IOC_READ = 2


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


def _candidate_nodes() -> list[str]:
    base = pathlib.Path("/sys/class/hidraw")
    if not base.exists():
        return []

    candidates: list[str] = []
    for node in sorted(base.iterdir()):
        uevent = _read_file(node / "device" / "uevent") or ""
        vendor, product = _parse_hid_id(uevent)
        if vendor == STEELSERIES_VENDOR and product == STEELSERIES_PRODUCT:
            candidates.append(f"/dev/{node.name}")
    return candidates


def _encode_packet(param: int, *values: int) -> bytes:
    payload = bytearray(64)
    # Report ID 0x03, then command opcode 0x06 (set-parameter).
    payload[0] = REPORT_ID
    payload[1] = CMD_SET_PARAMETER
    payload[2] = param & 0xFF
    for idx, value in enumerate(values, start=3):
        if idx >= 64:
            break
        payload[idx] = value & 0xFF
    return bytes(payload)


def _ioc(direction: int, ioc_type: str, nr: int, size: int) -> int:
    return (
        (direction << IOC_DIRSHIFT)
        | (ord(ioc_type) << IOC_TYPESHIFT)
        | (nr << IOC_NRSHIFT)
        | (size << IOC_SIZESHIFT)
    )


def _hid_iocs_feature(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x06, length)


def _hid_iocs_output(length: int) -> int:
    return _ioc(IOC_WRITE | IOC_READ, "H", 0x0B, length)


def _send_packet(fd: int, packet: bytes, transport: str) -> None:
    if transport == "feature":
        buf = bytearray(packet)
        fcntl.ioctl(fd, _hid_iocs_feature(len(buf)), buf, True)
        return
    if transport == "output":
        buf = bytearray(packet)
        fcntl.ioctl(fd, _hid_iocs_output(len(buf)), buf, True)
        return
    if transport == "write":
        written = os.write(fd, packet)
        if written != len(packet):
            raise OSError(f"short write: {written}/{len(packet)}")
        return
    raise ValueError(f"unknown transport: {transport}")


def _decode_and_print(frame: bytes) -> None:
    if len(frame) < 3:
        return
    # Observed devices may place 0x07 at byte0 (no report-id prefix) or byte1 (with report-id).
    views = []
    if frame[0] == 0x07:
        views.append((frame[1], frame[2:]))
    if len(frame) >= 4 and frame[1] == 0x07:
        views.append((frame[2], frame[3:]))

    for param, payload in views:
        if param == PARAM_CHATMIX_CONTROLS and len(payload) >= 2:
            game = payload[0]
            chat = payload[1]
            print(f"event chatmix game={game:3d} chat={chat:3d}")
            return
        if param == PARAM_CHATMIX_STATE and payload:
            print(f"event chatmix_state={payload[0]}")
            return
        if param == PARAM_SONAR_ICON and payload:
            print(f"event sonar_icon={payload[0]}")
            return

    preview = " ".join(f"{b:02x}" for b in frame[:16])
    print(f"event raw {preview}")


def _read_events(listen_fds: dict[int, str], duration: float) -> None:
    end = time.time() + duration if duration > 0 else None
    while True:
        if end is not None and time.time() >= end:
            return
        r, _, _ = select.select(list(listen_fds), [], [], 0.5)
        if not r:
            continue
        for fd in r:
            node = listen_fds.get(fd, "unknown")
            try:
                frame = os.read(fd, 64)
            except OSError as exc:
                print(f"read failed on {node}: {exc}")
                continue
            if not frame:
                continue
            print(f"[{node}] ", end="")
            _decode_and_print(frame)


def _choose_device(args: argparse.Namespace) -> Optional[str]:
    if args.device:
        return args.device
    nodes = _candidate_nodes()
    if not nodes:
        return None
    if args.node == "first":
        return nodes[0]
    if args.node == "last":
        return nodes[-1]
    for node in nodes:
        if node.endswith(args.node):
            return node
    return nodes[-1]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", help="explicit /dev/hidrawX")
    parser.add_argument(
        "--node",
        default="last",
        help="when auto-selecting: first, last, or hidraw index (e.g. 3)",
    )
    parser.add_argument("--duration", type=float, default=20.0, help="event read seconds after init")
    parser.add_argument(
        "--transport",
        choices=["auto", "feature", "output", "write"],
        default="auto",
        help="how to send control packet(s)",
    )
    parser.add_argument(
        "--listen",
        choices=["all", "selected"],
        default="all",
        help="listen on all Nova hidraw nodes or only selected device",
    )
    parser.add_argument("--no-listen", action="store_true", help="send packets and exit without reading events")
    parser.add_argument("--disable", action="store_true", help="send ChatMix disable packet")
    parser.add_argument("--no-sonar-icon", action="store_true", help="skip Sonar icon enable packet")
    parser.add_argument("--center", action="store_true", help="send game/chat 100/100 control packet")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    device = _choose_device(args)
    if not device:
        print("No SteelSeries Nova Pro hidraw device found. Use --device /dev/hidrawX.")
        return 2

    nodes = _candidate_nodes()
    listen_nodes = [device] if args.listen == "selected" else (nodes or [device])
    listen_fds: dict[int, str] = {}
    open_fds: list[int] = []

    try:
        fd = os.open(device, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        open_fds.append(fd)
    except PermissionError:
        print(f"Permission denied opening {device}. Run with sudo or adjust udev permissions.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    print(f"Using {device}")
    try:
        for node in listen_nodes:
            try:
                listen_fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                listen_fds[listen_fd] = node
                open_fds.append(listen_fd)
            except OSError as exc:
                print(f"Could not open listener {node}: {exc}")

        packets = []
        if args.disable:
            packets.append(("ChatMix state OFF", _encode_packet(PARAM_CHATMIX_STATE, 0x00)))
        else:
            packets.append(("ChatMix state ON", _encode_packet(PARAM_CHATMIX_STATE, 0x01)))
        if not args.no_sonar_icon:
            packets.append(("Sonar icon ON", _encode_packet(PARAM_SONAR_ICON, 0x01)))
        if args.center:
            packets.append(("ChatMix controls 100/100", _encode_packet(PARAM_CHATMIX_CONTROLS, 100, 100)))

        transports = [args.transport] if args.transport != "auto" else ["feature", "output", "write"]
        for description, packet in packets:
            sent = False
            for transport in transports:
                try:
                    _send_packet(fd, packet, transport)
                    print(f"Sent via {transport}: {description}")
                    sent = True
                    break
                except OSError as exc:
                    print(f"Send via {transport} failed for '{description}': {exc}")
            if not sent:
                print(f"Failed to send packet: {description}")

        if args.no_listen:
            return 0
        if not listen_fds:
            print("No readable listeners opened; skipping event read.")
            return 1
        print("Listening for events, turn/press the dial now...")
        _read_events(listen_fds, args.duration)
    except OSError as exc:
        print(f"I/O failed: {exc}")
        return 1
    finally:
        for open_fd in open_fds:
            try:
                os.close(open_fd)
            except OSError:
                pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
