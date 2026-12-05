"""Creative Sound Blaster GS5 BLE control protocol.

Pure Python with no Home Assistant imports, so it can be tested and scripted on its own.
See docs/PROTOCOL.md for the wire format and how each command was verified.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum

LOCAL_NAME = "BLE MF8470"
SERVICE_UUID = "9e0976dc-9dc0-4340-b836-5b4c3d1bfe19"
WRITE_UUID = "9e0976dc-9dc0-4540-b836-5b4c3d1bfe19"  # write without response
NOTIFY_UUID = "9e0976dc-9dc0-4440-b836-5b4c3d1bfe19"

HEADER = 0x6A


class Cmd(IntEnum):
    ACK = 0x02
    DEVICE_INFO = 0x09
    OUTPUT = 0x2C
    LED = 0x3A
    FEATURES = 0x42
    SUPER_WIDE = 0x4A
    DISPLAY = 0x81


class Led(IntEnum):
    SUPPORT = 0x1F
    SET_ON = 0x25
    GET_ON = 0x26
    SET_BRIGHTNESS = 0x27
    GET_BRIGHTNESS = 0x28
    SET_PRESET_MODE = 0x29
    GET_PRESET_MODE = 0x2A
    SET_PARAM = 0x2B
    GET_PARAM = 0x2C
    SET_PRESET = 0x2D
    GET_PRESET = 0x2E


class SuperWide(IntEnum):
    GET_ON = 0x00
    SET_ON = 0x01
    GET_MODES = 0x02
    GET_MODE = 0x03
    SET_MODE = 0x04


class Output(IntEnum):
    SET = 0x00
    GET = 0x01
    GET_SUPPORTED = 0x02


class Display(IntEnum):
    GET = 0x00
    SET = 0x01


class Feature(IntEnum):
    """Bits of the FEATURES reply. The GS5 reports 0x00426060."""

    BATTERY = 0x1
    GRAPHIC_EQ = 0x4
    VOLUME = 0x20
    OTA = 0x40
    LED = 0x2000
    SUPER_WIDE = 0x4000
    OUTPUT_TARGET = 0x20000
    DISPLAY_BRIGHTNESS = 0x400000


SUPER_WIDE_MODES = {1: "near_field", 2: "far_field"}

OUTPUTS = {
    0x1: "line_out",
    0x2: "speakers",  # POWER_AMP in the app
    0x4: "headphones",
    0x8: "rca",
    0x10: "bluetooth",
    0x20: "usb_host",
    0x40: "spdif",
    0x200: "auracast",
}

LED_STATIC = 3
LED_MODES = {
    1: "color_cycle",
    3: "static",
    4: "wave",
    7: "morph",
    8: "aurora",
    9: "glowing",
    10: "peak_meter",
    11: "chasers",
}
# Modes whose look comes from a colour list; colour cycle and aurora use a fixed palette.
LED_COLOR_MODES = {3, 4, 7, 9, 10, 11}
# Colour slots per preset in static mode, one per zone of the bar.
LED_STATIC_SLOTS = 7


class LedParam(IntEnum):
    COLORS = 1
    SPEED = 3
    DIRECTION = 4


RGB = tuple[int, int, int]


class ProtocolError(Exception):
    """A frame that doesn't follow the 6A framing."""


class CommandError(Exception):
    """The bar answered a command with a non-zero ACK status."""

    def __init__(self, cmd: int, status: int) -> None:
        super().__init__(f"command {cmd:#04x} failed with status {status:#04x}")
        self.cmd = cmd
        self.status = status


def frame(cmd: int, payload: bytes = b"") -> bytes:
    """Build `6A <cmd> <len u16 LE> <payload>`."""
    return bytes([HEADER, cmd]) + struct.pack("<H", len(payload)) + payload


def parse(data: bytes) -> tuple[int, bytes]:
    """Split one notification into (cmd, payload)."""
    if len(data) < 4 or data[0] != HEADER:
        raise ProtocolError(f"bad header: {data.hex(' ')}")
    (length,) = struct.unpack_from("<H", data, 2)
    if length != len(data) - 4:
        raise ProtocolError(f"bad length {length}: {data.hex(' ')}")
    return data[1], bytes(data[4:])


