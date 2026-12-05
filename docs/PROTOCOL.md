# Creative BLE protocol (Actions chip family)

Worked out by decompiling the Creative Android app (`com.creative.apps.creative` 2.11.08) and
checking each command against a real Sound Blaster GS5 (codename *Vezel5R*, firmware as of
December 2026). ✅ means it was sent to a real GS5 and behaved as described.

The app uses the same transport, framing and lighting commands for the Pebble X
(`BLE MF1715`), Pebble X Plus (`BLE MF0495`) and Pebble Nova (`BLE MF1720`). Nothing below has
been checked on those.

## Transport

- The bar advertises as `BLE MF8470`. It runs on an Actions Semiconductor chip.
- Service `9e0976dc-9dc0-4340-b836-5b4c3d1bfe19`:
  - write without response: `9e0976dc-9dc0-4540-b836-5b4c3d1bfe19`
  - notify: `9e0976dc-9dc0-4440-b836-5b4c3d1bfe19`, one complete frame per notification
- No pairing or unlock is needed ✅.
- One client at a time ✅: while a computer was connected, Home Assistant's connection attempts
  through a proxy with free slots timed out, and succeeded straight after it disconnected.
- Leave `e49a1800-f69a-11e8-8eb2-f2801f1b9fd1` alone: the app never uses it, and it's probably
  the firmware-update channel.
- The bar ignores connection attempts from resolvable private addresses (what iOS uses) but
  accepts public addresses (macOS, ESP32) ✅.
- It is also an LE Audio device with the standard Volume Control service (0x1844), but reading
  it from macOS fails with "Invalid Handle". Not tried from an ESP32 yet.

## Framing

```
6A <cmd> <len u16 LE> <payload…>
```

- No checksum. Multi-byte values are little-endian. Frames with the Katana's `5A` header are
  silently dropped ✅.
- Replies to a GET use the same cmd and echo the sub-command in `payload[0]`.
- SET commands are acknowledged with `6A 02 <len> 00 <cmd> <status> <sub> [echo…]` ✅.
  Status `00` = OK, `80` = failed, `81` = not supported, `83` = invalid parameters.
- The bar also pushes some state changes by itself, in the same format as replies ✅.
- The app knows an auth scheme ("CT-Gate", X25519 + HKDF), started by the device sending
  `59 10 …`. The GS5 has never sent it.

## Commands

### Features: `42` ✅

`6A 42 00 00` → u32 bitmask. The GS5 answers `0x00426060`: volume control (0x20), OTA (0x40),
LED (0x2000), Super Wide (0x4000), output target (0x20000), display brightness (0x400000).

### Device info: `09`

| Request | Reply |
|---|---|
| `6A 09 01 00 00` | general info ✅ (`00 00 00 00 01 1e 04 …`, not decoded) |
| `6A 09 01 00 03` | `03 "MF8470 "` ✅ |
| `6A 09 01 00 02` | firmware version string, but the GS5 doesn't answer |

### Lighting: `3A` ✅

| Request | Meaning | Reply |
|---|---|---|
| `6A 3A 01 00 1F` | support | `1F 01 <preset count> …` (6 presets) |
| `6A 3A 01 00 26` | get on | `26 <0/1>` |
| `6A 3A 02 00 25 <0/1>` | set on | ACK |
| `6A 3A 01 00 28` | get brightness | `28 <0–255>` |
| `6A 3A 02 00 27 <0–255>` | set brightness | ACK. Stored per preset, and reset to 175 by any mode change ✅ |
| `6A 3A 01 00 2E` | get preset | `2E <1–6>` |
| `6A 3A 02 00 2D <1–6>` | select preset | ACK, then pushes the preset's mode and parameters |
| `6A 3A 02 00 2A <preset>` | get preset mode | `2A <preset> <mode>` |
| `6A 3A 03 00 29 <preset> <mode>` | set preset mode | ACK; resets the preset's parameters to the mode's defaults ✅ |
| `6A 3A <len> 00 2B <preset> <type> <data>` | set mode parameter | ACK ✅ (colours, speed, direction) |
| `6A 3A <len> 00 2C <preset> <type>` | get mode parameter | `2C <preset> <type> <data>` |

- Modes: 1 colour cycle, 3 static, 4 wave, 7 morph, 8 aurora, 9 glowing, 10 peak meter,
  11 chasers.
- Parameter types:
  - 1: colours, `01 [A B G R]…`. The app always sends the leading `01`; it isn't a count.
    The count depends on the mode: chasers 1, peak meter 5, glowing/wave/static 7 (static
    has one per zone of the bar). Colour cycle and aurora have none, and the bar doesn't
    answer a colour read for them.
  - 2: a second colour list, same layout (not seen on the GS5)
  - 3: animation period in ms, u16 ✅. The bar only has 7 steps, 6000, 4000, 2500, 1333,
    750, 375 and 250 ms, and rounds anything else down to one of them. Chasers, aurora,
    glowing, wave and colour cycle have it; static and peak meter don't.
  - 4: direction `<dir> <bounce>` ✅: `01 00` left to right, `02 00` right to left, `01 01`
    bounce (the app's codes 3/4 are clockwise/upward for other devices). Chasers and wave only.
  - 5: gradient
  - 9: beat reaction
- Example, preset 1 static and solid red: `6A 3A 03 00 29 01 03`, then
  `6A 3A 20 00 2B 01 01 01` + `FF 00 00 FF` × 7 ✅.
- Factory presets on the test bar: 1 chasers (cyan), 2 aurora, 3 peak meter, 4 glowing,
  5 wave (rainbow), 6 colour cycle.

### Super Wide: `4A` ✅

| Request | Meaning | Reply |
|---|---|---|
| `6A 4A 01 00 00` | get on | `00 <0/1>` |
| `6A 4A 02 00 01 <0/1>` | set on | ACK, then pushes `00 <0/1>` |
| `6A 4A 01 00 03` | get mode | `03 <mode u32>` |
| `6A 4A 05 00 04 <mode u32>` | set mode | ACK. Also turns Super Wide on. |

Modes: 1 = near field, 2 = far field.

### Output target: `2C` ✅

| Request | Meaning | Reply |
|---|---|---|
| `6A 2C 01 00 01` | get | `01 <mask u32>` |
| `6A 2C 01 00 02` | supported | `02 82 02000000 04000000` |
| `6A 2C 05 00 00 <mask u32>` | set | ACK, then pushes `01 <mask>` |

Masks: 2 = speakers, 4 = headphones (also 1 line out, 8 RCA, 0x10 Bluetooth, 0x20 USB,
0x40 S/PDIF, 0x200 Auracast on other models).

### Display: `81` ✅

`6A 81 01 00 00` → `00 <0/1>`. Set with `6A 81 02 00 01 <0/1>`: the bar ACKs, then pushes the
new state.

### No answer from the GS5

- mixer `21`–`24` (volume and mute on other Creative models)
- input mode `9C`
- the generic battery commands
