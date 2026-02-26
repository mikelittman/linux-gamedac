#!/usr/bin/env python3
"""Enable Nova Pro ChatMix mode and print decoded knob events."""
from __future__ import annotations

import argparse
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
    payload[0] = 0x06
    payload[1] = param & 0xFF
    for idx, value in enumerate(values, start=2):
        if idx >= 64:
            break
        payload[idx] = value & 0xFF
    return bytes(payload)


def _send(fd: int, packet: bytes) -> None:
    written = os.write(fd, packet)
    if written != len(packet):
        raise OSError(f"short write: {written}/{len(packet)}")


def _decode_and_print(frame: bytes) -> None:
    if len(frame) < 2:
        return
    prefix = frame[0]
    param = frame[1]
    if prefix == 0x07 and param == PARAM_CHATMIX_CONTROLS and len(frame) >= 4:
        game = frame[2]
        chat = frame[3]
        print(f"event chatmix game={game:3d} chat={chat:3d}")
        return
    if prefix == 0x07 and param == PARAM_CHATMIX_STATE and len(frame) >= 3:
        print(f"event chatmix_state={frame[2]}")
        return
    if prefix == 0x07 and param == PARAM_SONAR_ICON and len(frame) >= 3:
        print(f"event sonar_icon={frame[2]}")
        return

    preview = " ".join(f"{b:02x}" for b in frame[:16])
    print(f"event raw {preview}")


def _read_events(fd: int, duration: float) -> None:
    end = time.time() + duration if duration > 0 else None
    while True:
        if end is not None and time.time() >= end:
            return
        r, _, _ = select.select([fd], [], [], 0.5)
        if not r:
            continue
        try:
            frame = os.read(fd, 64)
        except OSError as exc:
            print(f"read failed: {exc}")
            return
        if not frame:
            continue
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

    try:
        fd = os.open(device, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    except PermissionError:
        print(f"Permission denied opening {device}. Run with sudo or adjust udev permissions.")
        return 1
    except OSError as exc:
        print(f"Failed to open {device}: {exc}")
        return 1

    print(f"Using {device}")
    try:
        if args.disable:
            print("Sending: ChatMix state OFF")
            _send(fd, _encode_packet(PARAM_CHATMIX_STATE, 0x00))
        else:
            print("Sending: ChatMix state ON")
            _send(fd, _encode_packet(PARAM_CHATMIX_STATE, 0x01))

        if not args.no_sonar_icon:
            print("Sending: Sonar icon ON")
            _send(fd, _encode_packet(PARAM_SONAR_ICON, 0x01))

        if args.center:
            print("Sending: ChatMix controls 100/100")
            _send(fd, _encode_packet(PARAM_CHATMIX_CONTROLS, 100, 100))

        print("Listening for events, turn/press the dial now...")
        _read_events(fd, args.duration)
    except OSError as exc:
        print(f"I/O failed: {exc}")
        return 1
    finally:
        os.close(fd)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