ReplyKey = tuple[int, ...]


def reply_key(cmd: int, payload: bytes) -> ReplyKey:
    """Key a received frame so it can be matched to the request waiting for it.

    ACKs are `02: <cmd> <status> <sub> [echo]`, replies to sub-commands echo the sub
    in payload[0], and FEATURES has no sub at all.
    """
    if cmd == Cmd.ACK and len(payload) >= 3:
        return (Cmd.ACK, payload[0], payload[2])
    if cmd == Cmd.FEATURES or not payload:
        return (cmd,)
    if cmd == Cmd.LED and payload[0] == Led.GET_PARAM and len(payload) >= 3:
        return (cmd, Led.GET_PARAM, payload[1], payload[2])  # per preset and parameter
    if cmd == Cmd.LED and payload[0] == Led.GET_PRESET_MODE and len(payload) >= 2:
        return (cmd, Led.GET_PRESET_MODE, payload[1])
    return (cmd, payload[0])


@dataclass(frozen=True)
class Request:
    data: bytes
    reply: ReplyKey
    # The bar stays silent instead of NAKing some reads (e.g. colours of a mode without
    # any), so a timeout on an optional request isn't an error.
    optional: bool = False

    @property
    def is_set(self) -> bool:
        return self.reply[0] == Cmd.ACK


def _get(cmd: int, sub: int | None = None, extra: bytes = b"") -> Request:
    if sub is None:
        return Request(frame(cmd), (cmd,))
    data = frame(cmd, bytes([sub]) + extra)
    return Request(data, reply_key(*parse(data)))


def _set(cmd: int, sub: int, value: bytes) -> Request:
    return Request(frame(cmd, bytes([sub]) + value), (Cmd.ACK, cmd, sub))


def get_features() -> Request:
    return _get(Cmd.FEATURES)


def get_led(sub: Led) -> Request:
    return _get(Cmd.LED, sub)


def get_led_preset_mode(preset: int) -> Request:
    return _get(Cmd.LED, Led.GET_PRESET_MODE, bytes([preset]))


def set_led_preset_mode(preset: int, mode: int) -> Request:
    """Changing the mode resets the preset's colours to that mode's defaults."""
    return _set(Cmd.LED, Led.SET_PRESET_MODE, bytes([preset, mode]))


def get_led_colors(preset: int) -> Request:
    request = _get(Cmd.LED, Led.GET_PARAM, bytes([preset, LedParam.COLORS]))
    return Request(request.data, request.reply, optional=True)


def set_led_colors(preset: int, colors: list[RGB]) -> Request:
    """`2B <preset> 01 01 [A B G R]...`; the app always sends 01 before the list."""
    data = bytes([preset, LedParam.COLORS, 0x01])
    for r, g, b in colors:
        data += bytes([0xFF, b, g, r])
    return _set(Cmd.LED, Led.SET_PARAM, data)


def set_led_on(on: bool) -> Request:
    return _set(Cmd.LED, Led.SET_ON, bytes([int(on)]))


def set_led_brightness(brightness: int) -> Request:
    return _set(Cmd.LED, Led.SET_BRIGHTNESS, bytes([max(0, min(255, brightness))]))


def set_led_preset(preset: int) -> Request:
    return _set(Cmd.LED, Led.SET_PRESET, bytes([preset]))


def get_super_wide(sub: SuperWide) -> Request:
    return _get(Cmd.SUPER_WIDE, sub)


def set_super_wide_on(on: bool) -> Request:
    return _set(Cmd.SUPER_WIDE, SuperWide.SET_ON, bytes([int(on)]))


def set_super_wide_mode(mode: int) -> Request:
    """Note: the bar also switches Super Wide on when its mode is set."""
    return _set(Cmd.SUPER_WIDE, SuperWide.SET_MODE, struct.pack("<I", mode))


