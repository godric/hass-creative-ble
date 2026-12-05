# Creative Bluetooth speakers for Home Assistant

A custom integration that controls Creative speakers and soundbars over Bluetooth Low Energy.
It reverse-engineers the protocol the Creative app uses; it isn't affiliated with or supported
by Creative.

## Devices

| Device | Advertised as | Status |
|---|---|---|
| Sound Blaster GS5 | `BLE MF8470` | Tested |
| Pebble X | `BLE MF1715` | Untested: same chip and protocol in the Creative app |
| Pebble X Plus | `BLE MF0495` | Untested: same chip and protocol in the Creative app |
| Pebble Nova | `BLE MF1720` | Untested: same chip and protocol in the Creative app |

Entities are created from the features each device reports, so a device only gets what it
has. If you own one of the untested devices, an issue saying what works (or a debug log)
is very welcome.

## Entities

| Entity | What it does |
|---|---|
| Light (the device's main entity) | Lighting on/off, overall brightness, one colour for all of it, and the animation as the effect: static, wave, chasers, glowing, peak meter, morph, aurora, colour cycle |
| Select: Lighting preset | Which of the stored lighting presets is active (6 on the GS5) |
| Number: Animation speed | 1 (slowest, 6 s per cycle) to 7 (fastest, 0.25 s), for modes that animate |
| Select: Animation direction | Left to right, right to left, or bounce (chasers and wave) |
| Light: Colour 1–7 | Each colour of the active preset: the GS5's 7 segments in static mode, the animation's palette otherwise. Hidden from dashboards by default |
| Switch: Super Wide | GS5: Super Wide on/off |
| Select: Super Wide mode | GS5: near field / far field (selecting one also turns Super Wide on) |
| Select: Output | GS5: speakers / headphones |
| Switch: Display | GS5: the front display on/off |

### Lighting

- Colour and animation apply to the active preset and are saved in it, like in the Creative
  app.
- Picking a colour on the main light paints every colour slot of the preset. If its animation
  has a fixed palette (colour cycle, aurora), the preset switches to static first.
- *Colour N* changes one slot; turning it off paints it black. Slots the animation doesn't have
  show as unavailable (on the GS5: chasers has 1, peak meter 5, colour cycle and aurora
  none), and so do speed and direction for animations without them.
- Devices reset a preset's colours, speed and direction, and the brightness, when its animation changes. The
  integration writes them back afterwards, repeating colours to fill the new animation's
  slots, and remembers values through animations that lack them (static → aurora → static
  keeps the colours, wave → static → wave the speed and direction) until Home Assistant
  restarts. Home Assistant only sees the end result, not the device's defaults in between.
- The device itself always shows the new animation's default colours for an instant. To keep
  that short, the integration reads every preset once at startup to learn what each animation
  has, then sends the change and the values together; an animation it hasn't seen yet takes
  one slower switch, which teaches it.

Not supported: volume and mute (the GS5 ignores Creative's mixer commands over BLE), input
switching, power, and the beat-reaction settings.

## Requirements

- Home Assistant 2025.6 or newer with Bluetooth: a local adapter or an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) with
  `active: true`, within range of the device.
- Devices are discovered automatically by their advertised name.

## Install

With HACS: add this repository as a custom repository (type *Integration*), install
**Creative Bluetooth speakers**, then restart Home Assistant.

By hand: copy `custom_components/creative_ble` into your Home Assistant `config/custom_components/`
and restart.

Then accept the discovered device under *Settings → Devices & services*, or add it from
*Add integration*.

### Upgrading from `creative_gs5`

The integration was renamed from *Creative Sound Blaster GS5* (`creative_gs5`). Remove the old
integration entry and its HACS download, install this one, and add the device again.

## How it behaves

- The GS5 accepts one Bluetooth client at a time. The integration connects when it needs to
  and lets go 5 seconds later, so the Creative app (or anything else) can still connect in
  between.
- It polls every 30 seconds. Changes made from Home Assistant show up right away; changes made
  elsewhere (the device's buttons, the Creative app) show up on the next poll.
- When the device can't be reached (unplugged, out of range, or another client is connected
  to it), its entities show as unavailable until the next successful poll.
- No pairing is needed. The Creative iOS app may stop connecting to a GS5, because it ignores
  connections from iOS's private addresses; this integration connects the way an ESPHome
  proxy or a computer does, with a fixed address.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`scripts/creative.py` talks to a device straight from a computer (`scan`, `state`, `raw`
frames), which is handy for figuring out more of the protocol.
[docs/PROTOCOL.md](docs/PROTOCOL.md) documents the protocol and what has been verified on a
real GS5.
