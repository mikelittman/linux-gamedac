# plan.md

## Project: GameDAC ChatMix on Linux (exploration → daemon → widget)

### Objective

Enable a SteelSeries GameDAC-style "ChatMix" control on Linux by: 1)
Discovering whether the device exposes knob state via HID/USB. 2)
Mapping knob input to a normalized mix value. 3) Applying that mix to
two PipeWire/Pulse sinks (`game`, `chat`) routed to the real headset
output. 4) Providing a simple GUI widget (tray slider) that mirrors and
can override the hardware knob.

### Non-Goals (for now)

-   Editing PipeWire core configs (`~/.config/pipewire/pipewire.conf*`)
    --- avoid breaking PipeWire again.
-   Full SteelSeries feature parity (EQ, sidetone, etc.).
-   Kernel driver work (only if absolutely necessary later).

------------------------------------------------------------------------

## High-Level Architecture

### Components

-   **Daemon (`gamedac_chatmixd`)**
    -   Detect device interfaces (hidraw, hidapi, or usb control
        transfers).
    -   Read knob events or poll knob state.
    -   Maintain state: `mix` (0..1), optional `master_volume`,
        curve/deadzone.
    -   Apply audio changes via `pactl`/`wpctl`.
    -   Provide local control API for UI (Unix socket preferred).
-   **Widget (`gamedac_chatmix_widget`)**
    -   System tray icon + slider.
    -   Displays current `mix`.
    -   Can set `mix` (and optionally "lock hardware").
    -   Talks to daemon over local API.

### Audio Model

-   Two virtual sinks:
    -   `game` (description "Game")
    -   `chat` (description "Chat")
-   Loopbacks route `game.monitor` and `chat.monitor` into the real
    output sink:
    -   `alsa_output.usb-SteelSeries_Arctis_Nova_Pro-00.analog-stereo`

------------------------------------------------------------------------

## Tooling & Environment (use `uv`)

### Project bootstrap

From repo root:

``` bash
uv init
uv add hidapi pyudev pyside6
```

Run code (no manual venv steps required):

``` bash
uv run python -m gamedac_chatmix.detect
uv run python -m gamedac_chatmix.hid_dump --auto
```

If you want developer tools later (optional):

``` bash
uv add --dev ruff pytest
```

------------------------------------------------------------------------

## Phase Plan

### Phase 0 --- Baseline Audio Setup

Deliverables: - `scripts/setup_audio.sh` - README bring-up instructions

Acceptance: - `pactl list short sinks` shows `game` and `chat` - Apps
can route to both devices

------------------------------------------------------------------------

### Phase 1 --- Device Interface Discovery

-   Enumerate SteelSeries USB devices (vendor 1038)
-   Enumerate `/dev/hidraw*`
-   Dump reports and diff changes

Acceptance: - Turning knob produces observable byte changes OR confirms
no HID events

------------------------------------------------------------------------

### Phase 2 --- Decode Knob

-   Map reports to absolute or relative position
-   Normalize to `mix` in \[0,1\]
-   Debounce and clamp

------------------------------------------------------------------------

### Phase 3 --- Apply Mix

-   `game_gain = mix`
-   `chat_gain = 1 - mix`
-   Apply via `pactl set-sink-volume` (initially)

------------------------------------------------------------------------

### Phase 4 --- Daemon + API

-   Unix socket server
-   Commands: GET_STATE, SET_MIX, SET_LOCKED
-   Use `uv run` for execution and `uv tool run` if you later want
    pinned CLIs

------------------------------------------------------------------------

### Phase 5 --- Widget

-   PySide6 tray app
-   Slider 0--100
-   Sync with daemon
