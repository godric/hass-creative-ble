"""Frames below were captured from a real GS5 on 2026-12-05."""

import gs5_protocol as p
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
    state = p.GS5State()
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
    state = p.GS5State()
    assert state.apply(*p.parse(h("6a8102000001"))) is True
    assert state.apply(*p.parse(h("6a8102000001"))) is False
    assert state.apply(*p.parse(h("6a0203008100" + "01"))) is False  # ACKs carry no state


def test_short_payload_is_a_protocol_error():
    with pytest.raises(p.ProtocolError):
        p.GS5State().apply(p.Cmd.FEATURES, b"\x01")