def get_output(sub: Output = Output.GET) -> Request:
    return _get(Cmd.OUTPUT, sub)


def set_output(mask: int) -> Request:
    return _set(Cmd.OUTPUT, Output.SET, struct.pack("<I", mask))


def get_display() -> Request:
    return _get(Cmd.DISPLAY, Display.GET)


def set_display_on(on: bool) -> Request:
    return _set(Cmd.DISPLAY, Display.SET, bytes([int(on)]))


STATE_QUERIES: tuple[Request, ...] = (
    get_features(),
    get_led(Led.SUPPORT),
    get_led(Led.GET_ON),
    get_led(Led.GET_BRIGHTNESS),
    get_led(Led.GET_PRESET),
    get_super_wide(SuperWide.GET_ON),
    get_super_wide(SuperWide.GET_MODE),
    get_output(Output.GET),
    get_output(Output.GET_SUPPORTED),
    get_display(),
)


@dataclass
class GS5State:
    features: int | None = None
    led_on: bool | None = None
    led_brightness: int | None = None
    led_preset: int | None = None
    led_preset_count: int | None = None
    led_preset_modes: dict[int, int] = field(default_factory=dict)
    led_preset_colors: dict[int, list[RGB]] = field(default_factory=dict)
    super_wide_on: bool | None = None
    super_wide_mode: int | None = None
    output: int | None = None
    outputs: list[int] = field(default_factory=list)
    display_on: bool | None = None

    def has(self, feature: Feature) -> bool:
        return self.features is not None and bool(self.features & feature)

    @property
    def led_mode(self) -> int | None:
        return self.led_preset_modes.get(self.led_preset or 0)

    @property
    def led_colors(self) -> list[RGB]:
        return self.led_preset_colors.get(self.led_preset or 0, [])

    def apply(self, cmd: int, payload: bytes) -> bool:
        """Update from a reply or an unsolicited notification. True if anything changed."""
        before = repr(self)
        try:
            self._apply(cmd, payload)
        except (IndexError, struct.error) as err:
            raise ProtocolError(f"short payload for {cmd:#04x}: {payload.hex(' ')}") from err
        return repr(self) != before

    def _apply(self, cmd: int, p: bytes) -> None:
        if cmd == Cmd.FEATURES:
            (self.features,) = struct.unpack_from("<I", p)
        elif cmd == Cmd.LED:
            sub = p[0]
            if sub == Led.SUPPORT:
                self.led_preset_count = p[2]
            elif sub == Led.GET_ON:
                self.led_on = bool(p[1])
            elif sub == Led.GET_BRIGHTNESS:
                self.led_brightness = p[1]
            elif sub == Led.GET_PRESET:
                self.led_preset = p[1]
            elif sub == Led.GET_PRESET_MODE:
                self.led_preset_modes[p[1]] = p[2]
            elif sub == Led.GET_PARAM and p[2] == LedParam.COLORS:
                # `2C <preset> 01 01 [A B G R]...`
                self.led_preset_colors[p[1]] = [
                    (p[i + 3], p[i + 2], p[i + 1]) for i in range(4, len(p) - 3, 4)
                ]
        elif cmd == Cmd.SUPER_WIDE:
            sub = p[0]
            if sub == SuperWide.GET_ON:
                self.super_wide_on = bool(p[1])
            elif sub == SuperWide.GET_MODE:
                (self.super_wide_mode,) = struct.unpack_from("<I", p, 1)
        elif cmd == Cmd.OUTPUT:
            sub = p[0]
            if sub == Output.GET:
                (self.output,) = struct.unpack_from("<I", p, 1)
            elif sub == Output.GET_SUPPORTED:
                # `02 <flags?> <mask u32>...`; the GS5 sends `02 82 02000000 04000000`.
                self.outputs = [struct.unpack_from("<I", p, i)[0] for i in range(2, len(p) - 3, 4)]
        elif cmd == Cmd.DISPLAY and p[0] == Display.GET:
            self.display_on = bool(p[1])
