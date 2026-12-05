"""CreativeDevice against a fake bar that behaves like the GS5's lighting."""

import asyncio

import creative_device as d
import creative_protocol as p

CYAN = (0, 229, 229)
DEFAULTS = {  # what the GS5 resets a preset to when its mode changes
    3: {1: [(255, 0, 0)] * 7},  # static
    11: {1: [(255, 255, 255)], 3: 1333, 4: (1, 0)},  # chasers
}


def abgr(colors):
    return b"\x01" + b"".join(bytes([0xFF, b, g, r]) for r, g, b in colors)


class FakeBar:
    """Answers requests the way the GS5 does, including resetting params on mode change."""

    def __init__(self, device):
        self.device = device
        self.preset = 1
        self.mode = 11
        self.params = {1: [CYAN], 3: 4000, 4: (1, 1)}
        self.is_connected = True
        self.writes = []  # LED sub-commands, in the order received
        self.brightness = 120

    def reply(self, cmd, payload):
        self.device._on_notify(None, bytearray(p.frame(cmd, payload)))

    async def write_gatt_char(self, _uuid, data, response):
        cmd, payload = p.parse(bytes(data))
        sub = payload[0]
        self.writes.append(sub)
        if sub == p.Led.GET_PRESET:
            self.reply(cmd, bytes([sub, self.preset]))
        elif sub == p.Led.GET_BRIGHTNESS:
            self.reply(cmd, bytes([sub, self.brightness]))
        elif sub == p.Led.SET_BRIGHTNESS:
            self.brightness = payload[1]
            self.reply(p.Cmd.ACK, bytes([cmd, 0, sub]))
        elif sub == p.Led.GET_PRESET_MODE:
            self.reply(cmd, bytes([sub, payload[1], self.mode]))
        elif sub == p.Led.GET_PARAM:
            param = payload[2]
            if param in self.params:
                self.reply(cmd, bytes([sub, payload[1], param]) + self.encode(param))
        elif sub == p.Led.SET_PRESET_MODE:
            self.mode = payload[2]
            self.params = {k: v for k, v in DEFAULTS[self.mode].items()}
            self.brightness = 175  # the GS5 resets the global brightness on any mode change
            self.reply(p.Cmd.ACK, bytes([cmd, 0, sub]))
        elif sub == p.Led.SET_PARAM:
            param, data = payload[2], payload[3:]
            if param == 1:
                self.params[1] = [
                    (data[i + 3], data[i + 2], data[i + 1]) for i in range(1, len(data), 4)
                ]
            elif param == 3:
                self.params[3] = int.from_bytes(data, "little")
            elif param == 4:
                self.params[4] = (data[0], data[1])
            self.reply(p.Cmd.ACK, bytes([cmd, 0, sub]))

    def encode(self, param):
        value = self.params[param]
        if param == 1:
            return abgr(value)
        if param == 3:
            return value.to_bytes(2, "little")
        return bytes(value)


def make_device():
    device = d.CreativeDevice(ble_device=None)
    bar = FakeBar(device)
    device._client = bar
    device.state.led_preset = 1
    updates = []
    device.set_state_callback(lambda: updates.append(list(device.state.led_colors)))
    return device, bar, updates


def run(device, coro):
    async def wrapped():
        try:
            await coro
        finally:
            device._cancel_idle_timer()

    asyncio.run(wrapped())


def test_mode_change_keeps_colours_and_reports_once():
    device, bar, updates = make_device()
    run(device, device.set_led_mode(1, 3))  # chasers -> static
    assert bar.mode == 3
    assert bar.params[1] == [CYAN] * 7  # the one colour, fitted to static's 7 slots
    # HA only ever sees the end result, never the bar's red defaults in between.
    assert updates == [[CYAN] * 7]


def test_speed_and_direction_survive_a_mode_without_them():
    device, bar, _ = make_device()
    run(device, device.set_led_mode(1, 3))
    run(device, device.set_led_mode(1, 11))  # static -> chasers
    assert bar.params == {1: [CYAN], 3: 4000, 4: (1, 1)}


def test_painting_a_mode_without_colours_reports_once():
    device, bar, updates = make_device()
    bar.mode, bar.params = 8, {3: 4000}  # aurora: fixed palette
    run(device, device.set_led_color(1, (0, 0, 255)))
    assert bar.mode == 3
    assert bar.params[1] == [(0, 0, 255)] * 7
    assert updates == [[(0, 0, 255)] * 7]


def test_known_mode_is_changed_without_reading_its_defaults_first():
    device, bar, _ = make_device()
    run(device, device.set_led_mode(1, 3))  # first time: static is learned on the way
    run(device, device.set_led_mode(1, 11))  # chasers was learned by the initial read
    bar.writes.clear()
    run(device, device.set_led_mode(1, 3))  # static is known now
    first_write = bar.writes.index(p.Led.SET_PRESET_MODE)
    # The colours follow the mode change directly, so the defaults barely show.
    assert bar.writes[first_write + 1] == p.Led.SET_PARAM
    assert bar.params[1] == [CYAN] * 7
    assert device.state.led_mode_slots == {3: 7, 11: 1}


def test_unknown_mode_is_learned_on_the_way():
    device, bar, _ = make_device()
    run(device, device.set_led_mode(1, 3))
    after_mode = bar.writes[bar.writes.index(p.Led.SET_PRESET_MODE) + 1]
    assert after_mode == p.Led.GET_PRESET_MODE  # read first, since static's slots weren't known
    assert device.state.led_mode_params[3] == {p.LedParam.COLORS}


def test_mode_changes_keep_the_brightness():
    device, bar, _ = make_device()
    run(device, device.set_led_mode(1, 3))  # slow path, learning static
    assert bar.brightness == 120
    run(device, device.set_led_mode(1, 11))  # fast path
    assert bar.brightness == 120
    assert device.state.led_brightness == 120
