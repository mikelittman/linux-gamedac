# Exploration

This folder holds early device discovery docs. The executable modules live
in the `gamedac_chatmix` package.

## Quick start (repo root)

```bash
uv run python -m gamedac_chatmix.detect
uv run python -m gamedac_chatmix.hid_dump --auto --diff
uv run python -m gamedac_chatmix.hid_probe list
uv run python -m gamedac_chatmix.nova_chatmix_enable --duration 20 --transport auto --listen all
uv run python -m gamedac_chatmix.input_dump --all --duration 20
uv run python -m gamedac_chatmix.usb_ctrl_probe scan --requests 0-255 --values 0 --indexes 0 --length 64 --nonzero-only
```

## Notes

- `detect.py` enumerates USB/HID devices and highlights SteelSeries (vendor `0x1038`).
- `hid_dump.py` reads from a `hidraw` device and prints report bytes; turn the knob and look for deltas.
- `hid_probe.py` reads/writes HID feature/output reports for mode-switch testing.
- `nova_chatmix_enable.py` sends known Nova Pro ChatMix enable packets and decodes dial events.
- `input_dump.py` dumps `/dev/input/event*` traffic for SteelSeries nodes (dial/button may appear here).
- `usb_ctrl_probe.py` probes vendor USB control transfer reads/writes for mode-switch reverse engineering.
- If you see `permission denied` on `/dev/hidraw*`, add your user to the `input` group or run via `sudo`.
