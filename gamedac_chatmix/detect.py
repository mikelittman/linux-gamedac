#!/usr/bin/env python3
"""Enumerate USB and hidraw devices, highlighting SteelSeries (vendor 0x1038)."""
from __future__ import annotations

import argparse
import pathlib
from typing import Dict, Iterable, List, Optional

STEELSERIES_VENDOR = "1038"


def _read_file(path: pathlib.Path) -> Optional[str]:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _sysfs_usb_devices() -> List[Dict[str, str]]:
    devices: List[Dict[str, str]] = []
    base = pathlib.Path("/sys/bus/usb/devices")
    if not base.exists():
        return devices
    for dev in base.iterdir():
        id_vendor = _read_file(dev / "idVendor")
        id_product = _read_file(dev / "idProduct")
        if not id_vendor or not id_product:
            continue
        info = {
            "path": str(dev),
            "vendor": id_vendor.lower(),
            "product": id_product.lower(),
            "product_name": _read_file(dev / "product") or "",
            "manufacturer": _read_file(dev / "manufacturer") or "",
            "serial": _read_file(dev / "serial") or "",
        }
        devices.append(info)
    return devices


def _sysfs_hidraw_devices() -> List[Dict[str, str]]:
    devices: List[Dict[str, str]] = []
    base = pathlib.Path("/sys/class/hidraw")
    if not base.exists():
        return devices
    for node in sorted(base.iterdir()):
        dev = node / "device"
        uevent = _read_file(dev / "uevent") or ""
        parsed = {}
        for line in uevent.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            parsed[key] = value

        hid_id = parsed.get("HID_ID", "")
        vendor = ""
        product = ""
        parts = hid_id.split(":")
        if len(parts) == 3:
            vendor = parts[1][-4:].lower()
            product = parts[2][-4:].lower()

        info = {
            "hidraw": f"/dev/{node.name}",
            "vendor": vendor,
            "product": product,
            "name": parsed.get("HID_NAME", ""),
            "phys": parsed.get("HID_PHYS", ""),
            "sysfs": str(dev),
        }
        devices.append(info)
    return devices


def _format_usb(dev: Dict[str, str]) -> str:
    tag = "STEELSERIES" if dev["vendor"] == STEELSERIES_VENDOR else "usb"
    return (
        f"[{tag}] {dev['vendor']}:{dev['product']} {dev['product_name']}"
        f" ({dev['manufacturer']}) serial={dev['serial']}\n"
        f"  sysfs={dev['path']}"
    ).strip()


def _format_hidraw(dev: Dict[str, str]) -> str:
    tag = "STEELSERIES" if dev["vendor"] == STEELSERIES_VENDOR else "hidraw"
    return (
        f"[{tag}] {dev['vendor']}:{dev['product']} {dev['hidraw']} {dev['name']}"
        f"\n  phys={dev['phys']} sysfs={dev['sysfs']}"
    ).strip()


def _print_section(title: str, lines: Iterable[str]) -> None:
    print(f"\n== {title} ==")
    printed = False
    for line in lines:
        print(line)
        printed = True
    if not printed:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only-steelseries", action="store_true")
    args = parser.parse_args()

    usb = _sysfs_usb_devices()
    hidraw = _sysfs_hidraw_devices()

    if args.only_steelseries:
        usb = [d for d in usb if d["vendor"] == STEELSERIES_VENDOR]
        hidraw = [d for d in hidraw if d["vendor"] == STEELSERIES_VENDOR]

    _print_section("USB devices", [_format_usb(d) for d in usb])
    _print_section("hidraw devices", [_format_hidraw(d) for d in hidraw])

    if not usb and not hidraw:
        print("\nNo devices found. Are sysfs and /dev/hidraw available?")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
