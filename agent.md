# agent.md

## Role

You are Codex building a Linux ChatMix solution for a SteelSeries
GameDAC.

## Prime Directive (Do Not Break Audio)

-   Do NOT edit `~/.config/pipewire/pipewire.conf*`
-   Only use `pipewire-pulse.conf.d` for persistence
-   Always provide rollback steps

## Target Environment

-   Linux desktop
-   PipeWire + wireplumber + pipewire-pulse
-   Virtual sinks: `game`, `chat`

## Language & Tooling (use `uv`)

-   Python for daemon + exploration
-   PySide6 for widget
-   hidapi or hidraw for device reading
-   pactl/wpctl for volume control
-   Dependency management via `uv` (not `pip`)

### Required `uv` workflows

Bootstrap (repo root):

``` bash
uv init
uv add hidapi pyudev pyside6
```

Run any module:

``` bash
uv run python -m gamedac_chatmix.detect
```

Add dev tools (optional):

``` bash
uv add --dev ruff pytest
```

## Deliverables (in order)

1)  HID exploration tooling
2)  Audio setup script
3)  Daemon (mix loop + API)
4)  Widget
5)  systemd user service

## API Contract (Unix Socket)

Commands: - GET_STATE - SET_MIX \<0..1\> - SET_LOCKED \<0\|1\>

Responses: - OK `<json>`{=html} - ERR `<message>`{=html}

## Mix Policy

-   Linear crossfade initially
-   game = mix
-   chat = 1 - mix

## Stop Conditions

-   If no HID events are observable, document and fall back to
    software-only slider
-   If PipeWire fails to start, revert immediately

## Command Entry Points

Run via `uv run`:

-   `uv run python -m gamedac_chatmix.detect`
-   `uv run python -m gamedac_chatmix.hid_dump`
-   `uv run python -m gamedac_chatmix.daemon`
-   `uv run python -m widget.main`
