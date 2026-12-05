"""Talk to a GS5 from a computer, for debugging and reverse engineering.

    uv run scripts/gs5.py scan
    uv run scripts/gs5.py state <address>
    uv run scripts/gs5.py raw <address> 6a420000 6a3a010028 ...

On macOS the address is the CoreBluetooth UUID that `scan` prints.
"""

import asyncio
import importlib.util
import sys
from pathlib import Path

from bleak import BleakClient, BleakScanner

PROTOCOL = Path(__file__).parents[1] / "custom_components" / "creative_gs5" / "protocol.py"
spec = importlib.util.spec_from_file_location("gs5_protocol", PROTOCOL)
p = importlib.util.module_from_spec(spec)
sys.modules["gs5_protocol"] = p  # dataclasses look their module up here
spec.loader.exec_module(p)


async def scan() -> None:
    for device in await BleakScanner.discover(timeout=10):
        if device.name == p.LOCAL_NAME:
            print(device.address, device.name)


async def send(address: str, frames: list[bytes]) -> p.GS5State:
    state = p.GS5State()

    def on_notify(_char, data: bytearray) -> None:
        print("  <-", data.hex(" "))
        try:
            state.apply(*p.parse(bytes(data)))
        except p.ProtocolError as err:
            print("    ", err)

    device = await BleakScanner.find_device_by_address(address, timeout=15)
    if device is None:
        sys.exit(f"{address} not found")
    async with BleakClient(device) as client:
        await client.start_notify(p.NOTIFY_UUID, on_notify)
        for data in frames:
            print("->", data.hex(" "))
            await client.write_gatt_char(p.WRITE_UUID, data, response=False)
            await asyncio.sleep(0.8)
    return state


def main() -> None:
    match sys.argv[1:]:
        case ["scan"]:
            asyncio.run(scan())
        case ["state", address]:
            print(asyncio.run(send(address, [q.data for q in p.STATE_QUERIES])))
        case ["raw", address, *frames] if frames:
            asyncio.run(send(address, [bytes.fromhex(f) for f in frames]))
        case _:
            sys.exit(__doc__)


main()
