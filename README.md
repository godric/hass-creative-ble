# Creative Sound Blaster GS5 for Home Assistant

A custom integration that controls the Creative Sound Blaster GS5 soundbar over Bluetooth Low
Energy. It reverse-engineers the protocol the Creative app uses; it isn't affiliated with or
supported by Creative.

## What it exposes

| Entity | What it does |
|---|---|
| Light: Lighting | RGB lighting on/off, overall brightness, one colour for the whole bar, and the six stored presets as effects |
| Select: Lighting mode | The active preset's animation: static, wave, chasers, glowing, peak meter, morph, aurora, colour cycle |
| Light: Colour 1–7 | Each colour of the active preset: the bar's 7 segments in static mode, the animation's palette otherwise |
| Number: Animation speed | 1 (slowest, 6 s per cycle) to 7 (fastest, 0.25 s), for modes that animate |
| Select: Animation direction | Left to right, right to left, or bounce (chasers and wave) |
| Switch: Super Wide | Super Wide on/off |
| Select: Super Wide mode | Near field / far field (selecting one also turns Super Wide on) |
| Select: Output | Speakers / headphones |
| Switch: Display | The front display on/off |

Lighting changes apply to the active preset and are saved in it, like in the Creative app.
Picking a colour on *Lighting* paints all of the preset's colour slots; if its mode has a fixed
palette (colour cycle, aurora), the preset switches to static first. *Colour N* changes one
slot; turning it off paints it black. Slots the mode doesn't have (chasers has 1, peak meter 5,
colour cycle and aurora none) show as unavailable, as do speed and direction for modes without
them.

The bar resets a preset's colours, speed and direction when its mode changes; the integration
writes them back afterwards, repeating colours to fill the new mode's slots. It also remembers
colours through modes that have none (static → aurora → static keeps them), until Home
Assistant restarts.

Not supported: volume and mute (the GS5 ignores Creative's mixer commands over BLE), input
switching, power, and the beat-reaction settings.

## Requirements

- Home Assistant 2025.6 or newer with Bluetooth: a local adapter or an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) with
  `active: true`, within range of the bar.
- The bar advertises as `BLE MF8470` and is discovered automatically.

## Install

With HACS: add this repository as a custom repository (type *Integration*), install
**Creative Sound Blaster GS5**, then restart Home Assistant.

By hand: copy `custom_components/creative_gs5` into your Home Assistant `config/custom_components/`
and restart.

Then accept the discovered device under *Settings → Devices & services*, or add it from
*Add integration*.

## How it behaves

- The integration connects when it needs to, then drops the link after 30 seconds idle so it
  doesn't hold one of the proxy's few connection slots.
- It polls every 5 minutes. Changes made from Home Assistant show up right away; changes made
  with the bar's own buttons show up on the next poll.
- No pairing is needed. The Creative iOS app may stop connecting to the bar, because the bar
  ignores connections from iOS's private addresses; this integration connects the way an
  ESPHome proxy or a computer does, with a fixed address.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`scripts/gs5.py` talks to the bar straight from a computer (`scan`, `state`, `raw` frames),
which is handy for figuring out more of the protocol. [docs/PROTOCOL.md](docs/PROTOCOL.md)
documents the protocol and what has been verified on a real bar.
