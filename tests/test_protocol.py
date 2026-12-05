"""Frames below were captured from a real GS5 on 2026-12-05."""

import creative_protocol as p
import pytest


def h(s: str) -> bytes:
    return bytes.fromhex(s)


def test_frame_layout():
    assert p.frame(p.Cmd.FEATURES) == h("6a420000")
    assert p.set_led_brightness(0x40).data == h("6a3a02002740")
    assert p.set_super_wide_mode(2).data == h("6a4a05000402000000")
    assert p.set_output(4).data == h("6a2c05000004000000")
    assert p.set_display_on(False).data == h("6a8102000100")


def test_brightness_is_clamped():
    assert p.set_led_brightness(300).data[-1] == 255
    assert p.set_led_brightness(-1).data[-1] == 0


@pytest.mark.parametrize("bad", ["5a420000", "6a42", "6a42050060604200"])
def test_parse_rejects_bad_frames(bad):
    with pytest.raises(p.ProtocolError):
        p.parse(h(bad))


@pytest.mark.parametrize(
    ("request_", "reply"),
    [
        (p.get_features(), "6a42040060604200"),
        (p.get_led(p.Led.GET_BRIGHTNESS), "6a3a020028af"),
        (p.get_output(p.Output.GET_SUPPORTED), "6a2c0a0002820200000004000000"),
        (p.set_led_brightness(0x40), "6a0203003a0027"),
        (p.set_output(4), "6a020a002c000004000000000000"),
        (p.set_super_wide_mode(2), "6a0203004a0004"),
        (p.set_display_on(True), "6a0203008100" + "01"),
    ],
)
def test_replies_match_their_requests(request_, reply):
    cmd, payload = p.parse(h(reply))
    assert p.reply_key(cmd, payload) == request_.reply


def test_state_from_captured_replies():
    state = p.CreativeState()
    for reply in [
        "6a42040060604200",
        "6a3a07001f010600000000",
        "6a3a02002601",
        "6a3a020028af",
        "6a3a02002e01",
        "6a3a03002a010b",
        "6a4a02000000",
        "6a4a05000302000000",
        "6a2c05000102000000",
        "6a2c0a0002820200000004000000",
        "6a8102000001",
    ]:
        state.apply(*p.parse(h(reply)))

    assert state.features == 0x00426060
    assert state.has(p.Feature.LED) and state.has(p.Feature.SUPER_WIDE)
    assert not state.has(p.Feature.BATTERY)
    assert (state.led_on, state.led_brightness, state.led_preset) == (True, 175, 1)
    assert state.led_preset_count == 6
    assert p.LED_MODES[state.led_preset_modes[1]] == "chasers"
    assert state.super_wide_on is False
    assert p.SUPER_WIDE_MODES[state.super_wide_mode] == "far_field"
    assert p.OUTPUTS[state.output] == "speakers"
    assert [p.OUTPUTS[m] for m in state.outputs] == ["speakers", "headphones"]
    assert state.display_on is True


def test_apply_reports_changes_only():
    state = p.CreativeState()
    assert state.apply(*p.parse(h("6a8102000001"))) is True
    assert state.apply(*p.parse(h("6a8102000001"))) is False
    assert state.apply(*p.parse(h("6a0203008100" + "01"))) is False  # ACKs carry no state


def test_short_payload_is_a_protocol_error():
    with pytest.raises(p.ProtocolError):
        p.CreativeState().apply(p.Cmd.FEATURES, b"\x01")


def test_led_color_and_mode_frames():
    # Both were sent to the bar and acknowledged.
    assert p.set_led_colors(1, [(255, 0, 0)]).data == h("6a3a08002b010101ff0000ff")
    assert p.set_led_colors(1, [(255, 0, 0)] * 7).data == h("6a3a20002b010101" + "ff0000ff" * 7)
    assert p.set_led_preset_mode(1, p.LED_STATIC).data == h("6a3a0300290103")
    assert p.get_led_colors(5).data == h("6a3a03002c0501")
    assert p.get_led_colors(5).optional


def test_led_param_replies_are_keyed_per_preset_and_type():
    colors = p.parse(h("6a3a08002c010101ffe5e500"))
    speed = p.parse(h("6a3a05002c0103a00f"))
    assert p.reply_key(*colors) == p.get_led_colors(1).reply
    assert p.reply_key(*speed) != p.get_led_colors(1).reply
    assert p.reply_key(*colors) != p.get_led_colors(2).reply
    mode = p.parse(h("6a3a03002a0504"))
    assert p.reply_key(*mode) == p.get_led_preset_mode(5).reply


def test_led_colors_parse_as_abgr():
    state = p.CreativeState()
    state.apply(*p.parse(h("6a3a02002e05")))
    state.apply(*p.parse(h("6a3a03002a0504")))
    state.apply(
        *p.parse(h("6a3a20002c050101ff0000ffffff00ffffff0000ffffa000ffffff00ff00ff00ff00ffff"))
    )
    state.apply(*p.parse(h("6a3a05002c0503a00f")))  # speed doesn't touch colours
    assert p.LED_MODES[state.led_mode] == "wave"
    assert state.led_colors == [
        (255, 0, 0),
        (255, 0, 255),
        (0, 0, 255),
        (0, 160, 255),
        (0, 255, 255),
        (0, 255, 0),
        (255, 255, 0),
    ]


def test_led_speed_and_direction():
    # Same bytes used to restore preset 1 on the real bar.
    assert p.set_led_speed(1, 4000).data == h("6a3a05002b0103a00f")
    assert p.set_led_speed(1, 10).data == h("6a3a05002b0103fa00")  # clamped to 250 ms
    # The bar's 7 steps, read back after setting 250…6000 ms on a real bar.
    assert [p.led_speed_level(ms) for ms in p.LED_SPEEDS] == [1, 2, 3, 4, 5, 6, 7]
    assert p.led_speed_level(1333) == 4  # the app's default
    assert p.set_led_direction(1, "bounce").data == h("6a3a05002b01040101")
    assert p.set_led_direction(5, "right_to_left").data == h("6a3a05002b05040200")

    state = p.CreativeState()
    for reply in ["6a3a02002e01", "6a3a05002c0103a00f", "6a3a05002c01040101", "6a3a05002c05040100"]:
        state.apply(*p.parse(h(reply)))
    assert (state.led_speed, state.led_direction) == (4000, "bounce")
    assert state.led_preset_directions[5] == "left_to_right"

    state.forget_led_params(1)
    assert (state.led_speed, state.led_direction) == (None, None)


def test_param_queries_follow_the_mode():
    def params(mode):
        return [q.data[-1] for q in p.led_preset_param_queries(1, mode)]

    assert params(11) == [1, 3, 4]  # chasers: colours, speed, direction
    assert params(3) == [1]  # static: colours only
    assert params(10) == [1]  # peak meter
    assert params(8) == [3]  # aurora: speed only


def test_fit_colors_repeats_or_trims():
    red, green = (255, 0, 0), (0, 255, 0)
    assert p.fit_colors([red], 7) == [red] * 7  # chasers -> static
    assert p.fit_colors([red, green] * 4, 5) == [red, green, red, green, red]
    assert p.fit_colors([], 7) == []


def test_colors_are_remembered_across_modes_without_any():
    state = p.CreativeState()
    state.apply(*p.parse(h("6a3a08002c010101ff0000ff")))
    state.forget_led_params(1)  # e.g. switched to aurora, which has no colours
    state.apply(*p.parse(h("6a3a04002c010101")))  # an empty colour list doesn't erase it
    assert state.led_remembered_colors[1] == [(255, 0, 0)]
