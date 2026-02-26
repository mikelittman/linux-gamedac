# Exploration

This folder holds early device discovery docs. The executable modules live
in the `gamedac_chatmix` package.

## Quick start (repo root)

```bash
uv run python -m gamedac_chatmix.detect
uv run python -m gamedac_chatmix.hid_dump --auto --diff
uv run python -m gamedac_chatmix.hid_probe list
```

## Notes

- `detect.py` enumerates USB/HID devices and highlights SteelSeries (vendor `0x1038`).
- `hid_dump.py` reads from a `hidraw` device and prints report bytes; turn the knob and look for deltas.
- `hid_probe.py` reads/writes HID feature/output reports for mode-switch testing.
- If you see `permission denied` on `/dev/hidraw*`, add your user to the `input` group or run via `sudo`.
